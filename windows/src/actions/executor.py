"""Click/type/scroll execution, yellow highlight box, Safety Lock gate. Owner: Local Agent.

Implements contracts.Actor.

Safety Lock: a plan is held (never executed) when the LLM marked it `RiskLevel.HIGH`
OR the target element's name contains a HIGH_RISK_KEYWORDS word. It only runs after
`confirm_pending()` (the HUD CONFIRM button / a spoken "Confirm"). Nothing here raises.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any, Callable

from src.safety.lock import hold_message
from src.safety.privacy import typing_refusal
from src.safety.risk import needs_confirmation
from src.core.phrases import Phrase
from src.core.contracts import (
    ACTIONS,
    ActionPlan,
    ExecutionResult,
    UIElement,
)
from src.screen.screen_reader import ScreenReader

try:
    import uiautomation as auto  # type: ignore
except Exception:  # pragma: no cover - depends on platform
    auto = None

log = logging.getLogger("inzwi.executor")

# Aliases the brain/HUD may emit that map onto contract ACTIONS.
ACTION_ALIASES: dict[str, str] = {
    "scroll": "scroll_down",
    "read_only": "speak_only",
    "read": "speak_only",
}
# Actions that only talk; nothing on screen changes. ("look" is handled by the agent loop.)
NO_OP_ACTIONS = frozenset({"summarize", "speak_only", "look"})
WAIT_SECONDS = 1.5
# `open_app` is not in contracts.ACTIONS yet (see CHANGELOG contract change request);
# supported here behind an allowlist so an LLM string can never launch arbitrary commands.
OPEN_APP_ACTION = "open_app"
APP_ALLOWLIST: dict[str, str] = {
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "files": "explorer.exe",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "browser": "msedge",
    "chrome": "chrome",
    "google chrome": "chrome",
    "word": "winword",
    "excel": "excel",
    "settings": "ms-settings:",
}
SCROLL_WHEEL_TIMES = 5


class Highlighter:
    """Bright yellow 4px frameless, click-through overlay drawn around a rect.

    Qt widgets must live on the GUI thread, so requests are marshalled through a
    queued signal; without a running QApplication it degrades to a log line."""

    def __init__(self) -> None:
        self._bridge: Any | None = None
        self._lock = threading.Lock()

    def _ensure_bridge(self) -> Any | None:
        with self._lock:
            if self._bridge is not None:
                return self._bridge
            try:
                from PySide6.QtWidgets import QApplication

                app = QApplication.instance()
                if app is None:
                    return None
                bridge = _make_overlay_bridge()
                bridge.moveToThread(app.thread())
                self._bridge = bridge
                return bridge
            except Exception as exc:
                log.info("highlight overlay unavailable (%s); logging only", exc)
                return None

    def show(self, rect: tuple[int, int, int, int], duration_ms: int) -> None:
        log.info("[highlight] target rect=%s for %d ms", rect, duration_ms)
        bridge = self._ensure_bridge()
        if bridge is None:
            return
        try:
            bridge.request.emit(tuple(int(v) for v in rect), int(duration_ms))
        except Exception as exc:
            log.info("highlight failed: %s", exc)


def _make_overlay_bridge() -> Any:
    from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
    from PySide6.QtGui import QColor, QPainter, QPen
    from PySide6.QtWidgets import QWidget

    pad = 6

    class _Overlay(QWidget):
        def __init__(self) -> None:
            super().__init__(
                None,
                Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                | Qt.WindowTransparentForInput,
            )
            self.setAttribute(Qt.WA_TranslucentBackground)
            self.setAttribute(Qt.WA_ShowWithoutActivating)
            self.setAttribute(Qt.WA_TransparentForMouseEvents)

        def paintEvent(self, _event: Any) -> None:  # noqa: N802 (Qt API)
            p = QPainter(self)
            p.setPen(QPen(QColor("#FFE600"), 4))
            p.drawRect(self.rect().adjusted(2, 2, -2, -2))
            p.end()

    class _Bridge(QObject):
        request = Signal(tuple, int)

        def __init__(self) -> None:
            super().__init__()
            self._overlay: _Overlay | None = None
            self.request.connect(self._show, Qt.QueuedConnection)

        @Slot(tuple, int)
        def _show(self, rect: tuple, duration_ms: int) -> None:
            try:
                if self._overlay is None:
                    self._overlay = _Overlay()
                left, top, right, bottom = rect
                # Screen rects are physical pixels; Qt geometry is logical pixels.
                ratio = self._overlay.devicePixelRatioF() or 1.0
                self._overlay.setGeometry(
                    int(left / ratio) - pad, int(top / ratio) - pad,
                    int((right - left) / ratio) + 2 * pad, int((bottom - top) / ratio) + 2 * pad,
                )
                self._overlay.show()
                self._overlay.raise_()
                QTimer.singleShot(max(duration_ms, 0) + 150, self._overlay.hide)
            except Exception as exc:
                log.info("overlay draw failed: %s", exc)

    return _Bridge()


class Executor:
    def __init__(
        self,
        reader: ScreenReader,
        highlight_ms: int = 500,
        highlighter: Highlighter | None = None,
        app_launcher: Callable[[str], None] | None = None,
        desktop: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
        mcp: Any | None = None,
    ) -> None:
        """`desktop` (src.actions.desktop.Desktop) powers open_app/open_url/press_key. `app_launcher`
        is the legacy fire-and-forget launcher; when given (tests) it is used for open_app."""
        self._reader = reader
        self._highlight_ms = highlight_ms
        self._highlighter = highlighter or Highlighter()
        self._app_launcher = app_launcher
        if desktop is None and app_launcher is None:
            from src.actions.desktop import Desktop

            desktop = Desktop()
        self._desktop = desktop
        self._sleep = sleep
        self.mcp = mcp  # src.actions.mcp_hub.McpHub for "mcp_call" (main sets it once the hub starts)
        self._pending: ActionPlan | None = None
        self._lock = threading.RLock()

    @property
    def pending(self) -> ActionPlan | None:
        """Action held by the Safety Lock, if any."""
        return self._pending

    # ------------------------------------------------------------------ Safety Lock
    def is_high_risk(self, plan: ActionPlan, element: UIElement | None) -> bool:
        """The Safety Lock decision (src/safety/risk.py)."""
        read_only = self.mcp.is_read_only if self.mcp is not None else None
        return needs_confirmation(plan, element, read_only)

    def execute(self, plan: ActionPlan) -> ExecutionResult:
        """Run the plan. High-risk -> store as pending, do NOT act, return blocked_by_safety_lock=True."""
        try:
            with self._lock:
                element = self._reader.get_element(plan.element_id) if plan.element_id is not None else None
                if self.is_high_risk(plan, element):
                    self._pending = plan
                    target = f" on '{element.name}'" if element else ""
                    what = f"{_normalize_action(plan.action)}{target}"
                    if plan.tool:
                        from src.actions.mcp_hub import describe_call

                        what = describe_call(str(plan.tool.get("name") or ""), plan.tool.get("args") or {})
                    msg = hold_message(what)
                    log.warning("[safety-lock] HOLD %s%s (reason=%s)", plan.action, target, plan.reason)
                    return ExecutionResult(executed=False, blocked_by_safety_lock=True, message=msg)
            return self._perform(plan)
        except Exception as exc:
            log.exception("execute failed")
            return ExecutionResult(executed=False, message=f"Sorry, that action failed: {exc}")

    def confirm_pending(self) -> ExecutionResult:
        """Execute the held action (user said Confirm)."""
        with self._lock:
            plan, self._pending = self._pending, None
        if plan is None:
            return ExecutionResult(executed=False, message="There is nothing waiting for confirmation.")
        log.warning("[safety-lock] CONFIRMED %s on %s", plan.action, plan.element_id)
        try:
            return self._perform(plan)
        except Exception as exc:
            log.exception("confirmed action failed")
            return ExecutionResult(executed=False, message=f"Sorry, that action failed: {exc}")

    def cancel_pending(self) -> None:
        """Drop the held action (user said Cancel / anything else)."""
        with self._lock:
            if self._pending is not None:
                log.warning("[safety-lock] CANCELLED %s", self._pending.action)
            self._pending = None

    # ------------------------------------------------------------------ highlight
    def highlight(self, rect: tuple[int, int, int, int]) -> None:
        """Draw a bright yellow 4px border around rect for highlight_ms."""
        if not rect or rect[2] <= rect[0] or rect[3] <= rect[1]:
            return
        try:
            self._highlighter.show(rect, self._highlight_ms)
            if self._highlight_ms > 0:
                _wait_ms(self._highlight_ms)
        except Exception as exc:
            log.info("highlight skipped: %s", exc)

    # ------------------------------------------------------------------ actions
    def _perform(self, plan: ActionPlan) -> ExecutionResult:
        action = _normalize_action(plan.action)
        if action in NO_OP_ACTIONS:
            return ExecutionResult(executed=True, message=plan.reply or "")
        if action == OPEN_APP_ACTION:
            return self._open_app(plan.text_input or "")
        if action == "open_url":
            return self._open_url(plan.text_input or "")
        if action == "wait":
            self._sleep(WAIT_SECONDS)
            return ExecutionResult(executed=True, message="Waited for the page.")
        if action == "press_key":
            return self._press_key(plan)
        if action == "hotkey":
            return self._hotkey(plan.text_input or "")
        if action == "switch_window":
            return self._switch_window(plan.text_input or "")
        if action == "mcp_call":
            return self._mcp_call(plan)
        if action not in ACTIONS:
            return ExecutionResult(executed=False, message=f"I can't do '{plan.action}' yet.")

        if action in ("scroll_down", "scroll_up"):
            return self._scroll(plan, down=(action == "scroll_down"))

        element = self._reader.get_element(plan.element_id) if plan.element_id is not None else None
        control = self._reader.get_control(plan.element_id) if plan.element_id is not None else None
        if element is None or control is None:
            return ExecutionResult(executed=False, message="I couldn't find that element on screen.")
        refusal = typing_refusal(element) if action == "type" else None
        if refusal:
            # Enforced here, not only in the prompt: never type into password / PIN / OTP / card
            # fields, even after Confirm (the text would have come from, and gone to, the model).
            log.warning("[safety] refused to type into sensitive field id=%s", element.id)
            return ExecutionResult(executed=False, message=refusal)

        hwnd, idle = self._watch_navigation(action == "click" or plan.press_enter)
        with _uia_thread():
            self.highlight(element.rect)
            if action == "click":
                try:
                    _click(control)
                except Exception as exc:
                    log.info("[action] click '%s' failed: %s", element.name, exc)
                    why = Phrase("covered", "something is covering it on screen") if "covering" in str(exc) else str(exc)
                    return ExecutionResult(executed=False, message=Phrase(
                        "couldnt_click_why", "I couldn't click {name}: {why}.", name=element.name, why=why))
                log.info("[action] click '%s' (id=%s)", element.name, element.id)
                self._wait_navigation(hwnd, idle)
                return ExecutionResult(executed=True, message=plan.reply or f"Clicked {element.name}.")
            # action == "type"
            text = plan.text_input or ""
            _type_into(control, text)
            log.info("[action] type %d chars into '%s' (id=%s)", len(text), element.name, element.id)
            if plan.press_enter:
                control.SendKeys("{Enter}", waitTime=0.1)
                log.info("[action] press Enter in '%s'", element.name)
                self._wait_navigation(hwnd, idle)
            return ExecutionResult(executed=True, message=plan.reply or f"Typed into {element.name}.")

    def _mcp_call(self, plan: ActionPlan) -> ExecutionResult:
        tool = plan.tool or {}
        if self.mcp is None:
            return ExecutionResult(executed=False, message="no MCP tools are connected")
        ok, text = self.mcp.call(str(tool.get("name") or ""), tool.get("args") or {})
        return ExecutionResult(executed=ok, message=text)

    def _scroll(self, plan: ActionPlan, down: bool) -> ExecutionResult:
        target = None
        if plan.element_id is not None:
            target = self._reader.get_control(plan.element_id)
        if target is None:
            target = self._reader.window_control()
        with _uia_thread():
            if target is not None:
                method = "WheelDown" if down else "WheelUp"
                getattr(target, method)(wheelTimes=SCROLL_WHEEL_TIMES)
            elif auto is not None:
                (auto.WheelDown if down else auto.WheelUp)(SCROLL_WHEEL_TIMES)
            else:
                return ExecutionResult(executed=False, message="Scrolling isn't available here.")
        log.info("[action] scroll %s", "down" if down else "up")
        return ExecutionResult(executed=True, message=plan.reply or ("Scrolled down." if down else "Scrolled up."))

    def _open_url(self, url: str) -> ExecutionResult:
        from src.actions.inputs import normalize_url

        safe = normalize_url(url)
        if safe is None or self._desktop is None:
            return ExecutionResult(executed=False, message=f"I can't open '{url}'.")
        hwnd = self._desktop.open_url(safe)
        if not hwnd:
            return ExecutionResult(executed=False, message="I couldn't open Chrome.")
        self._set_target(hwnd)
        log.info("[action] open_url %s", safe)
        return ExecutionResult(executed=True, message=f"Opened {safe}.")

    def _watch_navigation(self, may_navigate: bool) -> tuple[int | None, str | None]:
        """Before an action that may load a new page: remember the browser's idle state."""
        hwnd = getattr(self._reader, "last_hwnd", None)
        if not may_navigate or not hwnd or not hasattr(self._desktop, "reload_button_name"):
            return hwnd, None
        return hwnd, self._desktop.reload_button_name(hwnd)

    def _wait_navigation(self, hwnd: int | None, idle: str | None) -> None:
        if hwnd and idle is not None and hasattr(self._desktop, "wait_for_load"):
            self._desktop.wait_for_load(hwnd, idle)

    def _press_key(self, plan: ActionPlan) -> ExecutionResult:
        key = (plan.text_input or "").lower()
        control = self._reader.get_control(plan.element_id) if plan.element_id is not None else None
        hwnd, idle = self._watch_navigation(key == "enter")
        ok = self._desktop is not None and self._desktop.press_key(key, hwnd=hwnd, control=control)
        if ok:
            self._wait_navigation(hwnd, idle)
        log.info("[action] press_key %s -> %s", key, ok)
        return ExecutionResult(executed=bool(ok), message=f"Pressed {key}." if ok else f"I couldn't press {key}.")

    def _hotkey(self, name: str) -> ExecutionResult:
        key = name.lower().strip().replace(" ", "_")
        target = getattr(self._reader, "last_hwnd", None)
        hwnd, idle = self._watch_navigation(key in ("back", "forward", "refresh"))
        ok = self._desktop is not None and hasattr(self._desktop, "hotkey") and self._desktop.hotkey(key, hwnd=target)
        if ok:
            self._wait_navigation(hwnd, idle)
        log.info("[action] hotkey %s -> %s", key, ok)
        spoken = key.replace("_", " ")
        return ExecutionResult(executed=bool(ok), message=f"Done: {spoken}." if ok else f"I couldn't do {spoken}.")

    def _switch_window(self, title: str) -> ExecutionResult:
        finder = getattr(self._desktop, "find_window_titled", None)
        hwnd = finder(title) if finder is not None else None
        if not hwnd or not self._desktop.focus(hwnd):
            return ExecutionResult(executed=False, message=f"I couldn't find a window called {title}.")
        self._set_target(hwnd)
        log.info("[action] switch_window %r (hwnd=%s)", title, hwnd)
        return ExecutionResult(executed=True, message=f"Switched to {title}.")

    def _set_target(self, hwnd: int) -> None:
        setter = getattr(self._reader, "set_target", None)
        if setter is not None:
            setter(hwnd)

    def _open_app(self, name: str) -> ExecutionResult:
        if self._app_launcher is None and self._desktop is not None:
            hwnd = self._desktop.launch_or_focus(name)
            if not hwnd:
                return ExecutionResult(executed=False, message=f"I couldn't open '{name}'.")
            self._set_target(hwnd)
            log.info("[action] open_app %s (hwnd=%s)", name, hwnd)
            return ExecutionResult(executed=True, message=f"Opened {name}.")
        key = " ".join(name.lower().split()).removesuffix(".exe")
        target = APP_ALLOWLIST.get(key)
        if target is None:
            return ExecutionResult(executed=False, message=f"I can't open '{name}' — it isn't on my safe app list.")
        self._app_launcher(target)
        log.info("[action] open_app %s -> %s", name, target)
        return ExecutionResult(executed=True, message=f"Opening {name}.")


