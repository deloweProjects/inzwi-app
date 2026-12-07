"""providers/credit.py: telling "out of credit" from "busy", and leaving offline mode by itself."""

from __future__ import annotations

from src.core import netstate
from src.providers.credit import CreditCheck, is_suspicious, read_key_state, says_no_credit


class Err(Exception):
    def __init__(self, msg: str, status: int | None = None) -> None:
        super().__init__(msg)
        self.status_code = status


AMBIGUOUS = Err("Budget limit reached (too many concurrent requests)", 402)


def test_key_state_reads_caimex_fields() -> None:
    assert read_key_state({"can_spend": True, "workspace_budget_reached": False}) is True
    assert read_key_state({"can_spend": False}) is False
    assert read_key_state({"workspace_budget_reached": True, "can_spend": True}) is False
    assert read_key_state({"remaining": "0.00"}) is False
    assert read_key_state({"data": {"limit_remaining": 0}}) is False
    assert read_key_state({"data": {"usage": "1.99"}}) is None
    assert read_key_state(None) is None


def test_error_words() -> None:
    assert says_no_credit(Err("You exceeded your current quota", 429))
    assert says_no_credit(Err("Your credit balance is too low", 400))
    assert says_no_credit(Err("insufficient_credits", 402))
    assert not says_no_credit(AMBIGUOUS)  # CAIMEx uses these words for load too
    assert is_suspicious(AMBIGUOUS) and not is_suspicious(Err("Bad request", 400))
    assert not is_suspicious(Err("rate limit", 429))


def test_ambiguous_402_asks_the_key_endpoint_once() -> None:
    calls: list = []
    check = CreditCheck(fetch=lambda c: calls.append(c) or {"can_spend": False})
    assert check.out_of_credit(AMBIGUOUS, "client") is True
    assert check.out_of_credit(AMBIGUOUS, "client") is True
    assert calls == ["client"]  # cached: a burst of failures asks once
    busy = CreditCheck(fetch=lambda c: {"can_spend": True})
    assert busy.out_of_credit(AMBIGUOUS, "client") is False


def test_unknown_key_state_trusts_only_explicit_words() -> None:
    check = CreditCheck(fetch=lambda c: None)
    assert check.out_of_credit(AMBIGUOUS, None) is False
    assert check.out_of_credit(Err("insufficient_quota", 429), None) is True
    broken = CreditCheck(fetch=lambda c: (_ for _ in ()).throw(OSError("down")))
    assert broken.can_spend(None) is None  # never raises


def test_out_of_credit_stays_offline_until_the_credit_check_passes() -> None:
    netstate.reset_all()
    state = {"spend": False}
    netstate.register_credit_check(lambda: state["spend"])
    try:
        netstate.CAIMEX.mark_no_credit("test")
        assert netstate.CAIMEX.is_down and netstate.MODES.refresh() != netstate.FULL

        class Client:
            def __init__(self) -> None:
                self.models = self

            def list(self, timeout: float = 0) -> list:  # listing models is free: it must not count
                return []

        assert netstate.check_once(Client()) != netstate.FULL
        state["spend"] = True
        assert netstate.check_once(Client()) == netstate.FULL and not netstate.CAIMEX.no_credit
    finally:
        netstate.register_credit_check(None)
        netstate.reset_all()
