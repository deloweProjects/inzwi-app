"""The account and credit desk, and the spoken first-run setup (same design as Android's
brain/AccountDesk.kt; Android shows setup as screens, Windows asks it by voice).

AccountDesk: make an Inzwi account, save a pasted key, check the balance, top up with EcoCash,
from setup, App Settings, or by voice ("top up", "my balance", "set up Inzwi").

    "top up" -> "How much?" -> "two dollars" -> "Shall I send an EcoCash request for $2 to the number
    ending 4 5 6 7?" -> "yes" -> "Enter your PIN when your phone asks." -> ... -> "Done: $2 has been added."

Money only moves after the user says yes here AND enters their own PIN on the EcoCash prompt.

SetupGuide: the first-run conversation. Every step is a question the user answers by voice:
    language -> AI credit (account / key / later) -> phone number -> read it back -> top-up -> done
"""

from __future__ import annotations

import logging
import uuid
from enum import Enum
from typing import Any, Callable

from src.core.contracts import LanguageMode
from src.language import setup_phrases as words
from src.providers import account as acc

log = logging.getLogger("inzwi.account")

Say = Callable[[str, LanguageMode], None]


def apply_saved_key(settings: Any) -> None:
    """A saved Inzwi account token or pasted key wins over .env. Call before the brain opens its clients."""
    key = getattr(settings, "api_key", "") or ""
    if getattr(settings, "key_source", "") in ("account", "own") and key:
        acc.use_account(key, getattr(settings, "api_base_url", "") or acc.CAIMEX_URL)


class Waiting(str, Enum):
    NONE = "none"
    AMOUNT = "amount"
    CONFIRM = "confirm"


