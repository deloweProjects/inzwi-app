"""Windows offline: what's open, closing a window, finding one by title."""

from __future__ import annotations

import ctypes
import os
from typing import Callable

from src.actions import desktop as dk

SKIP_TITLES = ("Program Manager", "Inzwi", "Windows Input Experience", "Settings", "")


def close_window(hwnd: int) -> None:
    """Ask a window to close (the app asks to save unsaved work itself)."""
    if os.name == "nt":
        ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE


def open_windows(ignore: Callable[[int], bool] | None = None) -> list[tuple[int, str]]:
    """(hwnd, title) of the visible top-level windows, one per title. ``ignore(hwnd)`` skips some."""
    seen: set[str] = set()
    out: list[tuple[int, str]] = []
    for hwnd in dk.top_level_windows():
        if ignore is not None and ignore(hwnd):
            continue
        title = dk.window_title(hwnd)
        if title and title not in SKIP_TITLES and title not in seen:
            seen.add(title)
            out.append((hwnd, title))
    return out


def window_titles(ignore: Callable[[int], bool] | None = None) -> list[str]:
    return [t for _h, t in open_windows(ignore)]
