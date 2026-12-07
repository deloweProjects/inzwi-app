"""Noticing what the user does with their own hands, so Inzwi can follow along.

``MouseWatcher``: a blind user who starts moving the mouse is probably trying to do something
themselves. When the pointer travels far enough in a short time, while Inzwi is idle and hasn't
just moved it, ``on_user_moves()`` is called once; the app asks "Do you want to use the computer
yourself?". It then waits ``cooldown_s`` before asking again, so it never nags.

``FocusFollower``: the NVDA part of the reader / hybrid modes. As the user presses Tab and the
arrow keys, the focused element changes; ``say(name, role)`` is called for each new one ("Send,
button"). Skipped while Inzwi is speaking, and when a real screen reader is running (it already
reads focus: two voices would talk over each other).

Both poll on a daemon thread (``start()`` / ``stop()``), never raise, and take every Windows call
as an injected function so tests run anywhere.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections import deque
from typing import Callable

log = logging.getLogger("inzwi.access.presence")


def _cursor_pos() -> tuple[int, int] | None:
    try:
        import ctypes
        from ctypes import wintypes

        pt = wintypes.POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            return pt.x, pt.y
    except Exception:
        pass
    return None


class MouseWatcher:
    def __init__(self, on_user_moves: Callable[[], None], *, enabled: Callable[[], bool] = lambda: True,
                 busy: Callable[[], bool] = lambda: False, position: Callable[[], tuple[int, int] | None] = _cursor_pos,
                 distance_px: float = 450.0, window_s: float = 2.0, quiet_s: float = 4.0, cooldown_s: float = 600.0,
                 interval_s: float = 0.2, clock: Callable[[], float] = time.monotonic,
                 on_own_window: Callable[[tuple[int, int]], bool] = lambda _p: False) -> None:
        self.on_user_moves = on_user_moves
        self.on_own_window = on_own_window  # pointer on Inzwi's own panel: the user is talking to Inzwi
        self.enabled = enabled
        self.busy = busy
        self.position = position
        self.distance_px, self.window_s = distance_px, window_s
        self.quiet_s, self.cooldown_s, self.interval_s = quiet_s, cooldown_s, interval_s
        self._clock = clock
        self._trail: deque[tuple[float, float]] = deque()  # (time, step length)
        self._last: tuple[int, int] | None = None
        self._quiet_until = 0.0
        self._next_ask = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def mark_activity(self) -> None:
        """Inzwi itself moved the pointer (a click): ignore movement for a moment."""
        self._quiet_until = self._clock() + self.quiet_s
        self._trail.clear()

    def snooze(self, seconds: float | None = None) -> None:
        """Don't ask again for a while (the user answered, or chose a mode)."""
        self._next_ask = self._clock() + (self.cooldown_s if seconds is None else seconds)
        self._trail.clear()

    def tick(self) -> bool:
        """One poll. True if it asked."""
        pos = self.position()
        now = self._clock()
        if pos is None:
            return False
        last, self._last = self._last, pos
        if last is None:
            return False
        if not self.enabled() or self.busy() or now < self._quiet_until or now < self._next_ask:
            self._trail.clear()
            return False
        if self.on_own_window(pos):
            self._trail.clear()  # reaching for Inzwi itself is not "using the computer"
            return False
        step = math.hypot(pos[0] - last[0], pos[1] - last[1])
        if step > 0:
            self._trail.append((now, step))
        while self._trail and now - self._trail[0][0] > self.window_s:
            self._trail.popleft()
        if sum(s for _, s in self._trail) < self.distance_px:
            return False
        self.snooze()
        log.info("[presence] the user is moving the mouse")
        try:
            self.on_user_moves()
        except Exception as exc:
            log.debug("mouse check-in failed: %s", exc)
        return True

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()

        def loop() -> None:
            while not self._stop.wait(self.interval_s):
                try:
                    self.tick()
                except Exception as exc:  # pragma: no cover - never kill the thread
                    log.debug("mouse watcher: %s", exc)

        self._thread = threading.Thread(target=loop, name="inzwi-mouse-watch", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()


# UIA control type -> the word NVDA says after the name.
ROLE_WORDS = {
    "ButtonControl": "button", "SplitButtonControl": "button", "HyperlinkControl": "link",
    "EditControl": "edit", "DocumentControl": "document", "CheckBoxControl": "check box",
    "RadioButtonControl": "radio button", "ComboBoxControl": "combo box", "ListItemControl": "list item",
    "MenuItemControl": "menu item", "TabItemControl": "tab", "TreeItemControl": "tree item",
    "TextControl": "", "ListControl": "list", "SliderControl": "slider", "HeaderItemControl": "column header",
    "DataItemControl": "", "WindowControl": "window", "PaneControl": "", "GroupControl": "grouping",
}


def focus_line(name: str, role: str) -> str:
    """What to say for a focused element: "Send, button". '' if there's nothing useful."""
    name = " ".join((name or "").split())[:120]
    word = ROLE_WORDS.get(role, role.replace("Control", "").lower() if role else "")
    if not name and word in ("", "window", "grouping"):
        return ""
    return f"{name}, {word}" if name and word else (name or word)


class FocusFollower:
    def __init__(self, say: Callable[[str], None], *, focused: Callable[[], tuple[str, str] | None],
                 enabled: Callable[[], bool] = lambda: True, speaking: Callable[[], bool] = lambda: False,
                 other_reader: Callable[[], bool] = lambda: False, interval_s: float = 0.35) -> None:
        self.say = say
        self.focused = focused
        self.enabled = enabled
        self.speaking = speaking
        self.other_reader = other_reader
        self.interval_s = interval_s
        self._last: tuple[str, str] | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def tick(self) -> str:
        """One poll. Returns what it said ('' if nothing)."""
        if not self.enabled():
            self._last = None
            return ""
        try:
            now = self.focused()
        except Exception:
            now = None
        if now is None or now == self._last:
            return ""
        first, self._last = self._last is None, now
        if first or self.speaking() or self.other_reader():
            return ""  # first look is where the user already was; a real reader speaks for itself
        line = focus_line(*now)
        if line:
            try:
                self.say(line)
            except Exception as exc:
                log.debug("focus echo failed: %s", exc)
        return line

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()

        def loop() -> None:
            while not self._stop.wait(self.interval_s):
                try:
                    self.tick()
                except Exception as exc:  # pragma: no cover
                    log.debug("focus follower: %s", exc)

        self._thread = threading.Thread(target=loop, name="inzwi-focus-follow", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
