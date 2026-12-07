"""Tests for screen_reader.py and executor.py. Owner: Local Agent.

All UIA controls are mocked: no real windows are read or clicked.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import sys

import pytest

from src.core.contracts import (
    MAX_ELEMENTS,
    MAX_PAGE_TEXT_CHARS,
    MAX_TREE_DEPTH,
    REDACTED_PLACEHOLDER,
    ActionPlan,
    ModelTier,
    RiskLevel,
    UIElement,
)
from src.actions.executor import Executor
from src.screen.screen_reader import ScreenReader


# --------------------------------------------------------------------------- fakes
@dataclass
class Rect:
    left: int = 10
    top: int = 10
    right: int = 110
    bottom: int = 40


@dataclass
class FakeControl:
    Name: str = ""
    ControlTypeName: str = "ButtonControl"
    AutomationId: str = ""
    IsOffscreen: bool = False
    IsPassword: bool = False
    BoundingRectangle: Rect = field(default_factory=Rect)
    children: list["FakeControl"] = field(default_factory=list)
    value: str = ""
    clicks: int = 0
    typed: list[str] = field(default_factory=list)
    wheel: list[str] = field(default_factory=list)

    def GetChildren(self) -> list["FakeControl"]:
        return self.children

    def Click(self, **_kw: Any) -> None:
        self.clicks += 1

    def SetFocus(self) -> None:
        pass

    def GetValuePattern(self) -> Any:
        ctl = self

        class _VP:
            def SetValue(self, text: str) -> None:
                ctl.typed.append(text)

        return _VP()

    def WheelDown(self, wheelTimes: int = 1) -> None:
        self.wheel.append(f"down{wheelTimes}")

    def WheelUp(self, wheelTimes: int = 1) -> None:
        self.wheel.append(f"up{wheelTimes}")


def window(*children: FakeControl, title: str = "Test Window") -> FakeControl:
    return FakeControl(Name=title, ControlTypeName="WindowControl", children=list(children))


def reader_for(root: FakeControl) -> ScreenReader:
    return ScreenReader(root_provider=lambda: root)


class FakeHighlighter:
    def __init__(self) -> None:
        self.rects: list[tuple[int, int, int, int]] = []

    def show(self, rect: tuple[int, int, int, int], duration_ms: int) -> None:
        self.rects.append(rect)


def make_plan(action: str = "click", element_id: str | None = "0", risk: RiskLevel = RiskLevel.LOW,
              text: str | None = None) -> ActionPlan:
    return ActionPlan(action=action, element_id=element_id, text_input=text, reply="",
                      new_language=None, risk=risk, model_tier=ModelTier.FAST, reason="test")


def executor_for(root: FakeControl, **kw: Any) -> tuple[Executor, ScreenReader, FakeHighlighter]:
    reader = reader_for(root)
    reader.capture()
    hl = FakeHighlighter()
    return Executor(reader, highlight_ms=0, highlighter=hl, **kw), reader, hl


# --------------------------------------------------------------------------- sensitive detection
@pytest.mark.parametrize("name,aid,is_pw", [
    ("Password", "", False),
    ("", "txtPassword", False),
    ("Enter PIN", "", False),
    ("", "pinCode", False),
    ("CVV", "", False),
    ("API secret", "", False),
    ("One-time OTP", "", False),
    ("Card number", "", False),
    ("Credit card", "", False),
    ("anything", "", True),
])
def test_is_sensitive_true(name: str, aid: str, is_pw: bool) -> None:
    assert ScreenReader.is_sensitive(name, aid, is_pw)


@pytest.mark.parametrize("name", ["Shopping cart", "Spinner", "Apply now", "Search", "Cards", "Hotpot"])
def test_is_sensitive_false_no_substring_false_positives(name: str) -> None:
    assert not ScreenReader.is_sensitive(name, "", False)


def test_password_field_is_masked_and_value_never_leaks() -> None:
    secret = "hunter2-SuperSecret"
    pw = FakeControl(Name=secret, ControlTypeName="EditControl", IsPassword=True, value=secret)
    labelled = FakeControl(Name="PIN", ControlTypeName="EditControl", AutomationId="pinBox")
    normal = FakeControl(Name="Apply")
    snap = reader_for(window(pw, labelled, normal)).capture()

    by_id = {e.id: e for e in snap.elements}
    assert by_id["0"].is_sensitive and by_id["0"].name.endswith(REDACTED_PLACEHOLDER)
    assert by_id["1"].is_sensitive and by_id["1"].name == f"PIN field: {REDACTED_PLACEHOLDER}"
    assert not by_id["2"].is_sensitive and by_id["2"].name == "Apply"
    # The secret must not appear anywhere in what gets sent to CAIMEx.
    assert secret not in repr(snap)
    assert secret not in snap.page_text


# --------------------------------------------------------------------------- filtering
def test_element_cap_is_50_with_sequential_ids_and_lookup_map() -> None:
    buttons = [FakeControl(Name=f"Button {i}") for i in range(120)]
    reader = reader_for(window(*buttons))
    snap = reader.capture()
    assert len(snap.elements) == MAX_ELEMENTS == 50
    assert [e.id for e in snap.elements] == [str(i) for i in range(50)]
    assert reader.get_control("49") is buttons[49]
    assert reader.get_control("50") is None
    assert reader.get_element("3").name == "Button 3"


def test_only_visible_useful_controls_kept() -> None:
    root = window(
        FakeControl(Name="Hidden", IsOffscreen=True),
        FakeControl(Name="Zero size", BoundingRectangle=Rect(0, 0, 0, 0)),
        FakeControl(Name="Pane", ControlTypeName="PaneControl"),
        FakeControl(Name="", ControlTypeName="TextControl"),
        FakeControl(Name="Some paragraph", ControlTypeName="TextControl"),
        FakeControl(Name="Go", ControlTypeName="HyperlinkControl"),
    )
    snap = reader_for(root).capture()
    # Interactive controls come first, then non-empty text.
    assert [(e.name, e.control_type) for e in snap.elements] == [
        ("Go", "HyperlinkControl"), ("Some paragraph", "TextControl"),
    ]
    assert snap.window_title == "Test Window"


def test_depth_limit_respected() -> None:
    node = FakeControl(Name="Too deep")
    for _ in range(MAX_TREE_DEPTH + 2):
        node = FakeControl(Name="", ControlTypeName="PaneControl", children=[node])
    snap = reader_for(window(node, FakeControl(Name="Shallow"))).capture()
    assert [e.name for e in snap.elements] == ["Shallow"]


def test_page_text_truncated() -> None:
    texts = [FakeControl(Name="word " * 100, ControlTypeName="TextControl") for _ in range(20)]
    snap = reader_for(window(*texts)).capture()
    assert 0 < len(snap.page_text) <= MAX_PAGE_TEXT_CHARS


def test_capture_never_raises() -> None:
    def boom() -> Any:
        raise RuntimeError("COM died")

    snap = ScreenReader(root_provider=boom).capture()
    assert snap.elements == [] and snap.window_title == ""


def test_ignored_hwnds() -> None:
    reader = ScreenReader(ignore_hwnds={111})
    reader.add_ignored_hwnd(222)
    assert reader._is_inzwi_window(111) and reader._is_inzwi_window(222)


# --------------------------------------------------------------------------- Safety Lock
def test_safety_lock_blocks_unconfirmed_high_risk_plan() -> None:
    btn = FakeControl(Name="Next")
    ex, _, hl = executor_for(window(btn))
    result = ex.execute(make_plan(risk=RiskLevel.HIGH))
    assert result.blocked_by_safety_lock and not result.executed
    assert "Confirm" in result.message
    assert btn.clicks == 0 and hl.rects == []
    assert ex.pending is not None


def test_keyword_gate_blocks_even_when_llm_says_low() -> None:
    btn = FakeControl(Name="Submit application")
    ex, _, _ = executor_for(window(btn))
    result = ex.execute(make_plan(risk=RiskLevel.LOW))
    assert result.blocked_by_safety_lock
    assert btn.clicks == 0


@pytest.mark.parametrize("name", ["Delete account", "Pay now", "Send", "Remove item", "Log out? logout"])
def test_is_high_risk_keywords(name: str) -> None:
    ex = Executor(ScreenReader(root_provider=lambda: None), highlight_ms=0, highlighter=FakeHighlighter())
    el = UIElement(id="0", name=name, control_type="ButtonControl", rect=(0, 0, 1, 1))
    assert ex.is_high_risk(make_plan(), el)


def test_confirm_executes_pending_then_clears() -> None:
    btn = FakeControl(Name="Delete")
    ex, _, hl = executor_for(window(btn))
    ex.execute(make_plan(risk=RiskLevel.HIGH))
    result = ex.confirm_pending()
    assert result.executed and btn.clicks == 1
    assert hl.rects == [(10, 10, 110, 40)]
    assert ex.pending is None
    assert not ex.confirm_pending().executed  # nothing left


def test_cancel_drops_pending_without_acting() -> None:
    btn = FakeControl(Name="Pay")
    ex, _, _ = executor_for(window(btn))
    ex.execute(make_plan())
    ex.cancel_pending()
    assert ex.pending is None and btn.clicks == 0


# --------------------------------------------------------------------------- execution
def test_low_risk_click_highlights_and_clicks() -> None:
    btn = FakeControl(Name="Apply")
    ex, _, hl = executor_for(window(btn))
    result = ex.execute(make_plan())
    assert result.executed and not result.blocked_by_safety_lock
    assert btn.clicks == 1 and hl.rects == [(10, 10, 110, 40)]


def test_type_into_edit() -> None:
    box = FakeControl(Name="Search", ControlTypeName="EditControl")
    ex, _, _ = executor_for(window(box))
    assert ex.execute(make_plan("type", text="bursaries 2026")).executed
    assert box.typed == ["bursaries 2026"]


def test_never_types_into_a_password_field_even_after_confirm() -> None:
    """Enforced in the executor, not only by the prompt: the agent path must not fill secrets."""
    pw = FakeControl(Name="Password", ControlTypeName="EditControl", IsPassword=True)
    ex, _, hl = executor_for(window(pw))
    result = ex.execute(make_plan("type", text="hunter2"))
    assert not result.executed and "password" in result.message.lower()
    assert pw.typed == [] and hl.rects == []
    held = make_plan("type", text="hunter2", risk=RiskLevel.HIGH)
    assert ex.execute(held).blocked_by_safety_lock
    assert not ex.confirm_pending().executed and pw.typed == []


def test_unknown_element_id_is_not_executed() -> None:
    ex, _, _ = executor_for(window(FakeControl(Name="Apply")))
    result = ex.execute(make_plan(element_id="42"))
    assert not result.executed and not result.blocked_by_safety_lock


@pytest.mark.parametrize("action,expected", [("scroll_down", "down5"), ("scroll", "down5"), ("scroll_up", "up5")])
def test_scroll_uses_window_when_no_element(action: str, expected: str) -> None:
    root = window(FakeControl(Name="Apply"))
    ex, _, _ = executor_for(root)
    assert ex.execute(make_plan(action, element_id=None)).executed
    assert root.wheel == [expected]


@pytest.mark.parametrize("action", ["summarize", "speak_only", "read_only"])
def test_read_only_actions_touch_nothing(action: str) -> None:
    btn = FakeControl(Name="Apply")
    ex, _, hl = executor_for(window(btn))
    assert ex.execute(make_plan(action, element_id=None)).executed
    assert btn.clicks == 0 and hl.rects == []


def test_open_app_allowlist_only() -> None:
    launched: list[str] = []
    ex, _, _ = executor_for(window(), app_launcher=launched.append)
    assert ex.execute(make_plan("open_app", element_id=None, text="Notepad")).executed
    assert not ex.execute(make_plan("open_app", element_id=None, text="cmd /c del *")).executed
    assert launched == ["notepad.exe"]


def test_unknown_action_rejected() -> None:
    ex, _, _ = executor_for(window(FakeControl(Name="Apply")))
    assert not ex.execute(make_plan("format_disk")).executed


def test_failing_control_never_raises() -> None:
    class Broken(FakeControl):
        def Click(self, **_kw: Any) -> None:
            raise RuntimeError("element went stale")

        def GetInvokePattern(self) -> Any:
            raise RuntimeError("no invoke")

    ex, _, _ = executor_for(window(Broken(Name="Apply")))
    result = ex.execute(make_plan())
    assert not result.executed and "couldn't click apply" in result.message.lower()


class _Pattern:
    def __init__(self, log: list, name: str) -> None:
        self.log, self.name = log, name

    def Invoke(self) -> None:  # noqa: N802 (UIA API)
        self.log.append(self.name)


def test_covered_target_is_invoked_not_clicked_through_the_window_on_top() -> None:
    """Inzwi's panel over a dialog button: a mouse click would land on the panel and say "done"."""
    from src.actions.executor import _click

    calls: list = []

    class Btn:
        def Click(self, **_kw: Any) -> None:  # noqa: N802
            calls.append("mouse")

        def GetInvokePattern(self) -> Any:  # noqa: N802
            return _Pattern(calls, "invoke")

    _click(Btn(), covered=lambda _c: True)
    assert calls == ["invoke"]
    _click(Btn(), covered=lambda _c: False)
    assert calls == ["invoke", "mouse"]


