"""access: the Voice Access + NVDA hybrid (numbers, quick navigation, where am I, shortcuts, watcher)."""

from __future__ import annotations

import pytest

from src.control.offline import access
from src.control.offline.access import AccessContext, AccessSession, ScreenWatcher, describe_window, match, where_am_i
from src.core.contracts import ScreenSnapshot, UIElement
from src.actions.executor import Executor
from tests.test_main import FakeDesktop, FakeReader, NoHighlight


class Desk(FakeDesktop):
    def __init__(self) -> None:
        super().__init__()
        self.hotkeys: list[str] = []
        self.focused: list[object] = []

    def hotkey(self, name: str, hwnd=None) -> bool:
        self.hotkeys.append(name)
        return True

    def focus_control(self, control) -> bool:
        self.focused.append(control)
        return True


class Reader(FakeReader):
    def __init__(self, elements: list[tuple[str, str]], title: str = "Inbox (3) - Gmail - Google Chrome",
                 text: str = "You have 3 unread emails. The newest is from Rudo.") -> None:
        super().__init__([n for n, _ in elements])
        self.elements = [UIElement(str(i), n, t, (0, 0, 10, 10)) for i, (n, t) in enumerate(elements)]
        self.title, self.text = title, text
        self.focus: tuple[str, str] | None = ("Search mail", "EditControl")

    def capture(self) -> ScreenSnapshot:
        self.captures += 1
        return ScreenSnapshot(self.title, list(self.elements), self.text)

    def focused_element(self):
        return self.focus


ELEMENTS = [("Compose", "ButtonControl"), ("Inbox", "HyperlinkControl"), ("Sent", "HyperlinkControl"),
            ("Search mail", "EditControl"), ("Delete", "ButtonControl"), ("Archive", "ButtonControl")]


def ctx(elements=ELEMENTS, **kw):
    reader, desk = Reader(elements, **kw), Desk()
    ex = Executor(reader, highlight_ms=0, highlighter=NoHighlight(), desktop=desk, sleep=lambda s: None)
    return AccessContext(reader, ex, desk), reader, desk


def say(text: str, c: AccessContext, s: AccessSession) -> access.AccessResult:
    cmd = match(text, s.numbers_showing)
    assert cmd is not None, text
    return access.run(cmd, c, s)


# --------------------------------------------------------------------------- grammar
@pytest.mark.parametrize("text,kind", [
    ("show numbers", "show_numbers"), ("what can I click", "show_numbers"), ("more numbers", "more_numbers"),
    ("hide numbers", "hide_numbers"), ("click 4", "pick"), ("choose number seven", "pick"), ("number 2", "pick"),
    ("click it", "activate"), ("next link", "nav"), ("previous button", "nav"), ("go to the next text field", "nav"),
    ("first checkbox", "nav"), ("where am I", "where"), ("what can I do here", "where"),
    ("copy that", "shortcut"), ("please go back", "shortcut"), ("new tab", "shortcut"), ("undo", "shortcut"),
])
def test_grammar(text: str, kind: str) -> None:
    cmd = match(text)
    assert cmd is not None and cmd.kind == kind


def test_bare_number_only_while_numbers_are_showing() -> None:
    assert match("4") is None
    assert match("4", numbers_showing=True).args == {"n": 4}


@pytest.mark.parametrize("text", ["open chrome", "what is the weather", "write a heading for my essay", "send it"])
def test_not_access_commands(text: str) -> None:
    assert match(text) is None


# --------------------------------------------------------------------------- Voice Access: numbers
def test_show_numbers_then_click_by_number() -> None:
    c, reader, _ = ctx()
    s = AccessSession()
    r = say("show numbers", c, s)
    assert r.reply.startswith("There are 6 things you can click. 1, Compose button. 2, Inbox link.")
    assert "Say a number to click it." in r.reply
    r = say("2", c, s)  # bare number, like Voice Access
    assert reader.controls["1"].clicks == 1 and r.reply == "Done, I clicked Inbox. What next?"
    assert not s.numbers_showing  # the screen changed: old numbers are gone