# ---------------------------------------------------------------------- helpers
def _normalize_action(action: str | None) -> str:
    a = (action or "").strip().lower()
    return ACTION_ALIASES.get(a, a)


def _covered_by_other_window(control: Any) -> bool:
    """True when the middle of the control is hidden behind another top-level window (Inzwi's own
    panel, a popup): a mouse click there would land on that window, not on the control."""
    try:
        import ctypes
        from ctypes import wintypes

        rect = control.BoundingRectangle
        x, y = (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
        top = control.GetTopLevelControl()
        own = int(getattr(top, "NativeWindowHandle", 0) or 0)
        if not own:
            return False
        user32 = ctypes.windll.user32
        user32.WindowFromPoint.restype = wintypes.HWND
        user32.GetAncestor.restype = wintypes.HWND
        hit = user32.WindowFromPoint(wintypes.POINT(x, y))
        root = user32.GetAncestor(hit, 2) if hit else None  # GA_ROOT
        return bool(root) and int(root) != own
    except Exception:
        return False


def _click_without_mouse(control: Any) -> bool:
    """Activate the control through UI Automation (no pointer): Invoke, Select, Toggle, Expand."""
    for getter, call in (("GetInvokePattern", "Invoke"), ("GetSelectionItemPattern", "Select"),
                         ("GetTogglePattern", "Toggle"), ("GetExpandCollapsePattern", "Expand")):
        try:
            pattern = getattr(control, getter)()
            if pattern is not None:
                getattr(pattern, call)()
                return True
        except Exception:
            continue
    return False


def _click(control: Any, covered: Callable[[Any], bool] = _covered_by_other_window) -> None:
    """Click the control. If another window covers it (Inzwi's panel over a dialog button), the
    mouse would hit that window instead and report a false success: use UI Automation then, and
    raise when the control can't be activated that way."""
    if covered(control):
        log.info("[action] target is covered by another window; activating it without the mouse")
        if _click_without_mouse(control):
            return
        raise RuntimeError("something is covering it on screen")
    try:
        control.Click(simulateMove=False, waitTime=0.1)
        return
    except Exception as exc:
        log.info("mouse click failed (%s); trying Invoke pattern", exc)
    control.GetInvokePattern().Invoke()


def _type_into(control: Any, text: str) -> None:
    try:
        control.SetFocus()
    except Exception:
        pass
    try:
        control.GetValuePattern().SetValue(text)
        return
    except Exception:
        pass
    # SendKeys treats {} as key codes; escape braces so the literal text is typed.
    escaped = text.replace("{", "{{}").replace("}", "{}}")
    control.SendKeys(escaped, interval=0.01, waitTime=0.05)


def _launch_app(target: str) -> None:
    if os.name != "nt":
        raise RuntimeError("open_app is only supported on Windows")
    os.startfile(target)  # type: ignore[attr-defined]  # allowlisted targets only


def _wait_ms(ms: int) -> None:
    """Sleep without freezing the GUI when called on the Qt thread."""
    try:
        from PySide6.QtCore import QCoreApplication, QEventLoop, QThread, QTimer

        app = QCoreApplication.instance()
        if app is not None and QThread.currentThread() == app.thread():
            loop = QEventLoop()
            QTimer.singleShot(ms, loop.quit)
            loop.exec()
            return
    except Exception:
        pass
    time.sleep(ms / 1000.0)


class _uia_thread:
    """COM must be initialised on whichever thread touches UIA controls."""

    def __enter__(self) -> "_uia_thread":
        self._ctx = None
        if auto is not None:
            try:
                self._ctx = auto.UIAutomationInitializerInThread(debug=False)
                self._ctx.__enter__()
            except Exception:
                self._ctx = None
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._ctx is not None:
            try:
                self._ctx.__exit__(*exc)
            except Exception:
                pass
