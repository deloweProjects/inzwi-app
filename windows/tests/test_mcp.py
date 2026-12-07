"""MCP integration: hub <-> real stdio server, brain parsing, Safety Lock and the agent loop."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

from src.brain.online.agent_loop import AgentLoop
from src.brain.online.client import CaimexClient
from src.core.contracts import ActionPlan, LanguageMode, ModelTier, RiskLevel, ScreenSnapshot
from src.actions.executor import Executor
from src.actions.mcp_hub import McpHub, ServerConfig, load_config
from src.core import prompts

FAKE = str(Path(__file__).parent / "fixtures" / "fake_mcp_server.py")


@pytest.fixture(scope="module")
def hub():
    h = McpHub([ServerConfig(name="notes", command=sys.executable, args=[FAKE])]).start()
    deadline = time.time() + 30
    while time.time() < deadline and len(h.tools) < 2 and not h.errors:
        time.sleep(0.1)
    yield h
    h.stop()


def test_hub_lists_and_calls_tools(hub):
    assert set(hub.tools) == {"notes__read_note", "notes__delete_note"}, hub.errors
    assert hub.is_read_only("notes__read_note") and not hub.is_read_only("notes__delete_note")
    assert "notes__delete_note(name: string) [needs confirm]" in hub.catalog()
    ok, text = hub.call("notes__read_note", {"name": "stats"})
    assert ok and "exam on Friday" in text
    assert hub.call("notes__nope", {}) == (False, "there is no tool called 'notes__nope'")


class _Reader:
    last_hwnd = None

    def capture(self):
        return ScreenSnapshot(window_title="Desktop", page_text="x" * 200)

    def get_element(self, _id):
        return None

    def get_control(self, _id):
        return None


def _plan(action, tool=None, reply="", done=True):
    return ActionPlan(action=action, element_id=None, text_input=None, reply=reply, new_language=None,
                      risk=RiskLevel.LOW, model_tier=ModelTier.FAST, reason="", done=done, tool=tool)


def test_write_tool_is_held_by_safety_lock(hub):
    ex = Executor(_Reader(), highlight_ms=0, desktop=object(), mcp=hub)
    res = ex.execute(_plan("mcp_call", {"name": "notes__delete_note", "args": {"name": "a"}}, done=False))
    assert res.blocked_by_safety_lock and not res.executed
    assert ex.confirm_pending().message == "deleted a"


def test_agent_feeds_tool_result_back_to_brain(hub):
    seen = []

    class Brain:
        def plan(self, goal, snap, lang, history=None, **_):
            seen.append(list(history or []))
            if not history:
                return _plan("mcp_call", {"name": "notes__read_note", "args": {"name": "stats"}}, done=False)
            return _plan("speak_only", reply="Your stats exam is on Friday at 9.")

    ex = Executor(_Reader(), highlight_ms=0, desktop=object(), mcp=hub)
    out = AgentLoop(Brain(), _Reader(), ex, sleep=lambda s: None).run("when is my exam", LanguageMode.EN)
    assert out.reply == "Your stats exam is on Friday at 9."
    assert "RESULT: Note stats: exam on Friday at 9." in seen[1][0]


def test_brain_parses_mcp_call_and_prompt_lists_tools():
    brain = CaimexClient(api_key="", openai_client=None)
    raw = json.dumps({"action": "mcp_call", "tool": {"name": "web__fetch", "args": {"url": "https://x.ac.zw"}},
                      "done": True, "risk": "low", "reply": "Let me check."})
    plan = brain._parse_strict(raw, ModelTier.FAST, ScreenSnapshot(window_title=""))
    assert plan.action == "mcp_call" and plan.tool == {"name": "web__fetch", "args": {"url": "https://x.ac.zw"}}
    assert plan.done is False
    bad = brain._parse_strict(json.dumps({"action": "mcp_call", "tool": {}}), ModelTier.FAST,
                              ScreenSnapshot(window_title=""))
    assert bad.action == "speak_only"
    assert "mcp_call" not in prompts.build_system_prompt(LanguageMode.EN).split("Allowed actions:")[1][:300]
    assert "- web__fetch(url: string)" in prompts.build_system_prompt(
        LanguageMode.EN, tools_catalog="- web__fetch(url: string): fetch a page")


def test_shipped_config_loads(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    names = {s.name for s in load_config(Path(__file__).parent.parent / "mcp_servers.json")}
    assert {"files", "web", "time"} <= names and "browser" not in names


def test_describe_call_is_speakable():
    from src.actions.mcp_hub import describe_call

    assert describe_call("files__write_file", {"path": r"C:\Users\x\Desktop\a.txt"}) == "write file a.txt"
    assert describe_call("files__move_file", {"source": "C:/a/n.txt", "destination": "D:/b/o.txt"}) == \
        "move file n.txt to o.txt"


def test_write_tool_lock_message_and_default_reply(hub):
    from src.brain.online.tool_agent import to_plan_data
    from src.control.online.tools import mcp_tools

    schemas, names = mcp_tools(hub)
    write = next(s for s in schemas if s["function"]["name"] == "mcp_notes__delete_note")
    assert "say" in write["function"]["parameters"]["properties"]
    data = to_plan_data("mcp_notes__delete_note", {"name": "old.txt"}, names)
    assert data["reply"] == "This will delete note old.txt." and data["risk"] == "high"
    ex = Executor(_Reader(), highlight_ms=0, desktop=object(), mcp=hub)
    msg = ex.execute(_plan("mcp_call", {"name": "notes__delete_note", "args": {"name": "old.txt"}})).message
    assert msg.startswith("Safety Lock: this will delete note old.txt.")
