"""Device-control tools for the online agent, grouped by channel (see ``control.channels``).

    schemas, mcp_names = control_tools(hub)   # MCP tools first, then tree, keyboard, apps, vision
    data = plan_data(name, args, mcp_names)   # one ACT tool call -> the JSON-mode plan dict, or None
    text = run_info(name, args)               # a read-only control tool (list_windows), run at once

ACT tools become one ``ActionPlan`` that the executor runs, so the Safety Lock still gates them.
The brain adds its own non-control tools (web search, memory, speak, email) next to these.
"""

from __future__ import annotations

import re
from typing import Any

from src.actions.desktop import HOTKEYS
from src.control.channels import ONLINE_ORDER, Channel, priority_rules

MCP_PREFIX = "mcp_"

# --------------------------------------------------------------------------- shared argument schemas
SAY = {"type": "string", "description": "One short sentence Inzwi says aloud while doing this, in the reply language."}
DONE = {"type": "boolean", "description": "true = this action finishes the whole request. false = show me the screen afterwards."}
RISK = {"type": "string", "enum": ["low", "high"],
        "description": "high for anything irreversible, financial or data-sharing (submit, delete, pay, send, "
                       "post, sign out, shutdown). Inzwi then asks the user to confirm first."}
RISK_REASON = {"type": "string", "description": "Why it is high risk (required when risk is high)."}
TASKS = {"type": "array", "description": "Your checklist when the request has 2+ separate parts: every part, in "
         "order, with done=true once it really worked. Omit for single-part requests.",
         "items": {"type": "object", "properties": {"task": {"type": "string"}, "done": {"type": "boolean"}},
                   "required": ["task", "done"]}}
ELEMENT = {"type": "string", "description": "An id from the elements list of the CURRENT screen. Never invent one."}


def fn_schema(name: str, description: str, props: dict, required: tuple[str, ...] = ()) -> dict:
    """One OpenAI-style function tool."""
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": props, "required": list(required)}}}


def act_schema(name: str, description: str, props: dict, required: tuple[str, ...] = ()) -> dict:
    """A device action: always carries say / done / risk (and the checklist)."""
    return fn_schema(name, description, {**props, "say": SAY, "done": DONE, "risk": RISK, "risk_reason": RISK_REASON,
                                         "tasks": TASKS}, required + ("say", "done", "risk"))


# --------------------------------------------------------------------------- tools per channel
TREE_TOOLS: list[dict] = [
    act_schema("click", "Click an element on the current screen.", {"element_id": ELEMENT}, ("element_id",)),
    act_schema("type_text", "Type text into an element (a search box, a form field).",
               {"element_id": ELEMENT, "text": {"type": "string"},
                "press_enter": {"type": "boolean", "description": "Press Enter after typing (submits a search box)."}},
               ("element_id", "text")),
    act_schema("scroll", "Scroll the window (or one element).",
               {"direction": {"type": "string", "enum": ["down", "up"]}, "element_id": ELEMENT}, ("direction",)),
]
KEYBOARD_TOOLS: list[dict] = [
    act_schema("hotkey", "A keyboard shortcut in the current window. Use it when there is no element for the job "
                         "(copy, paste, undo, save, new tab, close tab, back, forward, refresh, zoom...).",
               {"name": {"type": "string", "enum": sorted(HOTKEYS)}}, ("name",)),
    act_schema("press_key", "Press one key: enter, tab, escape, pagedown, pageup, down, up, left, right, home, end, f5.",
               {"key": {"type": "string"}, "element_id": ELEMENT}, ("key",)),
]
APP_TOOLS: list[dict] = [
    act_schema("open_app", "Launch or focus an installed app: chrome, edge, notepad, calculator, word, excel, "
                           "explorer, settings.", {"name": {"type": "string"}}, ("name",)),
    act_schema("switch_window", "Bring an open window to the front, by part of its title or the app name "
                                "(call list_windows first if unsure).",
               {"title": {"type": "string"}}, ("title",)),
    act_schema("open_url", "Open a web address in Google Chrome (launched or focused automatically).",
               {"url": {"type": "string"}}, ("url",)),
]
VISION_TOOLS: list[dict] = [
    act_schema("wait", "Let a page finish loading, then look at the screen again.", {}),
    act_schema("look", "Take a screenshot and get it described, when the elements and page_text cannot answer.", {}),
]
INFO_TOOLS: list[dict] = [
    fn_schema("list_windows", "The titles of the windows open right now. Read-only, instant.", {}),
]
CHANNEL_TOOLS: dict[Channel, list[dict]] = {
    Channel.TREE: TREE_TOOLS, Channel.KEYBOARD: KEYBOARD_TOOLS, Channel.APPS: APP_TOOLS + INFO_TOOLS,
    Channel.VISION: VISION_TOOLS,
}
INFO_NAMES = frozenset(t["function"]["name"] for t in INFO_TOOLS)
PRIORITY_RULES = priority_rules(ONLINE_ORDER)


