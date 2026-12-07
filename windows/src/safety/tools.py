"""Tools: does an MCP tool only read (runs at once) or change something (Safety Lock)?"""

from __future__ import annotations

import re

READ_PREFIXES = ("read", "list", "get", "search", "find", "fetch", "open_nodes", "directory_tree",
                 "convert_time", "describe", "query", "lookup", "browser_snapshot")
WRITE_WORDS = re.compile(r"(write|edit|create|delete|remove|move|rename|send|post|submit|pay|"
                         r"update|insert|drop|kill|exec|run|click|type|install)", re.I)


def tool_is_read_only(name: str, configured_read_only: list[str] | tuple[str, ...] = (),
                      read_only_hint: bool | None = None, destructive_hint: bool | None = None) -> bool:
    """Configured read-only list first, then the server's own hints, then the name.

    Unknown means "changes something": it is safer to ask once too often."""
    if name in configured_read_only:
        return True
    if read_only_hint is True:
        return True
    if destructive_hint is True:
        return False
    return name.lower().startswith(READ_PREFIXES) and not WRITE_WORDS.search(name)
