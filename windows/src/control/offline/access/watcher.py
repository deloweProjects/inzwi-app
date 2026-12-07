"""Speaking up when the screen changes on its own, like NVDA does.

A sighted user sees a pop-up, an error box or a "Save changes?" dialog appear; a blind user hears
nothing unless something says it. ``ScreenWatcher.on_foreground`` is called by the app's window
tracker (about every 250 ms). When a new window comes to the front, waits ``settle_s`` for it to
finish drawing, and nothing else is going on, it calls ``announce(hwnd, dialog)``. The app then
reads the window (screen module) and speaks ``describe_window()``.

It stays quiet while Inzwi is busy and for ``quiet_s`` after Inzwi itself did something (the
window Inzwi just opened is already covered by its reply). Dialogs are the exception: they are
always announced, once Inzwi has finished talking, because a click's "Done" never says a question
is now waiting. Inzwi's own windows (the C# HUD and
App Settings, which run in a separate ``Inzwi.AppUI`` process) are never announced: ``is_own(hwnd)``.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

log = logging.getLogger("inzwi.access.watcher")

DIALOG_RETRIES = 15  # ~9 s of waiting for Inzwi to stop talking before a dialog is announced
DIALOG_CLASSES = frozenset({"#32770", "NUIDialog", "Credential Dialog Xaml Host", "OperationStatusWindow"})


class ScreenWatcher:
    def __init__(self, announce: Callable[[int, bool], None], *, busy: Callable[[], bool] = lambda: False,
                 current: Callable[[], int | None] = lambda: None, window_class: Callable[[int], str] = lambda h: "",
                 is_own: Callable[[int], bool] = lambda h: False,
                 settle_s: float = 0.6, quiet_s: float = 3.0, enabled: bool = True,
                 timer: Callable[[float, Callable[[], None]], None] | None = None) -> None:
        self.announce = announce
        self.busy = busy
        self.current = current  # foreground window right now (to check it's still there after settling)
        self.window_class = window_class
        self.is_own = is_own  # Inzwi's own windows (Inzwi.AppUI): never announced
        self.settle_s = settle_s
        self.quiet_s = quiet_s
        self.enabled = enabled
        self._timer = timer or self._thread_timer
        self._last_hwnd: int | None = None
        self._quiet_until = 0.0
        self._announced: set[int] = set()

    def mark_activity(self) -> None:
        """Inzwi just acted or spoke: windows appearing now are its own doing."""
        self._quiet_until = time.monotonic() + self.quiet_s

    def on_foreground(self, hwnd: int | None) -> None:
        if not self.enabled or not hwnd or hwnd == self._last_hwnd:
            return
        try:
            if self.is_own(hwnd):
                return  # "Now in Inzwi App Settings": the user opened it, Inzwi needn't say so
        except Exception:
            pass
        first = self._last_hwnd is None
        self._last_hwnd = hwnd
        if first:  # the window that was in front when Inzwi started: nothing new
            return
        self._timer(self.settle_s, lambda: self._settled(hwnd))

    def _settled(self, hwnd: int, tries: int = 0) -> None:
        try:
            if self.current() not in (None, hwnd):
                return  # it went away again (a flash, a tooltip)
            cls = ""
            try:
                cls = self.window_class(hwnd) or ""
            except Exception:
                pass
            dialog = cls in DIALOG_CLASSES
            if dialog and self.busy():
                # A dialog always matters, even one Inzwi's own click opened ("Save as", "Replace the
                # file?"): "Done, I clicked Save" doesn't tell the user a question is waiting. Wait
                # for Inzwi to finish talking, then say it.
                if tries < DIALOG_RETRIES:
                    self._timer(self.settle_s, lambda: self._settled(hwnd, tries + 1))
                return
            if not dialog and (self.busy() or time.monotonic() < self._quiet_until):
                return
            if not dialog and hwnd in self._announced:
                return  # switching back to a window already announced: no repeat of the full story
            self._announced.add(hwnd)
            log.info("[watcher] new %s %s", "dialog" if dialog else "window", hwnd)
            self.announce(hwnd, dialog)
        except Exception as exc:
            log.debug("watcher failed: %s", exc)

    @staticmethod
    def _thread_timer(delay: float, fn: Callable[[], None]) -> None:
        t = threading.Timer(delay, fn)
        t.daemon = True
        t.start()
