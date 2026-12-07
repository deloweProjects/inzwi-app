"""Validation of action arguments (URLs, key names) before anything touches the computer.

Used by the executor (last line of defence) and by the brain's plan parser."""

from __future__ import annotations

import re
from urllib.parse import urlparse

KEYS = {
    "enter", "return", "tab", "escape", "esc", "backspace", "delete", "space", "up", "down",
    "left", "right", "pageup", "pagedown", "home", "end", "f5",
}


def normalize_url(raw: str | None) -> str | None:
    """'google.com' -> 'https://google.com'. Only http(s) URLs without spaces are accepted."""
    url = (raw or "").strip().strip('"\'')
    if not url or any(c.isspace() for c in url) or len(url) > 2000:
        return None
    if "://" not in url:
        url = "https://" + url
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or "." not in (parsed.hostname or ""):
        return None
    return url


def normalize_key(raw: str | None) -> str | None:
    key = re.sub(r"[\s_-]+", "", (raw or "").strip().lower().strip("{}"))
    key = {"return": "enter", "esc": "escape", "pgdn": "pagedown", "pgup": "pageup"}.get(key, key)
    return key if key in KEYS else None


def normalize_hotkey(raw: str | None) -> str | None:
    """'New tab' -> 'new_tab'. Only names in ``desktop.HOTKEYS`` are accepted."""
    from src.actions.desktop import HOTKEYS

    name = re.sub(r"[\s-]+", "_", (raw or "").strip().lower())
    name = {"go_back": "back", "go_forward": "forward", "reload": "refresh", "select_everything": "select_all"}.get(name, name)
    return name if name in HOTKEYS else None