# --------------------------------------------------------------------------- MCP servers (channel 1)
def mcp_fn_name(full_name: str) -> str:
    return (MCP_PREFIX + re.sub(r"[^A-Za-z0-9_-]", "_", full_name))[:64]


def mcp_tools(hub: Any | None) -> tuple[list[dict], dict[str, Any]]:
    """MCP tools as native function tools. Returns (schemas, function name -> McpTool)."""
    if hub is None:
        return [], {}
    schemas, names = [], {}
    for tool in getattr(hub, "tools", {}).values():
        fn = mcp_fn_name(tool.full_name)
        schema = tool.schema if isinstance(tool.schema, dict) and tool.schema.get("type") == "object" else \
            {"type": "object", "properties": {}}
        desc = " ".join((tool.description or "").split())[:300]
        if not tool.read_only:
            desc = "[changes something: Inzwi asks the user to confirm] " + desc
            props = dict(schema.get("properties") or {})
            props.setdefault("say", {**SAY, "description": "What this will do, in plain spoken words "
                                     "(e.g. 'This will save hello in a new file on your Desktop.')."})
            schema = {**schema, "properties": props}
        schemas.append({"type": "function", "function": {"name": fn, "description": desc, "parameters": schema}})
        names[fn] = tool
    return schemas, names


def control_tools(hub: Any | None, order: tuple[Channel, ...] = ONLINE_ORDER) -> tuple[list[dict], dict[str, Any]]:
    """Every control tool, best channel first. Returns (schemas, MCP function name -> McpTool)."""
    mcp_schemas, mcp_names = mcp_tools(hub)
    schemas: list[dict] = []
    for channel in order:
        schemas += mcp_schemas if channel is Channel.MCP else CHANNEL_TOOLS.get(channel, [])
    return schemas, mcp_names


# --------------------------------------------------------------------------- tool call -> plan
def plan_data(name: str, a: dict, mcp_names: dict[str, Any]) -> dict | None:
    """Map one control ACT call onto the JSON-mode plan dict (validated later like any plan). None = not control."""
    base = {"reply": a.get("say") or a.get("reply") or "", "risk": a.get("risk") or "low",
            "risk_reason": a.get("risk_reason"), "done": a.get("done", True), "element_id": a.get("element_id"),
            "tasks": a.get("tasks")}
    if name == "click":
        return {**base, "action": "click"}
    if name == "type_text":
        return {**base, "action": "type", "text_to_type": a.get("text"), "press_enter": a.get("press_enter", False)}
    if name == "press_key":
        return {**base, "action": "press_key", "text_to_type": a.get("key")}
    if name == "hotkey":
        return {**base, "action": "hotkey", "text_to_type": a.get("name"), "element_id": None}
    if name == "scroll":
        return {**base, "action": "scroll_up" if a.get("direction") == "up" else "scroll_down"}
    if name == "open_url":
        return {**base, "action": "open_url", "text_to_type": a.get("url"), "element_id": None}
    if name == "open_app":
        return {**base, "action": "open_app", "text_to_type": a.get("name"), "element_id": None}
    if name == "switch_window":
        return {**base, "action": "switch_window", "text_to_type": a.get("title"), "element_id": None}
    if name in ("wait", "look"):
        return {**base, "action": name, "element_id": None, "done": False}
    if name in mcp_names:
        tool = mcp_names[name]
        args = {k: v for k, v in a.items() if k not in ("say", "done", "risk", "risk_reason", "tasks")}
        if not base["reply"]:
            from src.actions.mcp_hub import describe_call

            base["reply"] = ("Let me check." if tool.read_only
                             else f"This will {describe_call(tool.full_name, args)}.")
        return {**base, "action": "mcp_call", "element_id": None, "done": False,
                "risk": "low" if tool.read_only else "high",
                "risk_reason": None if tool.read_only else f"The tool {tool.full_name} changes something.",
                "tool": {"name": tool.full_name, "args": args}}
    return None


def run_info(name: str, a: dict, ignore: Any = None) -> str:
    """Run a read-only control tool now (no agent step). ``ignore(hwnd)`` skips Inzwi's own windows."""
    if name == "list_windows":
        from src.control.offline.windows import window_titles

        titles = window_titles(ignore)
        return "Open windows: " + "; ".join(titles[:15]) if titles else "No windows are open."
    return f"FAILED: unknown control tool {name}"
