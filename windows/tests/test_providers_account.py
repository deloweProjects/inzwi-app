"""providers.account: the Inzwi account client, amounts and Zimbabwe phone numbers."""

from __future__ import annotations

import json

import pytest

from src.providers import account as acc


class FakeServer:
    """A transport that answers like the Inzwi account server."""

    def __init__(self, statuses: list[str] | None = None) -> None:
        self.calls: list[tuple[str, str, dict, dict | None]] = []
        self.statuses = list(statuses or ["pending", "paid"])

    def __call__(self, method: str, url: str, headers: dict, body: bytes | None, timeout: float) -> tuple[int, bytes]:
        data = json.loads(body) if body else None
        self.calls.append((method, url, headers, data))
        if url.endswith("/accounts"):
            return 200, json.dumps({"account_id": "acc_1", "token": "tok", "base_url": "http://srv/v1", "balance_usd": 0.1}).encode()
        if url.endswith("/balance"):
            return 200, json.dumps({"balance_usd": 1.1, "can_spend": True}).encode()
        if url.endswith("/topups"):
            return 200, json.dumps({"id": "top_1", "status": "pending"}).encode()
        if "/topups/" in url:
            return 200, json.dumps({"id": "top_1", "status": self.statuses.pop(0) if self.statuses else "paid"}).encode()
        if url.endswith("/key"):
            return (200, b'{"can_spend": true}') if headers.get("Authorization") == "Bearer good" else (401, b"no")
        return 404, b""


def test_sign_up_balance_and_top_up() -> None:
    server = FakeServer()
    grant = acc.AccountClient("http://srv/", transport=server).sign_up("263771234567", "en", "dev")
    assert grant.token == "tok" and grant.base_url == "http://srv/v1" and grant.balance_usd == 0.1
    assert server.calls[0][3] == {"phone": "263771234567", "language": "en", "device": "dev"}

    client = acc.AccountClient("http://srv", "tok", transport=server)
    assert client.balance() == acc.Balance(True, 1.1)
    assert server.calls[-1][2]["Authorization"] == "Bearer tok"
    started = client.start_top_up("263771234567", 2, "ecocash")
    assert started.status is acc.TopUpStatus.PENDING
    assert server.calls[-1][3]["amount"] == "2.00"
    pending: list[int] = []
    end = client.wait_for_top_up(started.id, sleep=lambda _s: None, on_pending=pending.append)
    assert end.status is acc.TopUpStatus.PAID and pending == [1]


def test_top_up_amount_limits_and_timeout() -> None:
    client = acc.AccountClient("http://srv", "tok", transport=FakeServer(["pending"] * 100))
    with pytest.raises(ValueError):
        client.start_top_up("263771234567", 100, "ecocash")
    end = client.wait_for_top_up("top_1", timeout_s=8, every_s=4, sleep=lambda _s: None)
    assert end.status is acc.TopUpStatus.PENDING


def test_errors_raise() -> None:
    client = acc.AccountClient("http://srv", transport=lambda *a: (429, b"slow down"))
    with pytest.raises(acc.AccountError) as info:
        client.balance()
    assert info.value.status == 429
    with pytest.raises(acc.AccountError):
        acc.AccountClient("").balance()


def test_check_key() -> None:
    assert acc.check_key("good", "http://srv/v1", transport=FakeServer())
    assert not acc.check_key("bad", "http://srv/v1", transport=FakeServer())
    assert not acc.check_key("x", transport=lambda *a: (200, b'{"can_spend": false}'))


@pytest.mark.parametrize("text, usd", [("top up 2 dollars", 2.0), ("five", 5.0), ("$1.50", 1.5), ("piri", 2.0),
                                       ("tshumi", 10.0), ("100 dollars", None), ("some money", None)])
def test_amount_in(text: str, usd: float | None) -> None:
    assert acc.amount_in(text) == usd


def test_spoken_amount() -> None:
    assert acc.spoken_amount(2) == "$2" and acc.spoken_amount(2.5) == "$2.50"


@pytest.mark.parametrize("raw, msisdn", [("0771234567", "263771234567"), ("+263 77 123 4567", "263771234567"),
                                         ("771234567", "263771234567"), ("00263711234567", "263711234567"),
                                         ("0121234567", None), ("12345", None)])
def test_normalize_zw(raw: str, msisdn: str | None) -> None:
    assert acc.normalize_zw(raw) == msisdn


def test_digits_from_speech() -> None:
    assert acc.digits_from_speech("zero seven seven, one two three four five six seven") == "0771234567"
    assert acc.digits_from_speech("oh double seven 123 4567") == "0771234567"
    assert acc.digits_from_speech("077 123 4567") == "0771234567"


def test_wallets_and_spoken_number() -> None:
    assert acc.wallet_name("263771234567") == "EcoCash"
    assert acc.wallet_name("263781234567") == "EcoCash"
    assert acc.wallet_name("263711234567") == "OneMoney"
    assert acc.wallet_name("263731234567") == "Telecash"
    assert acc.spoken_ending("263771234567") == "4 5 6 7"
    assert acc.spoken_number("263771234567") == "0 7 7 1 2 3 4 5 6 7"


def test_use_account_and_url() -> None:
    env: dict[str, str] = {"INZWI_ACCOUNT_URL": "http://srv/"}
    assert acc.account_url("", env) == "http://srv"
    assert acc.account_url("http://saved", env) == "http://saved"
    acc.use_account("tok", "http://srv/v1", env)
    assert env["CAIMEX_API_KEY"] == "tok" and env["CAIMEX_BASE_URL"] == "http://srv/v1"


def test_providers_reconnect_reopens_with_the_new_key() -> None:
    from src.providers import Providers, Task

    env = {"CAIMEX_API_KEY": "", "INZWI_MODELS": "auto"}
    opened: list[tuple[str, str]] = []
    pv = Providers(env=env, opener=lambda url, key: opened.append((url, key)) or object(), path="nonexistent.json")
    assert pv.client(Task.CHAT_FAST) is None  # no key yet
    heard: list[bool] = []
    pv.on_change(lambda: heard.append(True))
    acc.use_account("tok", "http://srv/v1", env)
    pv.reconnect("caimex")
    assert pv.client(Task.CHAT_FAST) is not None and opened == [("http://srv/v1", "tok")] and heard == [True]


def test_account_url_falls_back_to_the_built_in_server(monkeypatch):

    monkeypatch.setattr(acc, "DEFAULT_ACCOUNT_URL", "https://built.in/")
    assert acc.account_url("", {}) == "https://built.in"
    assert acc.account_url("", {"INZWI_ACCOUNT_URL": "https://env.test"}) == "https://env.test"
    assert acc.account_url("https://saved.test", {"INZWI_ACCOUNT_URL": "https://env.test"}) == "https://saved.test"