def test_covered_target_without_patterns_fails_honestly() -> None:
    from src.actions.executor import _click

    class Plain:
        def Click(self, **_kw: Any) -> None:  # noqa: N802
            raise AssertionError("must not click through the covering window")

    with pytest.raises(RuntimeError, match="covering"):
        _click(Plain(), covered=lambda _c: True)


# --------------------------------------------------------------------------- web documents
def test_web_document_content_first_deep_and_unnamed_buttons_dropped() -> None:
    deep = FakeControl(Name="Deep result link", ControlTypeName="HyperlinkControl")
    node = deep
    for _ in range(MAX_TREE_DEPTH + 5):  # deeper than the window limit, fine inside a document
        node = FakeControl(Name="", ControlTypeName="GroupControl", children=[node])
    doc = FakeControl(Name="Page", ControlTypeName="DocumentControl", children=[
        FakeControl(Name="Search", ControlTypeName="ComboBoxControl"),
        FakeControl(Name="Weather 27°C", ControlTypeName="TextControl"),
        node,
    ])
    root = window(FakeControl(Name="Back"), FakeControl(Name=""), FakeControl(Name="", ControlTypeName="EditControl"),
                  FakeControl(Name="", ControlTypeName="PaneControl", children=[doc]))
    snap = reader_for(root).capture()
    names = [e.name for e in snap.elements]
    assert names[:2] == ["Search", "Deep result link"]  # page content before browser chrome
    assert "Back" in names and names.count("") == 1  # unnamed button dropped, unnamed edit kept
    assert snap.page_text.startswith("Search\nWeather 27°C")