def test_numbers_are_read_in_pages() -> None:
    many = [(f"Item {i}", "ButtonControl") for i in range(12)]
    c, *_ = ctx(many)
    s = AccessSession()
    first = say("show numbers", c, s).reply
    assert "8, Item 7 button" in first and "9," not in first and "more numbers" in first
    assert say("more numbers", c, s).reply.startswith("9, Item 8 button")


def test_risky_numbered_click_goes_to_the_safety_lock() -> None:
    c, reader, _ = ctx()
    s = AccessSession()
    say("show numbers", c, s)
    r = say("click 5", c, s)  # Delete
    assert r.pending is not None and reader.controls["4"].clicks == 0


def test_out_of_range_number() -> None:
    c, *_ = ctx()
    s = AccessSession()
    say("show numbers", c, s)
    assert say("click 40", c, s).reply == "There's no number 40. Choose between 1 and 6."


# --------------------------------------------------------------------------- NVDA: navigation, where am I
def test_quick_navigation_moves_focus_and_click_it_activates() -> None:
    c, reader, desk = ctx()
    s = AccessSession()
    assert say("next link", c, s).reply == "Inbox link, 1 of 2. Say 'click it' to open it."
    assert say("next link", c, s).reply.startswith("Sent link, 2 of 2")
    assert say("next link", c, s).reply.startswith("That was the last link. Sent link, 2 of 2")
    assert len(desk.focused) == 2
    say("click it", c, s)
    assert reader.controls["2"].clicks == 1


def test_where_am_i_orients_the_user() -> None:
    c, *_ = ctx()
    reply = say("where am I", c, AccessSession()).reply
    assert reply.startswith("You're in Google Chrome, on Inbox (3) - Gmail. The focus is on the Search mail text field.")
    assert "There are 3 buttons, 2 links, 1 text field, like Compose, Inbox or Sent." in reply
    assert "It says: You have 3 unread emails." in reply and "show numbers" in reply


def test_where_am_i_without_a_window() -> None:
    assert where_am_i(ScreenSnapshot("")).startswith("I can't tell which window you're in")


def test_shortcuts_use_the_keyboard() -> None:
    c, _, desk = ctx()
    assert say("new tab", c, AccessSession()).reply == "I've opened a new tab. What next?"
    assert say("copy that", c, AccessSession()).reply == "Copied."
    assert desk.hotkeys == ["new_tab", "copy"]


# --------------------------------------------------------------------------- watcher
def test_dialog_is_described_with_its_choices() -> None:
    snap = ScreenSnapshot("Notepad", [UIElement("0", "Save", "ButtonControl", (0, 0, 1, 1)),
                                      UIElement("1", "Don't Save", "ButtonControl", (0, 0, 1, 1)),
                                      UIElement("2", "Cancel", "ButtonControl", (0, 0, 1, 1))],
                          "Do you want to save changes to Untitled?")
    assert describe_window(snap, dialog=True) == ("A window opened: Notepad. It says: Do you want to save changes "
                                                  "to Untitled? Your choices are Save, Don't Save or Cancel.")


def _watcher(announced: list, busy=lambda: False, cls="#32770"):
    return ScreenWatcher(lambda h, d: announced.append((h, d)), busy=busy, current=lambda: None,
                         window_class=lambda h: cls, timer=lambda delay, fn: fn())


def test_watcher_announces_new_windows_but_not_the_first_or_busy_ones() -> None:
    announced: list = []
    w = _watcher(announced, cls="Notepad")
    w.on_foreground(1)  # the window in front at start-up
    w.on_foreground(2)
    assert announced == [(2, False)]
    w.mark_activity()  # Inzwi just did something: the window it opened is covered by its reply
    w.on_foreground(3)
    assert announced == [(2, False)]
    busy: list = []
    w2 = _watcher(busy, busy=lambda: True, cls="Notepad")
    w2.on_foreground(1)
    w2.on_foreground(2)
    assert busy == []


