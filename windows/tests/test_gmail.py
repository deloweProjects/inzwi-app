"""Gmail send skill: recipient protocol, draft + Safety Lock, and the CAIMEx busy retry."""

from __future__ import annotations

from typing import Any

import pytest

from src.core.contracts import LanguageMode, RiskLevel, ScreenSnapshot, UIElement
from src.skills.gmail import EmailSkill, find_emails, from_profile, parse_suggestion, spoken_to_email


@pytest.fixture(autouse=True)
def _private_profile(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("INZWI_PROFILE_PATH", str(tmp_path / "profile.json"))


# --------------------------------------------------------------------------- pure helpers
@pytest.mark.parametrize("said, email", [
    ("viola dot moyo at gmail dot com", "viola.moyo@gmail.com"),
    ("Viola.Moyo@Gmail.com", "viola.moyo@gmail.com"),
    ("send it to n02420414f at students dot nust dot ac dot zw", "n02420414f@students.nust.ac.zw"),
])
def test_spoken_and_written_addresses(said: str, email: str) -> None:
    assert find_emails(said) == [email]


def test_plain_names_are_not_addresses() -> None:
    assert find_emails("Viola") == [] and spoken_to_email("meet at the library") == "meet at the library"


def test_profile_lookup_matches_all_name_words() -> None:
    facts = ["The user's mom's email is mai@example.com.", "Viola's email is viola@nust.ac.zw.",
             "The user likes jazz."]
    assert [c.email for c in from_profile("Viola", facts)] == ["viola@nust.ac.zw"]
    assert [c.email for c in from_profile("mom", facts)] == ["mai@example.com"]
    assert from_profile("Brandon", facts) == []


def test_parse_gmail_suggestion_row() -> None:
    c = parse_suggestion("Viola Moyo <viola.moyo@gmail.com>")
    assert c is not None and c.name == "Viola Moyo" and c.email == "viola.moyo@gmail.com"
    assert parse_suggestion("Compose") is None


# --------------------------------------------------------------------------- skill with fakes
class Ctl:
    def __init__(self) -> None:
        self.typed = ""

    def SetFocus(self) -> None: ...

    def SendKeys(self, text: str, **_kw: Any) -> None:
        self.typed += text


class FakeReader:
    def __init__(self, screens: list[list[tuple[str, str]]]) -> None:
        self.screens, self.i, self.controls, self.target = screens, -1, {}, None

    def set_target(self, hwnd: int) -> None:
        self.target = hwnd

    def capture(self) -> ScreenSnapshot:
        self.i = min(self.i + 1, len(self.screens) - 1)
        els = [UIElement(str(n), name, ct, (0, 0, 1, 1)) for n, (name, ct) in enumerate(self.screens[self.i])]
        self.controls = {e.id: Ctl() for e in els}
        return ScreenSnapshot("Gmail", els, "")

    def get_control(self, element_id: str) -> Any:
        return self.controls.get(element_id)


class FakeDesktop:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def open_url(self, url: str, timeout: float = 12.0) -> int:
        self.urls.append(url)
        return 77


class FakeProfile:
    def __init__(self, facts: list[str]) -> None:
        self.facts = facts

    def as_list(self) -> list[str]:
        return list(self.facts)


DRAFT = [("To recipients", "EditControl"), ("Subject", "EditControl"), ("Send ‪(Ctrl-Enter)‬", "ButtonControl"),
         ("Send options", "ButtonControl")]


def skill(screens: list[list[tuple[str, str]]], facts: list[str] | None = None) -> tuple[EmailSkill, FakeDesktop]:
    desk = FakeDesktop()
    return EmailSkill(desk, FakeReader(screens), FakeProfile(facts or []), sleep=lambda s: None), desk


def test_known_contact_gives_a_locked_send_with_readback() -> None:
    s, desk = skill([DRAFT], ["Viola's email is viola@nust.ac.zw."])
    res = s.prepare("Viola", "Good morning", "Hi Viola, good morning!")
    assert res.pending is not None and res.pending.element_id == "2"
    assert res.pending.risk is RiskLevel.HIGH and res.pending.action == "click"
    assert "viola@nust.ac.zw" in res.pending.reply and "good morning" in res.pending.reply.lower()
    assert "to=viola%40nust.ac.zw" in desk.urls[-1] and "su=Good%20morning" in desk.urls[-1]
    assert res.offer_remember is None  # already saved


def test_gmail_suggestions_used_when_profile_has_nothing() -> None:
    blank = [("To recipients", "EditControl")]
    suggest = [("To recipients", "EditControl"), ("Viola Moyo viola.moyo@gmail.com", "ListItemControl"),
               ("Google Account: Nyasha (n02420414f@students.nust.ac.zw)", "ButtonControl")]
    s, desk = skill([blank, suggest, DRAFT])
    res = s.prepare("Viola", "Hi", "Good morning")
    assert res.pending is not None and "viola.moyo@gmail.com" in res.pending.reply
    assert res.offer_remember is not None and res.offer_remember.email == "viola.moyo@gmail.com"
    assert "to=viola.moyo%40gmail.com" in desk.urls[-1]


def test_several_matches_ask_which_one() -> None:
    s, _ = skill([DRAFT], ["Viola's email is viola@nust.ac.zw.", "Viola's work email is viola@econet.co.zw."])
    res = s.prepare("Viola", "Hi", "Good morning")
    assert res.pending is None and "Which one" in res.reply
    assert "viola@nust.ac.zw" in res.reply and "viola@econet.co.zw" in res.reply


def test_unknown_recipient_asks_for_the_address() -> None:
    s, _ = skill([[("To recipients", "EditControl")]])
    res = s.prepare("Brandon", "Hi", "Good morning")
    assert res.pending is None and "address" in res.reply


def test_spoken_address_skips_lookup() -> None:
    s, desk = skill([DRAFT])
    res = s.prepare("brandon dot k at gmail dot com", "Hi", "Good morning")
    assert res.pending is not None and len(desk.urls) == 1 and "brandon.k%40gmail.com" in desk.urls[0]


def test_missing_body_asks_what_to_say() -> None:
    s, _ = skill([DRAFT])
    assert "say" in s.prepare("Viola", "", "").reply


def test_no_send_button_explains() -> None:
    s, _ = skill([[("Sign in", "ButtonControl")]], ["Viola's email is viola@nust.ac.zw."])
    res = s.prepare("Viola", "Hi", "Good morning")
    assert res.pending is None and "Send button" in res.reply


# --------------------------------------------------------------------------- main wiring
def test_send_email_end_to_end_with_confirm_and_remember_offer() -> None:
    from tests.test_main import make_app, plan

    p = plan(action="send_email", element_id=None, reply="Sure.")
    p.email = {"to": "Viola", "subject": "Hi", "body": "Good morning"}
    app, hud, voice, reader, brain = make_app([p])
    blank = [("To recipients", "EditControl")]
    suggest = [("Viola Moyo viola.moyo@gmail.com", "ListItemControl")]
    fake_reader = FakeReader([blank, suggest, DRAFT])
    from src.skills.gmail import EmailSkill as ES
    app.agent.email = ES(FakeDesktop(), fake_reader, FakeProfile([]), sleep=lambda s: None)
    clicked: list[str] = []
    app.executor.confirm_pending = lambda: (clicked.append("send"),  # type: ignore[method-assign]
                                            __import__("src.core.contracts", fromlist=["ExecutionResult"]).ExecutionResult(True))[1]
    app.executor._pending = app.state.pending_confirmation
    app.handle_command("send an email to Viola and say good morning")
    assert app.state.pending_confirmation is not None
    assert "viola.moyo@gmail.com" in voice.spoken[-1][0] and voice.spoken[-1][0].startswith("Safety Lock")
    app.handle_command("yes")
    assert clicked == ["send"]
    assert "remember" in voice.spoken[-1][0] and "viola.moyo@gmail.com" in voice.spoken[-1][0]


# --------------------------------------------------------------------------- CAIMEx busy
def test_busy_caimex_retries_then_says_busy_not_offline() -> None:
    from tests.test_brain_voice import make_client, plan_json, snapshot

    class Busy(Exception):
        status_code = 402

    client, mock = make_client(Busy("Budget limit reached (too many concurrent requests)"),
                               plan_json(reply="Hello!"))
    client._busy_sleep = lambda s: None
    assert client.plan("hi", snapshot(), LanguageMode.EN).reply == "Hello!"

    client, mock = make_client(*[Busy("too many concurrent requests")] * 6)
    client._busy_sleep = lambda s: None
    reply = client.plan("hi", snapshot(), LanguageMode.EN).reply
    assert "busy" in reply and "connection" not in reply


def test_glued_container_row_is_dropped() -> None:
    from src.skills.gmail import leaf_rows
    found = [(27, "Huldah Nkomon02421111x@students.nust.ac.zw"), (31, "Huldah Nkomo n02421111x@students.nust.ac.zw")]
    assert leaf_rows(found) == ["Huldah Nkomo n02421111x@students.nust.ac.zw"]


def test_busy_router_falls_through_to_the_direct_model_without_waiting() -> None:
    from tests.test_brain_voice import make_client, plan_json, snapshot

    class Busy(Exception):
        status_code = 402

    client, mock = make_client(Busy("too many concurrent requests"), Busy("too many concurrent requests"),
                               plan_json(reply="Hello!"))
    waits: list[float] = []
    client._busy_sleep = waits.append
    assert client.plan("hi", snapshot(), LanguageMode.EN).reply == "Hello!"
    models = [c.kwargs["model"] for c in mock.chat.completions.create.call_args_list]
    assert models[-1] == client.busy_fallback_model and waits == []


def test_budget_402_is_not_retried_and_says_top_up() -> None:
    """The key endpoint says the money is gone: no retries, offline mode, and a kind reply that
    says what still works and what to do next."""
    from src.core import netstate
    from tests.test_brain_voice import make_client, plan_json, snapshot

    class Budget(Exception):
        status_code = 402

    client, mock = make_client(*[Budget("Budget limit reached (too many concurrent requests)")] * 6)
    client.budget_status = lambda: {"can_spend": False, "workspace_budget_reached": True}
    waits: list[float] = []
    client._busy_sleep = waits.append
    try:
        reply = client.plan("hi", snapshot(), LanguageMode.EN).reply
        assert waits == [] and "top up" in reply and "offline" in reply and "help" in reply
        assert netstate.CAIMEX.no_credit and netstate.CAIMEX.is_down
        assert all(c.kwargs.get("max_tokens") for c in mock.chat.completions.create.call_args_list)
    finally:
        netstate.reset_all()


def test_budget_402_while_the_key_can_spend_is_just_busy() -> None:
    """Same 402 words, but the key endpoint says it can spend: busy, never offline."""
    from src.core import netstate
    from tests.test_brain_voice import make_client, snapshot

    class Budget(Exception):
        status_code = 402

    client, mock = make_client(*[Budget("Budget limit reached (too many concurrent requests)")] * 6)
    client.budget_status = lambda: {"can_spend": True, "workspace_budget_reached": False}
    client._busy_sleep = lambda s: None
    reply = client.plan("hi", snapshot(), LanguageMode.EN).reply
    assert "busy" in reply and not netstate.CAIMEX.no_credit and not netstate.CAIMEX.is_down