def test_empty_web_document_is_re_read_until_it_loads() -> None:
    doc = FakeControl(Name="", ControlTypeName="DocumentControl", children=[])
    root = window(FakeControl(Name="Back"), doc)
    reader = reader_for(root)
    sleeps: list[float] = []

    def fake_sleep(s: float) -> None:
        sleeps.append(s)
        if len(sleeps) == 2:  # page finishes loading during the 2nd wait
            doc.children = [FakeControl(Name="Google Search")]

    reader._sleep = fake_sleep
    snap = reader.capture()
    assert len(sleeps) == 2 and [e.name for e in snap.elements][0] == "Google Search"


def test_gmail_style_rows_collected() -> None:
    rows = [FakeControl(Name=f"unread, Sender {i}, Subject {i}", ControlTypeName="DataItemControl") for i in range(3)]
    reader = reader_for(window(FakeControl(Name="", ControlTypeName="DocumentControl", children=rows)))
    snap = reader.capture()
    assert reader.last_rows == [f"unread, Sender {i}, Subject {i}" for i in range(3)]
    assert "unread, Sender 0" in snap.page_text


def test_page_text_drops_consecutive_duplicate_labels() -> None:
    doc = FakeControl(Name="", ControlTypeName="DocumentControl", children=[
        FakeControl(Name="Skip to main content", ControlTypeName="HyperlinkControl"),
        FakeControl(Name="Skip to main content", ControlTypeName="TextControl"),
        FakeControl(Name="21°C", ControlTypeName="TextControl"),
    ])
    snap = reader_for(window(doc)).capture()
    assert snap.page_text == "Skip to main content\n21°C"


