"""brain.account_desk: the account desk (voice top-ups, balance) and the spoken first-run setup."""

from __future__ import annotations

from typing import Any

from src.brain.account_desk import AccountDesk, SetupGuide, Step, Waiting
from src.conversation.replies import is_confirmation, is_decline
from src.core.contracts import LanguageMode
from src.core.settings import Settings
from src.language import setup_phrases as words
from src.providers import account as acc

EN, SN = LanguageMode.EN, LanguageMode.SN


class Store:
    def __init__(self, **values: Any) -> None:
        self.settings = Settings(**values)

    def update(self, **changes: Any) -> None:
        for k, v in changes.items():
            setattr(self.settings, k, v)


class FakeClient:
    """Stands in for AccountClient; records what the desk asked."""
    log: list[tuple] = []
    final = acc.TopUpStatus.PAID
    fail_sign_up = False

    def __init__(self, url: str, token: str = "") -> None:
        self.url, self.token = url, token

    def sign_up(self, msisdn: str, language: str, device: str) -> acc.AccountGrant:
        FakeClient.log.append(("sign_up", msisdn, language))
        if FakeClient.fail_sign_up:
            raise acc.AccountError(500, "down")
        return acc.AccountGrant("acc_1", "tok", self.url + "/v1", 0.1)

    def balance(self) -> acc.Balance:
        return acc.Balance(True, 1.1)

    def start_top_up(self, msisdn: str, usd: float, method: str) -> acc.TopUp:
        FakeClient.log.append(("top_up", msisdn, usd, method))
        return acc.TopUp("top_1", acc.TopUpStatus.PENDING)

    def wait_for_top_up(self, top_up_id: str, **_kw: Any) -> acc.TopUp:
        return acc.TopUp(top_up_id, FakeClient.final)


class Providers:
    def __init__(self) -> None:
        self.reconnects = 0

    def reconnect(self, provider: str = "caimex") -> None:
        self.reconnects += 1


def make(monkeypatch, **settings: Any) -> tuple[AccountDesk, list[str], Store, Providers]:
    monkeypatch.setenv("INZWI_ACCOUNT_URL", "http://srv")
    import os
    for name in ("CAIMEX_API_KEY", "CAIMEX_BASE_URL"):  # restored after the test (the desk sets them)
        monkeypatch.setenv(name, os.environ.get(name, ""))
    FakeClient.log, FakeClient.final, FakeClient.fail_sign_up = [], acc.TopUpStatus.PAID, False
    spoken: list[str] = []
    store, pv = Store(**settings), Providers()
    desk = AccountDesk(store, pv, lambda text, lang: spoken.append(text), client=FakeClient,
                       check_key=lambda k: k == "good")
    return desk, spoken, store, pv


def guide(desk: AccountDesk, spoken: list[str]) -> tuple[SetupGuide, list[LanguageMode]]:
    langs: list[LanguageMode] = []
    return SetupGuide(desk, lambda text, lang: spoken.append(text), on_language=langs.append,
                      yes=is_confirmation, no=is_decline), langs


# ---------------------------------------------------------------------- desk
def test_create_account_saves_and_switches_the_key(monkeypatch) -> None:
    desk, _spoken, store, pv = make(monkeypatch)
    assert desk.accounts_available and not desk.has_account
    assert desk.create_account("263771234567", EN)
    s = store.settings
    assert (s.key_source, s.api_key, s.api_base_url, s.phone) == ("account", "tok", "http://srv/v1", "263771234567")
    assert s.device_id and desk.has_account and pv.reconnects == 1
    import os
    assert os.environ["CAIMEX_API_KEY"] == "tok" and os.environ["CAIMEX_BASE_URL"] == "http://srv/v1"


def test_save_own_key_keeps_the_old_one_when_it_fails(monkeypatch) -> None:
    desk, _spoken, store, _pv = make(monkeypatch)
    assert not desk.save_own_key("bad") and store.settings.key_source == ""
    assert desk.save_own_key("good") and store.settings.key_source == "own" and store.settings.api_key == "good"


def test_voice_top_up_asks_amount_then_confirms(monkeypatch) -> None:
    desk, spoken, _store, _pv = make(monkeypatch, key_source="account", api_key="tok", phone="263771234567")
    assert desk.command("please top up") == "topup"
    assert desk.on_command("topup", "top up", EN) is None and desk.waiting is Waiting.AMOUNT
    assert spoken[-1] == words.say("topup_ask_amount", EN)
    assert desk.answer("two dollars", EN, is_confirmation, is_decline) and desk.waiting is Waiting.CONFIRM
    assert "$2" in spoken[-1] and "4 5 6 7" in spoken[-1] and "EcoCash" in spoken[-1]
    assert desk.answer("yes", EN, is_confirmation, is_decline)
    assert ("top_up", "263771234567", 2.0, "ecocash") in FakeClient.log
    assert spoken[-1] == words.say("topup_paid", EN, amount="$2")


def test_voice_top_up_no_means_nothing_is_sent(monkeypatch) -> None:
    desk, spoken, _store, _pv = make(monkeypatch, key_source="account", api_key="tok", phone="263771234567")
    desk.on_command("topup", "top up 5 dollars", EN)
    assert desk.waiting is Waiting.CONFIRM
    assert desk.answer("no", EN, is_confirmation, is_decline)
    assert spoken[-1] == words.say("topup_cancelled", EN) and not FakeClient.log


