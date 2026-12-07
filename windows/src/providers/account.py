"""The Inzwi account: the easy way to get AI credit (same design as Android: android/docs/ACCOUNTS.md).

The computer holds no merchant or CAIMEx secrets. It talks to the Inzwi account server, which
makes an account from a phone number (no password: the EcoCash PIN on the first top-up proves the
number is yours), gives this computer a personal token plus an OpenAI-compatible address
(``base_url``), forwards requests to CAIMEx with the real key while counting what each user spends,
and charges EcoCash / OneMoney.

Because the server speaks the same API as CAIMEx (``GET /v1/key`` included), the rest of Inzwi works
unchanged: the token is the CAIMEx "API key" and ``base_url`` is the gateway address
(:func:`use_account` puts them where :class:`~src.providers.hub.Providers` reads them).
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Callable, MutableMapping

log = logging.getLogger("inzwi.account")

MIN_USD = 0.5
MAX_USD = 50.0
AMOUNTS_USD = (1.0, 2.0, 5.0, 10.0)  # small amounts first: most people top up a little, often


class AccountError(Exception):
    def __init__(self, status: int, body: str = "") -> None:
        super().__init__(f"account server answered {status}: {body[:200]}")
        self.status = status
        self.body = body


@dataclass(frozen=True)
class AccountGrant:
    account_id: str
    token: str
    base_url: str
    balance_usd: float | None


@dataclass(frozen=True)
class Balance:
    can_spend: bool | None
    remaining_usd: float | None


class TopUpStatus(str, Enum):
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class TopUp:
    id: str
    status: TopUpStatus
    message: str = ""
    balance_usd: float | None = None


Transport = Callable[[str, str, dict, bytes | None, float], tuple[int, bytes]]


def _urllib_transport(method: str, url: str, headers: dict, body: bytes | None, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - our own server
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read() or b""


def _number(value: Any) -> float | None:
    try:
        return None if value is None or isinstance(value, bool) else float(value)
    except (TypeError, ValueError):
        return None


class AccountClient:
    def __init__(self, account_url: str, token: str = "", transport: Transport | None = None) -> None:
        self.base = (account_url or "").strip().rstrip("/")
        self.token = token
        self.transport = transport or _urllib_transport

    def sign_up(self, msisdn: str, language: str, device: str) -> AccountGrant:
        """Make (or find again) the account for this phone number."""
        data = self._call("POST", "/accounts", {"phone": msisdn, "language": language, "device": device})
        return AccountGrant(str(data.get("account_id", "")), str(data["token"]),
                            str(data.get("base_url") or f"{self.base}/v1"), _number(data.get("balance_usd")))

    def balance(self) -> Balance:
        data = self._call("GET", "/balance")
        can = data.get("can_spend")
        return Balance(can if isinstance(can, bool) else None, _number(data.get("balance_usd")))

    def start_top_up(self, msisdn: str, amount_usd: float, method: str) -> TopUp:
        """Ask the server to send an EcoCash (or OneMoney) payment request to ``msisdn``."""
        if not MIN_USD <= amount_usd <= MAX_USD:
            raise ValueError("amount out of range")
        return read_top_up(self._call("POST", "/topups", {"phone": msisdn, "amount": money(amount_usd),
                                                         "currency": "USD", "method": method}))

    def top_up_status(self, top_up_id: str) -> TopUp:
        return read_top_up(self._call("GET", "/topups/" + urllib.parse.quote(top_up_id, safe="")))

    def wait_for_top_up(self, top_up_id: str, timeout_s: float = 120, every_s: float = 4,
                        sleep: Callable[[float], None] = time.sleep,
                        on_pending: Callable[[int], None] = lambda _round: None) -> TopUp:
        """Poll until paid or failed, or ``timeout_s`` passes (finding the PIN prompt can take a minute).
        ``on_pending`` runs before each wait, so the app can say "still waiting"."""
        waited, rounds = 0.0, 0
        while True:
            try:
                t = self.top_up_status(top_up_id)
            except Exception as exc:  # the network dropped: keep trying until the time is up
                t = TopUp(top_up_id, TopUpStatus.UNKNOWN, str(exc))
            if t.status in (TopUpStatus.PAID, TopUpStatus.FAILED):
                return t
            if waited >= timeout_s:
                return t if t.status is TopUpStatus.UNKNOWN else replace(t, status=TopUpStatus.PENDING)
            rounds += 1
            on_pending(rounds)
            sleep(every_s)
            waited += every_s

    # ------------------------------------------------------------------ transport
    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        if not self.base:
            raise AccountError(0, "no account server set")
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        status, raw = self.transport(method, self.base + path, headers, data, 20.0 if method == "POST" else 10.0)
        text = raw.decode("utf-8", "replace")
        if not 200 <= status < 300:
            raise AccountError(status, text)
        parsed = json.loads(text) if text.strip() else {}
        return parsed if isinstance(parsed, dict) else {}


def read_top_up(data: dict) -> TopUp:
    status = str(data.get("status", "")).lower()
    if status in ("pending", "sent", "awaiting", "awaiting delivery", "created"):
        s = TopUpStatus.PENDING
    elif status in ("paid", "success", "successful", "charged", "completed"):
        s = TopUpStatus.PAID
    elif status in ("failed", "cancelled", "canceled", "declined", "expired", "error"):
        s = TopUpStatus.FAILED
    else:
        s = TopUpStatus.UNKNOWN
    return TopUp(str(data.get("id", "")), s, str(data.get("message", "")), _number(data.get("balance_usd")))


# ---------------------------------------------------------------------- amounts
def money(usd: float) -> str:
    return f"{usd:.2f}"


def spoken_amount(usd: float) -> str:
    """'$2' or '$2.50', the way a person says it."""
    return f"${int(usd)}" if float(usd).is_integer() else f"${money(usd)}"


_AMOUNT_WORDS = {
    "one": 1.0, "two": 2.0, "three": 3.0, "five": 5.0, "ten": 10.0, "twenty": 20.0,
    "imwe": 1.0, "piri": 2.0, "nhatu": 3.0, "shanu": 5.0, "gumi": 10.0,
    "kunye": 1.0, "mbili": 2.0, "ntathu": 3.0, "nhlanu": 5.0, "tshumi": 10.0,
}


def amount_in(text: str) -> float | None:
    """'top up 2 dollars', 'five', '$1.50' -> the amount, if it is allowed."""
    t = (text or "").lower()
    m = re.search(r"(\d+(?:[.,]\d{1,2})?)", t)
    if m:
        value = float(m.group(1).replace(",", "."))
        return value if MIN_USD <= value <= MAX_USD else None
    for word, value in _AMOUNT_WORDS.items():
        if re.search(rf"\b{word}\b", t):
            return value
    return None


# ---------------------------------------------------------------------- phone numbers
_VALID = re.compile(r"^2637[1378]\d{7}$")
_DIGIT_WORDS = {"zero": "0", "oh": "0", "o": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
                "six": "6", "seven": "7", "eight": "8", "nine": "9", "double": "*", "triple": "**"}


def digits_from_speech(text: str) -> str:
    """'zero seven seven, one two three...' or '077 123 4567' -> '0771234567'. 'double seven' -> '77'."""
    out: list[str] = []
    repeat = 1
    for token in re.findall(r"[a-z]+|\d", (text or "").lower()):
        if token in ("double", "triple"):
            repeat = 2 if token == "double" else 3
            continue
        d = token if token.isdigit() else _DIGIT_WORDS.get(token, "")
        if d and d not in "*":
            out.append(d * repeat)
        repeat = 1
    return "".join(out)


def normalize_zw(raw: str) -> str | None:
    """A Zimbabwe mobile number in the shape EcoCash and OneMoney need (2637XXXXXXXX), or None."""
    d = re.sub(r"\D", "", raw or "")
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("263"):
        pass
    elif d.startswith("0") and len(d) == 10:
        d = "263" + d[1:]
    elif d.startswith("7") and len(d) == 9:
        d = "263" + d
    return d if _VALID.match(d) else None


def wallet(msisdn: str) -> str:
    """077/078 Econet = EcoCash, 071 NetOne = OneMoney, 073 Telecel = Telecash."""
    c = msisdn[4:5]
    return "ecocash" if c in ("7", "8") else "onemoney" if c == "1" else "telecash"


def wallet_name(msisdn: str) -> str:
    return {"ecocash": "EcoCash", "onemoney": "OneMoney"}.get(wallet(msisdn), "Telecash")


def spoken_ending(msisdn: str) -> str:
    """'4 5 6 7': the last four digits, spaced so a voice reads them one by one."""
    return " ".join(msisdn[-4:])


def spoken_number(msisdn: str) -> str:
    """'0 7 7 1 2 3 ...': the whole number in local form, digit by digit, to read back."""
    local = "0" + msisdn[3:] if msisdn.startswith("263") else msisdn
    return " ".join(local)


# ---------------------------------------------------------------------- the connection
# The Inzwi account server built into releases, so a fresh install can make an account without
# any setup file (the Windows twin of Android's -Pinzwi.accountUrl). '' = none in this build.
DEFAULT_ACCOUNT_URL = "https://inzwi.onrender.com"


def account_url(saved: str = "", env: MutableMapping[str, str] | None = None) -> str:
    """The account server: the saved one, else INZWI_ACCOUNT_URL, else the built-in one.
    '' = no accounts in this build."""
    env = os.environ if env is None else env
    return (saved or env.get("INZWI_ACCOUNT_URL", "") or DEFAULT_ACCOUNT_URL).strip().rstrip("/")


def use_account(token: str, base_url: str, env: MutableMapping[str, str] | None = None) -> None:
    """Point CAIMEx at the account server: the token is the key, the server's /v1 the gateway.
    Call before the brain is made, or call :meth:`Providers.reconnect` afterwards."""
    env = os.environ if env is None else env
    env["CAIMEX_API_KEY"] = token
    env["CAIMEX_BASE_URL"] = base_url


CAIMEX_URL = "https://api.caimex.ai/v1"


def check_key(key: str, base_url: str = CAIMEX_URL, transport: Transport | None = None) -> bool:
    """Does this key work? Asks the gateway's free ``GET /key`` (CAIMEx and the account server both
    have it). True unless it is refused or says it can't spend."""
    send = transport or _urllib_transport
    try:
        status, raw = send("GET", base_url.rstrip("/") + "/key", {"Authorization": f"Bearer {key}",
                                                                  "Accept": "application/json"}, None, 10.0)
    except Exception as exc:
        log.info("key check failed: %s", type(exc).__name__)
        return False
    if not 200 <= status < 300:
        return False
    try:
        data = json.loads(raw.decode("utf-8", "replace") or "{}")
    except ValueError:
        return True
    return not (isinstance(data, dict) and data.get("can_spend") is False)