def test_open_dialog_comes_first_even_past_the_element_cap() -> None:
    rows = [FakeControl(Name=f"Inbox row {i}", ControlTypeName="HyperlinkControl") for i in range(80)]
    dialog = FakeControl(Name="New Message", ControlTypeName="GroupControl", children=[
        FakeControl(Name="To recipients", ControlTypeName="ComboBoxControl"),
        FakeControl(Name="Subject", ControlTypeName="EditControl"),
        FakeControl(Name="Message Body", ControlTypeName="EditControl"),
        FakeControl(Name="Send ‪(Ctrl-Enter)‬"),
    ])
    dialog.AriaRole = "dialog"  # type: ignore[attr-defined]
    filler = "x" * 40
    texts = [FakeControl(Name=f"{filler} {i}", ControlTypeName="TextControl") for i in range(100)]
    doc = FakeControl(Name="Gmail", ControlTypeName="DocumentControl", children=rows + texts + [dialog])
    snap = reader_for(window(FakeControl(Name="Back"), doc)).capture()
    names = [e.name for e in snap.elements]
    assert names[:4] == ["To recipients", "Subject", "Message Body", "Send (Ctrl-Enter)"]  # bidi marks gone
    assert len(snap.elements) == MAX_ELEMENTS
    assert snap.page_text.startswith("[Open dialog]\nNew Message\nTo recipients") or \
        snap.page_text.startswith("[Open dialog]\nTo recipients")