class AccountDesk:
    def __init__(self, store: Any, providers: Any, say: Say,
                 background: Callable[[Callable[[], None]], None] = lambda job: job(),
                 sleep: Callable[[float], None] | None = None, client: Callable[..., acc.AccountClient] | None = None,
                 check_key: Callable[[str], bool] | None = None) -> None:
        self.store = store          # core.settings.SettingsStore
        self.providers = providers  # providers.Providers (reconnect after a key change)
        self.say = say
        self.background = background
        self._sleep = sleep
        self._client = client or acc.AccountClient
        self._check_key = check_key or acc.check_key
        self.waiting = Waiting.NONE
        self.amount = 0.0

    @property
    def s(self) -> Any:
        return self.store.settings

    # ------------------------------------------------------------------ state
    @property
    def account_url(self) -> str:
        return acc.account_url(self.s.account_url)

    @property
    def accounts_available(self) -> bool:
        return bool(self.account_url)

    @property
    def has_account(self) -> bool:
        return self.s.key_source == "account" and bool(self.s.api_key) and bool(self.s.phone)

    def device_id(self) -> str:
        if not self.s.device_id:
            self.store.update(device_id=str(uuid.uuid4()))
        return self.s.device_id

    def apply_saved(self) -> None:
        apply_saved_key(self.s)

    def _switched(self) -> None:
        self.apply_saved()
        reconnect = getattr(self.providers, "reconnect", None)
        if callable(reconnect):
            reconnect("caimex")

    def _speak(self, key: str, lang: LanguageMode, **values: str) -> str:
        text = words.say(key, lang, **values)
        self.say(text, lang)
        return text

    # ------------------------------------------------------------------ setup / App Settings
    def create_account(self, msisdn: str, lang: LanguageMode = LanguageMode.EN) -> bool:
        try:
            grant = self._client(self.account_url).sign_up(msisdn, lang.value, self.device_id())
        except Exception as exc:
            log.warning("sign-up failed: %s", exc)
            return False
        self.store.update(phone=msisdn, api_key=grant.token, api_base_url=grant.base_url, key_source="account")
        self._switched()
        return True

    def save_own_key(self, key: str) -> bool:
        """Save a pasted key if it works; the old one stays if it doesn't."""
        key = (key or "").strip()
        if not key or not self._check_key(key):
            return False
        self.store.update(api_key=key, api_base_url=acc.CAIMEX_URL, key_source="own")
        self._switched()
        return True

    def balance(self) -> acc.Balance | None:
        if not self.has_account:
            return None
        try:
            return self._client(self.account_url, self.s.api_key).balance()
        except Exception as exc:
            log.info("balance check failed: %s", exc)
            return None

    def balance_line(self, lang: LanguageMode) -> str:
        if not self.has_account:
            return words.say("topup_no_account", lang)
        b = self.balance()
        if b is None:
            return words.say("balance_unknown", lang)
        if b.remaining_usd is not None:
            if b.remaining_usd <= 0:
                return words.say("balance_empty", lang)
            return words.say("balance", lang, balance=acc.spoken_amount(b.remaining_usd))
        if b.can_spend is False:
            return words.say("balance_empty", lang)
        return words.say("balance_ok" if b.can_spend else "balance_unknown", lang)

    def state(self) -> dict:
        """The AI credit page of App Settings, as plain data."""
        return {"available": self.accounts_available, "has_account": self.has_account,
                "source": self.s.key_source, "phone": self.s.phone,
                "wallet": acc.wallet_name(self.s.phone) if self.s.phone else "",
                "amounts": list(acc.AMOUNTS_USD)}

    def top_up(self, usd: float, lang: LanguageMode, shown: Callable[[str], None] = lambda _t: None) -> bool:
        """Charge ``usd`` to the saved number and wait for the PIN. Speaks each step. True once paid."""
        phone = self.s.phone
        vals = {"wallet": acc.wallet_name(phone), "amount": acc.spoken_amount(usd), "ending": acc.spoken_ending(phone)}
        client = self._client(self.account_url, self.s.api_key)
        try:
            started = client.start_top_up(phone, usd, acc.wallet(phone))
        except Exception as exc:
            log.warning("top-up failed to start: %s", exc)
            started = None
        if started is None or started.status is acc.TopUpStatus.FAILED:
            shown(self._speak("topup_failed", lang))
            return False
        shown(self._speak("topup_sent", lang, **vals))
        kwargs = {"sleep": self._sleep} if self._sleep is not None else {}
        end = client.wait_for_top_up(started.id, on_pending=lambda r: r % 5 == 0 and shown(self._speak("topup_waiting", lang)),
                                     **kwargs)
        if end.status is acc.TopUpStatus.PAID:
            self._switched()  # out-of-credit mode ends at once
            shown(self._speak("topup_paid", lang, **vals))
            return True
        shown(self._speak("topup_failed" if end.status is acc.TopUpStatus.FAILED else "topup_timeout", lang, **vals))
        return False

    # ------------------------------------------------------------------ by voice
    @staticmethod
    def command(*texts: str) -> str | None:
        for text in texts:
            cmd = words.credit_command(text)
            if cmd:
                return cmd
        return None

    def on_command(self, cmd: str, text: str, lang: LanguageMode) -> str | None:
        """Handle 'top up' / 'my balance'. Returns 'setup' when the app should start the setup guide."""
        if cmd == "setup":
            return "setup"
        if cmd == "balance":
            self.say(self.balance_line(lang), lang)
        elif cmd == "topup":
            if not self.has_account:
                if self.accounts_available:
                    return "setup"
                self._speak("topup_no_account", lang)
                return None
            usd = acc.amount_in(text)
            if usd is None:
                self.waiting = Waiting.AMOUNT
                self._speak("topup_ask_amount", lang)
            else:
                self.ask_to_confirm(usd, lang)
        return None

    def answer(self, text: str, lang: LanguageMode, yes: Callable[[str], bool], no: Callable[[str], bool]) -> bool:
        """The user's answer while a top-up question is open. True when the answer was used."""
        if self.waiting is Waiting.NONE:
            return False
        if self.waiting is Waiting.AMOUNT:
            usd = acc.amount_in(text)
            if usd is None:
                self.waiting = Waiting.NONE
                if no(text) or words.is_not_now(text):
                    self._speak("topup_cancelled", lang)
                    return True
                return False
            self.ask_to_confirm(usd, lang)
            return True
        self.waiting = Waiting.NONE  # CONFIRM
        if yes(text):
            usd = self.amount
            self.background(lambda: self.top_up(usd, lang))
        elif no(text):
            self._speak("topup_cancelled", lang)
        else:
            return False  # something else: drop the question, treat it as a new request
        return True

    def cancel(self) -> None:
        self.waiting = Waiting.NONE

    def ask_to_confirm(self, usd: float, lang: LanguageMode) -> None:
        self.amount = usd
        self.waiting = Waiting.CONFIRM
        phone = self.s.phone
        self._speak("topup_confirm", lang, wallet=acc.wallet_name(phone), amount=acc.spoken_amount(usd),
                    ending=acc.spoken_ending(phone))


class Step(str, Enum):
    OFF = "off"
    LANGUAGE = "language"
    CREDIT = "credit"
    PHONE = "phone"
    PHONE_CHECK = "phone_check"
    TOP_UP = "top_up"
    TOP_UP_CONFIRM = "top_up_confirm"


