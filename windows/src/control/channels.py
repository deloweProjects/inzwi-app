"""The control channels, in the order Inzwi prefers them.

A channel is one way of controlling the device. The agent (online) and the offline commands try
the best channel that can do the job, and fall back to the next one:

* MCP:       a tool server built for the job (files, web pages, time...). Exact, no screen needed.
* TREE:      the Windows accessibility tree (UI Automation): click / type into a named element.
* KEYBOARD:  keys and named shortcuts (copy, new tab, go back...). Works when the tree is poor.
* APPS:      launch or focus apps, switch windows, open web addresses.
* SYSTEM:    volume, battery, Wi-Fi, folders and files (offline helpers).
* VISION:    a screenshot described by a vision model: last resort, slow and online only.
"""

from __future__ import annotations

from enum import Enum


class Channel(str, Enum):
    MCP = "mcp"
    TREE = "tree"
    KEYBOARD = "keyboard"
    APPS = "apps"
    SYSTEM = "system"
    VISION = "vision"


ONLINE_ORDER: tuple[Channel, ...] = (Channel.MCP, Channel.TREE, Channel.KEYBOARD, Channel.APPS, Channel.VISION)
OFFLINE_ORDER: tuple[Channel, ...] = (Channel.TREE, Channel.KEYBOARD, Channel.APPS, Channel.SYSTEM)

_RULE = {
    Channel.MCP: "an mcp_ tool, when one does the job (files, web pages, time): it is exact and needs no screen",
    Channel.TREE: "the screen elements: click / type_text with an element id from the CURRENT screen",
    Channel.KEYBOARD: "the keyboard: hotkey (copy, paste, new_tab, back, ...) or press_key",
    Channel.APPS: "apps and windows: open_app, switch_window, open_url",
    Channel.VISION: "look (a screenshot), only when the elements and page_text cannot answer",
}


def priority_rules(order: tuple[Channel, ...] = ONLINE_ORDER) -> str:
    """The order of preference as one prompt paragraph for the agent."""
    steps = [f"{i}) {_RULE[c]}" for i, c in enumerate((c for c in order if c in _RULE), 1)]
    return ("HOW TO CONTROL THE COMPUTER: use the first of these that can do the job, and fall back to the next "
            "when it can't: " + "; ".join(steps) + ".")