def test_a_dialog_is_announced_even_right_after_inzwi_acted_once_it_stops_talking() -> None:
    """Live test: "click Save as text file" opened the Save as dialog and Inzwi said only "Done"."""
    announced: list = []
    talking = {"n": 3}

    def busy() -> bool:
        talking["n"] -= 1
        return talking["n"] >= 0

    w = _watcher(announced, busy=busy)
    w.on_foreground(1)
    w.mark_activity()
    w.on_foreground(2)
    assert announced == [(2, True)]


def test_switching_back_to_a_known_window_is_not_repeated() -> None:
    announced: list = []
    w = _watcher(announced, cls="Chrome_WidgetWin_1")
    for h in (1, 2, 1, 2):
        w.on_foreground(h)
    assert announced == [(2, False), (1, False)]


# --------------------------------------------------------------------------- headings (NVDA H / 1-6)
from src.screen.screen_reader import Heading, heading_level  # noqa: E402


class HeadReader(Reader):
    def __init__(self, heads: list[Heading], text: str) -> None:
        super().__init__(ELEMENTS, title="Exams - Chrome", text=text)
        self.heads = heads

    def headings(self) -> list[Heading]:
        return list(self.heads)

    def heading_control(self, hid: str):
        return f"control:{hid}"


class ShowDesk(Desk):
    def __init__(self) -> None:
        super().__init__()
        self.shown: list[object] = []

    def show_control(self, control) -> bool:
        self.shown.append(control)
        return True


HEADS = [Heading("h0", "Exams", 1), Heading("h1", "Timetable", 2), Heading("h2", "Venues", 2),
         Heading("h3", "Rules", 3)]
PAGE = "Exams Timetable Maths is on Monday at 9. Physics is on Tuesday. Venues Main hall. Rules No phones."


def head_ctx(heads=HEADS, text=PAGE):
    reader, desk = HeadReader(heads, text), ShowDesk()
    ex = Executor(reader, highlight_ms=0, highlighter=NoHighlight(), desktop=desk, sleep=lambda s: None)
    return AccessContext(reader, ex, desk), desk


@pytest.mark.parametrize("text,args", [
    ("next heading", {"dir": "next", "level": None}),
    ("previous heading", {"dir": "previous", "level": None}),
    ("next heading level 2", {"dir": "next", "level": 2}),
    ("heading level two", {"dir": "next", "level": 2}),
    ("level 3 heading", {"dir": "next", "level": 3}),
    ("next h2", {"dir": "next", "level": 2}),
    ("first heading", {"dir": "first", "level": None}),
])
def test_heading_grammar(text, args):
    cmd = match(text)
    assert cmd is not None and cmd.kind == "heading" and cmd.args == args


def test_heading_grammar_lists_and_sections_and_ignores_plain_word():
    assert match("list the headings").kind == "headings"
    assert match("read this section").kind == "section"
    assert match("heading") is None


def test_next_heading_walks_and_scrolls_into_view():
    c, desk = head_ctx()
    s = AccessSession()
    first = say("next heading", c, s).reply
    assert first.startswith("Exams, heading level 1. 1 of 4.") and "read this section" in first
    assert say("next heading", c, s).reply == "Timetable, heading level 2. 2 of 4."
    assert desk.shown == ["control:h0", "control:h1"]
    assert say("previous heading", c, s).reply.startswith("Exams")


def test_heading_by_level_and_edges():
    c, _ = head_ctx()
    s = AccessSession()
    assert say("next heading level 2", c, s).reply == "Timetable, heading level 2. 1 of 2. " \
        "Say 'read this section' to hear what's under it."
    assert say("next h2", c, s).reply.startswith("Venues, heading level 2. 2 of 2")
    assert "last level 2 heading" in say("next h2", c, s).reply
    assert "no level 5" not in say("last heading", c, s).reply
    assert say("next heading", c, s).reply.startswith("That was the last heading")


def test_no_headings_and_missing_level():
    c, _ = head_ctx(heads=[])
    assert "no headings" in say("next heading", c, AccessSession()).reply
    c, _ = head_ctx()
    assert say("heading level 4", c, AccessSession()).reply == "There are no level 4 headings on this page."