class SetupGuide:
    """First-run setup by voice. ``answer()`` takes each reply while it is active."""

    def __init__(self, desk: AccountDesk, say: Say, on_language: Callable[[LanguageMode], None],
                 yes: Callable[[str], bool], no: Callable[[str], bool]) -> None:
        self.desk = desk
        self.say = say
        self.on_language = on_language
        self.yes = yes
        self.no = no
        self.step = Step.OFF
        self.lang = LanguageMode.EN
        self.phone = ""
        self.amount = 0.0

    @property
    def active(self) -> bool:
        return self.step is not Step.OFF

    @property
    def needed(self) -> bool:
        return not self.desk.s.setup_done

    def _speak(self, key: str, **values: str) -> None:
        self.say(words.say(key, self.lang, **values), self.lang)

    def _ask(self, step: Step, key: str, prefix: str = "", **values: str) -> None:
        self.step = step
        text = words.say(key, self.lang, **values)
        if prefix:
            text = words.say(prefix, self.lang) + " " + text
        self.say(text, self.lang)

    def start(self, lang: LanguageMode, from_language: bool = True) -> None:
        """First run: from the language question. 'Set up Inzwi' later: straight to AI credit."""
        self.lang = lang
        self.desk.cancel()
        if from_language:
            self._ask(Step.LANGUAGE, "setup_welcome")
        else:
            self._ask(Step.CREDIT, "setup_credit")

    def cancel(self) -> None:
        self.step = Step.OFF

    def finish(self, key: str = "setup_done", prefix: str = "") -> None:
        self.step = Step.OFF
        self.desk.store.update(setup_done=True)
        if key:
            text = words.say(key, self.lang)
            self.say((words.say(prefix, self.lang) + " " + text) if prefix else text, self.lang)

    def answer(self, text: str) -> bool:
        """One reply during setup. Always True while active (setup owns the conversation)."""
        if not self.active:
            return False
        step = self.step
        if step is Step.LANGUAGE:
            chosen = words.language_choice(text) or self.lang
            self.lang = chosen
            self.on_language(chosen)
            self._ask(Step.CREDIT, "setup_credit", prefix="setup_language_set")
        elif step is Step.CREDIT:
            self._credit(words.credit_choice(text))
        elif step is Step.PHONE:
            msisdn = acc.normalize_zw(acc.digits_from_speech(text))
            if msisdn is None:
                self._ask(Step.PHONE, "phone_bad")
            else:
                self.phone = msisdn
                self._ask(Step.PHONE_CHECK, "setup_phone_check", number=acc.spoken_number(msisdn))
        elif step is Step.PHONE_CHECK:
            if self.yes(text):
                if self.desk.create_account(self.phone, self.lang):
                    self._ask(Step.TOP_UP, "setup_topup", prefix="setup_account_made")
                else:
                    self.finish("setup_account_failed")
            else:
                self._ask(Step.PHONE, "setup_phone")
        elif step is Step.TOP_UP:
            usd = acc.amount_in(text)
            if usd is None:
                if words.is_not_now(text) or self.no(text):
                    self.finish()
                else:
                    self._ask(Step.TOP_UP, "setup_topup", prefix="setup_again")
            else:
                self.amount = usd
                phone = self.desk.s.phone
                self._ask(Step.TOP_UP_CONFIRM, "topup_confirm", wallet=acc.wallet_name(phone),
                          amount=acc.spoken_amount(usd), ending=acc.spoken_ending(phone))
        elif step is Step.TOP_UP_CONFIRM:
            if self.yes(text):
                usd, lang = self.amount, self.lang
                self.step = Step.OFF
                self.desk.store.update(setup_done=True)
                # The PIN wait runs in the background; "Done: $2 has been added" ends setup by itself.
                self.desk.background(lambda: self.desk.top_up(usd, lang))
            else:
                self.finish()
        return True

    def _credit(self, choice: str | None) -> None:
        if choice == "account":
            if not self.desk.accounts_available:
                self.finish("setup_own_key", prefix="accounts_unavailable")
            elif self.desk.has_account:
                self._ask(Step.TOP_UP, "setup_topup")
            else:
                self._ask(Step.PHONE, "setup_phone")
        elif choice == "own":
            self.finish("setup_own_key")
        elif choice == "later":
            self.finish("setup_later")
        else:
            self._ask(Step.CREDIT, "setup_credit", prefix="setup_again")
