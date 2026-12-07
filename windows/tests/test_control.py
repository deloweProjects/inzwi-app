"""control: device-control channels, the online agent's control tools, offline device helpers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from src.actions.executor import Executor
from src.actions.inputs import normalize_hotkey
from src.control.channels import OFFLINE_ORDER, ONLINE_ORDER, Channel, priority_rules
from src.control.offline import files, windows
from src.control.online import tools
from src.core.contracts import ACTIONS, ActionPlan, ModelTier, RiskLevel, ScreenSnapshot


# --------------------------------------------------------------------------- channels
def test_online_prefers_mcp_then_tree_and_vision_last():
    assert ONLINE_ORDER[:2] == (Channel.MCP, Channel.TREE) and ONLINE_ORDER[-1] is Channel.VISION
    assert Channel.MCP not in OFFLINE_ORDER and Channel.VISION not in OFFLINE_ORDER
    assert OFFLINE_ORDER[0] is Channel.TREE


def test_priority_rules_follow_the_order():
    text = priority_rules()
    assert text.index("mcp_") < text.index("element id") < text.index("hotkey") < text.index("open_app") < \
        text.index("look")


# --------------------------------------------------------------------------- online tools
@dataclass
class FakeTool:
    full_name: str
    description: str = "a tool"
    read_only: bool = True
    schema: dict | None = None


class FakeHub:
    tools = {"files__read_text_file": FakeTool("files__read_text_file"),
             "files__write_file": FakeTool("files__write_file", read_only=False)}


def _names(schemas):
    return [s["function"]["name"] for s in schemas]


def test_control_tools_put_mcp_first():
    schemas, mcp_names = tools.control_tools(FakeHub())
    names = _names(schemas)
    assert names[:2] == ["mcp_files__read_text_file", "mcp_files__write_file"]
    assert names.index("click") < names.index("hotkey") < names.index("open_app") < names.index("look")
    assert set(mcp_names) == {"mcp_files__read_text_file", "mcp_files__write_file"}


def test_control_tools_without_mcp_start_with_the_tree():
    schemas, mcp_names = tools.control_tools(None)
    assert _names(schemas)[0] == "click" and mcp_names == {}


def test_every_act_tool_maps_to_a_contract_action():
    schemas, _ = tools.control_tools(None)
    for name in _names(schemas):
        if name in tools.INFO_NAMES:
            continue
        data = tools.plan_data(name, {"say": "ok", "name": "copy", "title": "x", "url": "a.com", "key": "enter",
                                      "direction": "up", "element_id": "1", "text": "hi"}, {})
        assert data is not None and data["action"] in ACTIONS, name


def test_plan_data_new_actions_and_unknown():
    assert tools.plan_data("hotkey", {"name": "new_tab"}, {})["text_to_type"] == "new_tab"
    sw = tools.plan_data("switch_window", {"title": "Word"}, {})
    assert sw["action"] == "switch_window" and sw["text_to_type"] == "Word" and sw["element_id"] is None
    assert tools.plan_data("speak", {"reply": "hi"}, {}) is None


def test_write_mcp_tool_is_high_risk():
    _, names = tools.control_tools(FakeHub())
    data = tools.plan_data("mcp_files__write_file", {"path": "a.txt"}, names)
    assert data["action"] == "mcp_call" and data["risk"] == "high" and data["tool"]["args"] == {"path": "a.txt"}


def test_list_windows_info_tool(monkeypatch):
    monkeypatch.setattr(windows, "open_windows", lambda ignore=None: [(1, "Inbox - Chrome"), (2, "Notes")])
    assert tools.run_info("list_windows", {}) == "Open windows: Inbox - Chrome; Notes"


def test_normalize_hotkey():
    assert normalize_hotkey("New tab") == "new_tab"
    assert normalize_hotkey("go back") == "back"
    assert normalize_hotkey("format c drive") is None


# --------------------------------------------------------------------------- executor runs the new actions
class Reader:
    last_hwnd = 42

    def capture(self):
        return ScreenSnapshot(window_title="x")

    def get_element(self, _id):
        return None

    def get_control(self, _id):
        return None


class Desk:
    def __init__(self):
        self.hotkeys, self.focused = [], []

    def hotkey(self, name, hwnd=None):
        self.hotkeys.append((name, hwnd))
        return True

    def find_window_titled(self, text):
        return 7 if text == "word" else None

    def focus(self, hwnd, timeout=2.0):
        self.focused.append(hwnd)
        return True

    def is_browser(self, hwnd):
        return False


def _plan(action, text):
    return ActionPlan(action=action, element_id=None, text_input=text, reply="", new_language=None,
                      risk=RiskLevel.LOW, model_tier=ModelTier.FAST, reason="", done=True)


def test_executor_hotkey_and_switch_window():
    desk = Desk()
    ex = Executor(Reader(), highlight_ms=0, desktop=desk, sleep=lambda s: None)
    assert ex.execute(_plan("hotkey", "copy")).executed and desk.hotkeys == [("copy", 42)]
    assert ex.execute(_plan("switch_window", "word")).executed and desk.focused == [7]
    res = ex.execute(_plan("switch_window", "nothing"))
    assert not res.executed and "couldn't find" in res.message


# --------------------------------------------------------------------------- offline helpers
def test_find_files_matches_words_across_separators(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(files, "known_folder", lambda n: tmp_path / n)
    (tmp_path / "Documents" / "EEE3112").mkdir(parents=True)
    for f in ("Electronics_Practical_Report.docx", "EEE3112 Electronics Practical - Report.pdf", "Practical timetable.pdf"):
        (tmp_path / "Documents" / "EEE3112" / f).write_text("x")
    names = sorted(p.name for p in files.find_files("electronics practical report"))
    assert names == ["EEE3112 Electronics Practical - Report.pdf", "Electronics_Practical_Report.docx"]


def test_list_folder_folders_first(tmp_path: Path) -> None:
    (tmp_path / "b.txt").write_text("x")
    (tmp_path / "desktop.ini").write_text("x")
    (tmp_path / "Lectures").mkdir()
    assert [p.name for p in files.list_folder(tmp_path)] == ["Lectures", "b.txt"]


def test_window_titles_skip_inzwi_and_duplicates(monkeypatch):
    titles = {1: "Inbox - Chrome", 2: "Inbox - Chrome", 3: "Program Manager", 4: "Inzwi HUD", 5: "Notes"}
    monkeypatch.setattr(windows.dk, "top_level_windows", lambda: list(titles))
    monkeypatch.setattr(windows.dk, "window_title", titles.get)
    assert windows.window_titles(ignore=lambda h: h == 4) == ["Inbox - Chrome", "Notes"]
