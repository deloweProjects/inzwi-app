"""safety: the Safety Lock decision, private fields, tool read-only rules, lock wording."""

from __future__ import annotations

import pytest

from src.core.contracts import ActionPlan, ModelTier, RiskLevel, UIElement
from src.safety.lock import hold_message
from src.safety.privacy import is_sensitive_field, redacted_name, typing_refusal
from src.safety.risk import element_is_risky, is_high_risk_text, needs_confirmation, risk_is_high
from src.safety.tools import tool_is_read_only


def _plan(action="click", risk=RiskLevel.LOW, tool=None):
    return ActionPlan(action=action, element_id="1", text_input=None, reply="", new_language=None, risk=risk,
                      model_tier=ModelTier.FAST, reason="", done=True, tool=tool)


def _el(name, sensitive=False):
    return UIElement("1", name, "ButtonControl", (0, 0, 1, 1), is_sensitive=sensitive)


def test_model_high_risk_always_holds():
    assert needs_confirmation(_plan(risk=RiskLevel.HIGH), _el("Next"))
    assert risk_is_high("HIGH") and not risk_is_high("low")


def test_risky_element_name_raises_risk_the_model_missed():
    assert needs_confirmation(_plan(), _el("Send"))
    assert needs_confirmation(_plan(), _el("Delete forever"))
    assert not needs_confirmation(_plan(), _el("Compose"))
    assert not element_is_risky(None)


def test_mcp_tools_hold_unless_known_read_only():
    plan = _plan("mcp_call", tool={"name": "files__write_file"})
    assert needs_confirmation(plan, None)  # unknown: ask
    assert not needs_confirmation(plan, None, lambda n: True)
    assert needs_confirmation(plan, None, lambda n: False)


@pytest.mark.parametrize("text,want", [("pay now", True), ("display settings", False), ("tumira", True),
                                       ("checkout", True), ("open notes", False)])
def test_risk_words(text, want):
    assert is_high_risk_text(text) is want


@pytest.mark.parametrize("name,aid,pw,want", [
    ("Password", "", False, True), ("", "txtPinCode", False, True), ("Shopping", "", False, False),
    ("Cards", "", False, False), ("Card number", "", False, True), ("Anything", "", True, True),
])
def test_private_fields(name, aid, pw, want):
    assert is_sensitive_field(name, aid, pw) is want


def test_redacted_name_keeps_only_the_keyword():
    assert redacted_name("Password: hunter2") == "Password field: [REDACTED_SENSITIVE_FIELD]"
    assert redacted_name("x", "txtOtp") == "OTP field: [REDACTED_SENSITIVE_FIELD]"


def test_never_types_into_private_fields():
    assert typing_refusal(_el("Password", sensitive=True))
    assert typing_refusal(_el("Search")) is None


@pytest.mark.parametrize("name,configured,hint,destructive,want", [
    ("read_text_file", (), None, None, True), ("write_file", (), None, None, False),
    ("search_and_delete", (), None, None, False), ("create_entities", ("create_entities",), None, None, True),
    ("anything", (), True, None, True), ("read_thing", (), None, True, False), ("frobnicate", (), None, None, False),
])
def test_tool_read_only(name, configured, hint, destructive, want):
    assert tool_is_read_only(name, configured, hint, destructive) is want


def test_hold_message():
    assert hold_message("click on 'Send'") == "Safety Lock: this will click on 'Send'. Say Confirm to proceed, or Cancel to stop."