def test_dialog_detected_by_is_dialog_flag_too() -> None:
    menu = FakeControl(Name="", ControlTypeName="PaneControl", children=[FakeControl(Name="Delete forever",
                                                                                     ControlTypeName="MenuItemControl")])
    menu.IsDialog = True  # type: ignore[attr-defined]
    snap = reader_for(window(*[FakeControl(Name=f"b{i}") for i in range(60)], menu)).capture()
    assert snap.elements[0].name == "Delete forever"


@pytest.mark.skipif(sys.platform != "win32", reason="real UI Automation")
def test_real_cached_read_of_the_taskbar_matches_live_controls() -> None:
    import ctypes

    auto = pytest.importorskip("uiautomation")
    from src.screen import screen_reader as sr

    hwnd = ctypes.windll.user32.FindWindowW("Shell_TrayWnd", None)
    if not hwnd:
        pytest.skip("no taskbar")
    with auto.UIAutomationInitializerInThread(debug=False):
        root = auto.ControlFromHandle(hwnd)
        tree = sr._cached_tree(root)
        assert tree is not None and tree.ControlTypeName and tree.GetChildren()
        child = tree.GetChildren()[0]
        live = child.control()  # the executor's handle on the same element
        assert live is not None and _clean_name(live.Name) == _clean_name(child.Name)
        assert ScreenReader(root_provider=lambda: root).capture().window_title


def _clean_name(name: str) -> str:
    from src.screen.screen_reader import _clean

    return _clean(name)[:120]