def test_failed_payment_is_said(monkeypatch) -> None:
    desk, spoken, _store, _pv = make(monkeypatch, key_source="account", api_key="tok", phone="263771234567")
    FakeClient.final = acc.TopUpStatus.FAILED
    assert not desk.top_up(1, EN)
    assert spoken[-1] == words.say("topup_failed", EN)


def test_top_up_without_account_opens_setup(monkeypatch) -> None:
    desk, _spoken, _store, _pv = make(monkeypatch)
    assert desk.on_command("topup", "top up", EN) == "setup"
    assert desk.on_command("setup", "set up inzwi", EN) == "setup"


def test_balance_line(monkeypatch) -> None:
    desk, _spoken, _store, _pv = make(monkeypatch, key_source="account", api_key="tok", phone="263771234567")
    assert desk.balance_line(EN) == words.say("balance", EN, balance="$1.10")
    assert desk.state()["wallet"] == "EcoCash"


# ---------------------------------------------------------------------- spoken setup
def test_setup_by_voice_from_language_to_top_up(monkeypatch) -> None:
    desk, spoken, store, _pv = make(monkeypatch)
    g, langs = guide(desk, spoken)
    assert g.needed
    g.start(EN)
    assert g.step is Step.LANGUAGE and spoken[-1].endswith("?")
    g.answer("Shona")
    assert langs == [SN] and g.step is Step.CREDIT and spoken[-1].endswith("?")
    g.answer("account")
    assert g.step is Step.PHONE and spoken[-1].endswith("?")
    g.answer("zero seven seven, one two three four five six seven")
    assert g.step is Step.PHONE_CHECK and "0 7 7 1 2 3 4 5 6 7" in spoken[-1]
    g.answer("hongu")
    assert ("sign_up", "263771234567", "sn") in FakeClient.log and g.step is Step.TOP_UP
    g.answer("piri")
    assert g.step is Step.TOP_UP_CONFIRM and "$2" in spoken[-1]
    g.answer("hongu")
    assert not g.active and store.settings.setup_done
    assert ("top_up", "263771234567", 2.0, "ecocash") in FakeClient.log


def test_setup_reads_the_number_back_and_no_asks_again(monkeypatch) -> None:
    desk, spoken, _store, _pv = make(monkeypatch)
    g, _ = guide(desk, spoken)
    g.start(EN, from_language=False)
    g.answer("an account please")
    g.answer("one two three")
    assert g.step is Step.PHONE and spoken[-1] == words.say("phone_bad", EN)
    g.answer("0771234567")
    g.answer("no")
    assert g.step is Step.PHONE and not FakeClient.log


def test_setup_later_and_not_now(monkeypatch) -> None:
    desk, spoken, store, _pv = make(monkeypatch)
    g, _ = guide(desk, spoken)
    g.start(EN, from_language=False)
    g.answer("later")
    assert not g.active and store.settings.setup_done and spoken[-1] == words.say("setup_later", EN)

    desk, spoken, store, _pv = make(monkeypatch, key_source="account", api_key="tok", phone="263771234567")
    g, _ = guide(desk, spoken)
    g.start(EN, from_language=False)
    g.answer("account")
    assert g.step is Step.TOP_UP  # already has an account: straight to the amounts
    g.answer("not now")
    assert not g.active and spoken[-1] == words.say("setup_done", EN) and not FakeClient.log


def test_setup_own_key_and_no_accounts(monkeypatch) -> None:
    desk, spoken, _store, _pv = make(monkeypatch)
    g, _ = guide(desk, spoken)
    g.start(EN, from_language=False)
    g.answer("I have a key")
    assert not g.active and spoken[-1] == words.say("setup_own_key", EN)

    desk, spoken, _store, _pv = make(monkeypatch)
    monkeypatch.delenv("INZWI_ACCOUNT_URL")
    monkeypatch.setattr(acc, "DEFAULT_ACCOUNT_URL", "")  # a build with no server
    g, _ = guide(desk, spoken)
    g.start(EN, from_language=False)
    g.answer("account")
    assert not g.active and words.say("accounts_unavailable", EN) in spoken[-1]


def test_setup_sign_up_failure_ends_setup(monkeypatch) -> None:
    desk, spoken, store, _pv = make(monkeypatch)
    FakeClient.fail_sign_up = True
    g, _ = guide(desk, spoken)
    g.start(EN, from_language=False)
    g.answer("account")
    g.answer("0771234567")
    g.answer("yes")
    assert not g.active and store.settings.setup_done and spoken[-1] == words.say("setup_account_failed", EN)


def test_setup_unclear_answer_asks_again(monkeypatch) -> None:
    desk, spoken, _store, _pv = make(monkeypatch)
    g, _ = guide(desk, spoken)
    g.start(EN, from_language=False)
    g.answer("banana")
    assert g.step is Step.CREDIT and spoken[-1].startswith(words.say("setup_again", EN))


# ---------------------------------------------------------------------- words
def test_credit_words() -> None:
    assert words.credit_command("set up Inzwi") == "setup"
    assert words.credit_command("top up my balance") == "topup"
    assert words.credit_command("ndoda kuisa mari") == "topup"
    assert words.credit_command("what's my balance") == "balance"
    assert words.credit_command("open chrome") is None
    assert words.is_stop_word("stop") and not words.is_stop_word("stop the music")
    for key, table in words.PHRASES.items():
        assert LanguageMode.EN in table, key