def test_list_headings_outline():
    c, _ = head_ctx()
    reply = say("what are the headings", c, AccessSession()).reply
    assert reply.startswith("This page has 4 headings. Level 1, Exams. Level 2, Timetable.")
    assert "next heading" in reply


def test_read_this_section():
    c, _ = head_ctx()
    s = AccessSession()
    assert "next heading" in say("read this section", c, s).reply  # no heading yet
    say("next h2", c, s)
    assert say("read this section", c, s).reply == \
        "Under Timetable: Maths is on Monday at 9. Physics is on Tuesday"


def test_heading_reader_without_support():
    c, _, _ = ctx()
    assert "can't read headings" in say("next heading", c, AccessSession()).reply


class _Node:
    def __init__(self, level=None, role="", ltype=""):
        self.HeadingLevel, self.AriaRole, self.LocalizedControlType = level, role, ltype


@pytest.mark.parametrize("node,want", [
    (_Node(80052), 2), (_Node(80050), None), (_Node(3), 3), (_Node(None, role="heading"), 0),
    (_Node(None, ltype="heading 3"), 3), (_Node(None, ltype="button"), None),
])
def test_heading_level(node, want):
    assert heading_level(node) == want


def test_watcher_never_announces_inzwis_own_windows() -> None:
    # Live 2026-12-06: "Now in Inzwi App Settings" when the C# settings window opened.
    announced: list = []
    w = ScreenWatcher(lambda h, d: announced.append((h, d)), current=lambda: None,
                      window_class=lambda h: "HwndWrapper", is_own=lambda h: h == 7,
                      timer=lambda delay, fn: fn())
    w.on_foreground(1)
    w.on_foreground(7)  # Inzwi.AppUI's App Settings window
    assert announced == []
    w.on_foreground(2)
    assert announced == [(2, False)]


# --------------------------------------------------------------------------- access modes
from src.control.offline.access import (  # noqa: E402
    HYBRID,
    PROFILE,
    QUIET,
    READER,
    SMART,
    VOICE_ACCESS,
    FocusFollower,
    MouseWatcher,
    ProfileState,
    focus_line,
    match_profile,
)


@pytest.mark.parametrize("said,mode", [
    ("let me use the computer", HYBRID), ("Let me try using the computer", HYBRID),
    ("I'll do it myself", HYBRID), ("hybrid mode", HYBRID), ("use both", HYBRID),
    ("voice access and NVDA mode", HYBRID), ("switch to voice access", VOICE_ACCESS),
    ("voice access mode", VOICE_ACCESS), ("screen reader mode", READER), ("switch to NVDA", READER),
    ("go quiet", QUIET), ("quiet mode", QUIET), ("you take over", SMART), ("smart mode", SMART),
    ("back to normal", SMART), ("which mode are you in", "which"),
])
def test_mode_switches_are_recognised(said: str, mode: str) -> None:
    assert match_profile(said) == mode


@pytest.mark.parametrize("said", ["be quiet", "quiet", "smart", "stop", "open chrome", "let caimex choose",
                                  "show numbers", "use my models"])
def test_other_requests_are_not_mode_switches(said: str) -> None:
    assert match_profile(said) is None  # "be quiet" stays the stop command


def test_profile_state_tells_listeners_once() -> None:
    state = ProfileState()
    seen: list = []
    state.listeners.append(lambda old, new: seen.append((old.name, new.name)))
    state.set(HYBRID)
    state.set(HYBRID)
    state.set("nonsense")
    assert seen == [(SMART, HYBRID)] and state.current.hands_on and not state.current.ai_drives


def test_mouse_watcher_asks_once_after_real_movement() -> None:
    clock = {"t": 0.0}
    path = iter([(0, 0)] + [(i * 60, 0) for i in range(1, 30)])
    asked: list[int] = []
    mw = MouseWatcher(lambda: asked.append(1), position=lambda: next(path), clock=lambda: clock["t"])
    for _ in range(12):
        clock["t"] += 0.1
        mw.tick()
    assert asked == [1]  # ~600 px in a second: asked once, then it snoozes
    for _ in range(10):
        clock["t"] += 0.1
        mw.tick()
    assert asked == [1]


def test_mouse_watcher_ignores_inzwis_own_moves_and_busy_time() -> None:
    clock = {"t": 0.0}
    pos = {"x": 0}

    def position() -> tuple[int, int]:
        pos["x"] += 80
        return pos["x"], 0

    asked: list[int] = []
    busy = {"on": True}
    mw = MouseWatcher(lambda: asked.append(1), position=position, busy=lambda: busy["on"], clock=lambda: clock["t"])
    for _ in range(10):
        clock["t"] += 0.1
        mw.tick()
    busy["on"] = False
    mw.mark_activity()  # Inzwi just clicked something
    for _ in range(10):
        clock["t"] += 0.1
        mw.tick()
    assert asked == []


def test_focus_follower_reads_new_focus_but_not_over_a_real_reader() -> None:
    focus = iter([("Inbox", "TreeItemControl"), ("Send", "ButtonControl"), ("Send", "ButtonControl"),
                  ("To", "EditControl")])
    said: list[str] = []
    other = {"nvda": False}
    ff = FocusFollower(said.append, focused=lambda: next(focus), other_reader=lambda: other["nvda"])
    ff.tick()  # where the user already was: nothing said
    ff.tick()
    ff.tick()  # same element: nothing new
    other["nvda"] = True
    ff.tick()
    assert said == ["Send, button"]
    assert focus_line("", "PaneControl") == "" and focus_line("Name", "EditControl") == "Name, edit"


def test_mouse_watcher_ignores_moving_to_inzwis_own_window() -> None:
    """Reaching for Inzwi's panel (to type, or to open it) is talking to Inzwi, not "using the computer"."""
    clock = {"t": 0.0}
    path = iter([(0, 0)] + [(i * 60, 0) for i in range(1, 30)])
    asked: list[int] = []
    mw = MouseWatcher(lambda: asked.append(1), position=lambda: next(path), clock=lambda: clock["t"],
                      on_own_window=lambda p: p[0] >= 300)
    for _ in range(12):
        clock["t"] += 0.1
        mw.tick()
    assert asked == []


def test_where_am_i_leads_with_an_open_dialog_and_cleans_names() -> None:
    """Live test: "where am I" read "*without the internet..." and "[Open dialog]" word for word."""
    from src.control.offline.access.navigator import clean_name, where_am_i
    from src.core.contracts import ScreenSnapshot, UIElement

    els = [UIElement(str(i), n, "ButtonControl", (0, 0, 1, 1), False)
           for i, n in enumerate(("Save as &Markdown file", "Save as text file", "Cancel"))]
    said = where_am_i(ScreenSnapshot("*Today I tested - Notepad", els,
                                     "[Open dialog]\nSave as Markdown to keep formatting\nThis is a text file."))
    assert said.startswith("A dialog is open: Save as Markdown to keep formatting. Your choices are "
                           "Save as Markdown file, Save as text file or Cancel.")
    assert "Today I tested (not saved yet)" in said and "[Open dialog]" not in said and "*" not in said
    assert clean_name("&Help") == "Help" and clean_name("Tom && Jerry") == "Tom & Jerry"


def test_save_as_dialog_names_the_answers_and_the_file_name_box() -> None:
    """Live test: the Save as window was read as "It says: oldd. Your choices are &Help, Tiles, View
    Slider" (a folder name and the toolbar), not Save / Cancel and the file name box."""
    from src.control.offline.access.navigator import describe_window
    from src.core.contracts import ScreenSnapshot, UIElement

    els = [UIElement(str(i), n, t, (0, 0, 1, 1), False) for i, (n, t) in enumerate(
        [("&Help", "ButtonControl"), ("Tiles", "ButtonControl"), ("File name:", "ComboBoxControl"),
         ("Save", "ButtonControl"), ("Cancel", "ButtonControl")])]
    said = describe_window(ScreenSnapshot("Save as", els, "oldd\nFile name:"), dialog=True)
    assert said == ("A window opened: Save as. Your choices are Save or Cancel. The File name box is ready: "
                    "say 'type' and the name, then 'press enter'.")
