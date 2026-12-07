"""``AppUI``: Inzwi's window (the C# app in ``windows/``), driven from Python.

It has the same calls as the old Qt HUD (``update``, ``on_text_submit``, ``on_push_to_talk``...), so
``main.py`` uses either one the same way. Under the hood it starts ``Inzwi.AppUI.exe --bridge`` and
talks to it over stdin/stdout (``protocol.py``).

Threading: ``update`` and friends may be called from any thread (writes are locked). Messages from
the window are read on a background thread and handed to the Qt main thread, so callbacks run
there, as they did with the old HUD (``main.py`` moves heavy work to its workers). A Qt application
still exists, windowless: the highlight overlay and the event loop ``main.py`` runs need it.

If the window crashes it is restarted (up to ``MAX_RESTARTS`` times), quietly: no launch sound or
animation the second time."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import QApplication

from src.appui import protocol
from src.core.contracts import DISCLAIMER, ActionPlan, HUDState, LanguageMode

log = logging.getLogger("inzwi.appui")

HERE = Path(__file__).resolve().parent
EXE_NAME = "Inzwi.AppUI.exe"
READY_TIMEOUT_S = 10.0
MAX_RESTARTS = 3


def find_exe() -> Path | None:
    """The built window: INZWI_APPUI_EXE, next to a packaged Inzwi, or the build folders."""
    candidates = []
    if os.getenv("INZWI_APPUI_EXE"):
        candidates.append(Path(os.environ["INZWI_APPUI_EXE"]))
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).parent / "appui" / EXE_NAME)
    for config in ("Release", "Debug"):
        candidates.append(HERE / "windows" / "bin" / config / "net10.0-windows" / EXE_NAME)
    return next((p for p in candidates if p.is_file()), None)


HOTKEY_POLL_S = 0.025  # how often the Ctrl+Space push-to-talk keys are checked

class _Signals(QObject):
    message = Signal(object)
    ptt = Signal(bool)


class AppUI:
    """The window, from Python's side. ``AppUI.start()`` returns None if it can't run here."""

    def __init__(self, exe: Path | str, popen: Callable[..., Any] = subprocess.Popen,
                 ready_timeout: float = READY_TIMEOUT_S) -> None:
        self.app: QApplication = QApplication.instance() or QApplication(sys.argv)  # type: ignore[assignment]
        self.app.setQuitOnLastWindowClosed(False)
        self.exe, self._popen, self._ready_timeout = str(exe), popen, ready_timeout
        self.state = HUDState()
        self.mode = "full"
        self._lock_plan: ActionPlan | None = None
        self._hwnd = 0
        self._ready = threading.Event()
        self._write = threading.Lock()
        self._closing = False
        self._restarts = 0
        self._ptt_active = False
        self._minimised = False
        self._hotkey_hooks: list[Any] = []
        self._mic_provider: Callable[[], tuple[list[str], str | None]] | None = None
        self._models_provider: Callable[[], dict] | None = None

        self._text_cbs: list[Callable[[str], None]] = []
        self._ptt_pressed_cbs: list[Callable[[], None]] = []
        self._ptt_released_cbs: list[Callable[[], None]] = []
        self._language_cbs: list[Callable[[LanguageMode], None]] = []
        self._confirm_cbs: list[Callable[[], None]] = []
        self._cancel_cbs: list[Callable[[], None]] = []
        self._mic_cbs: list[Callable[[str | None], None]] = []
        self._quick_cbs: list[Callable[[str], None]] = []
        self._restart_cbs: list[Callable[[], None]] = []
        self._quit_cbs: list[Callable[[], None]] = []
        self._models_cbs: list[Callable[[dict], str]] = []
        self._view_cbs: list[Callable[[bool], None]] = []
        self._account_cbs: list[Callable[[str, str], None]] = []

        self._signals = _Signals()
        self._signals.message.connect(self._handle, Qt.QueuedConnection)
        self._signals.ptt.connect(self._ptt, Qt.QueuedConnection)
        self._spawn()
        if not self._ready.wait(self._ready_timeout):
            self.close()
            raise RuntimeError(f"{EXE_NAME} didn't start within {self._ready_timeout:.0f} s")

    @classmethod
    def start(cls) -> "AppUI | None":
        """The window if it's built and starts; None otherwise (main.py then uses the classic HUD)."""
        exe = find_exe()
        if exe is None:
            log.info("[appui] %s not built (scripts/build_appui.ps1); using the classic HUD", EXE_NAME)
            return None
        try:
            return cls(exe)
        except Exception as exc:
            log.warning("[appui] couldn't start %s: %s; using the classic HUD", exe, exc)
            return None

    # ------------------------------------------------------------------ the process
    def _spawn(self) -> None:
        self._ready.clear()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        args = [self.exe, "--bridge"] + (["--quiet-start"] if self._restarts else [])
        self._proc = self._popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 bufsize=0, creationflags=flags)
        threading.Thread(target=self._read_loop, args=(self._proc,), name="appui-read", daemon=True).start()
        self._send({"type": "config", "disclaimer": DISCLAIMER})

    def _read_loop(self, proc: Any) -> None:
        for line in iter(proc.stdout.readline, b""):
            msg = protocol.parse(line)
            if msg is None:
                continue
            if msg["type"] == "ready":
                self._hwnd = int(msg.get("hwnd") or 0)
                self._ready.set()
            self._signals.message.emit(msg)
        if not self._closing:
            self._signals.message.emit({"type": "_exited"})

    def _send(self, msg: dict) -> None:
        data = protocol.encode(msg)
        with self._write:
            try:
                self._proc.stdin.write(data)
                self._proc.stdin.flush()
            except (OSError, ValueError, AttributeError) as exc:
                log.debug("[appui] send failed: %s", exc)

    def close(self) -> None:
        self._closing = True
        self._send({"type": "quit"})
        try:
            self._proc.stdin.close()
        except Exception:
            pass

    # ------------------------------------------------------------------ Display API (any thread)
    def hwnd(self) -> int:
        return self._hwnd

    def show(self) -> None:
        self._send({"type": "show"})

    def update(self, state: HUDState) -> None:
        self.state = state
        if state.pending_confirmation is None:
            self._lock_plan = None
        self._send(protocol.state_message(state, self._lock_plan))

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self._send({"type": "mode", "mode": mode})

    def show_safety_lock(self, plan: ActionPlan) -> None:
        self._lock_plan = plan
        self._send(protocol.state_message(self.state, plan))

    def hide_safety_lock(self) -> None:
        self._lock_plan = None
        self._send(protocol.state_message(self.state, None))

    def open_settings(self) -> None:
        self._send_settings()

    def minimise(self) -> None:
        """Shrink the panel into the small dot in the corner (it still shows what Inzwi is doing)."""
        self._send(protocol.view_message(True))

    def restore(self) -> None:
        """Open the panel again from the corner dot."""
        self._send(protocol.view_message(False))

    def is_minimised(self) -> bool:
        """True while the window is the corner dot (as the window last reported)."""
        return self._minimised

    # ------------------------------------------------------------------ callbacks
    def on_text_submit(self, callback: Callable[[str], None]) -> None:
        self._text_cbs.append(callback)

    def on_push_to_talk(self, pressed: Callable[[], None], released: Callable[[], None]) -> None:
        self._ptt_pressed_cbs.append(pressed)
        self._ptt_released_cbs.append(released)

    def on_language_change(self, callback: Callable[[LanguageMode], None]) -> None:
        self._language_cbs.append(callback)

    def on_confirm(self, callback: Callable[[], None]) -> None:
        self._confirm_cbs.append(callback)

    def on_cancel(self, callback: Callable[[], None]) -> None:
        self._cancel_cbs.append(callback)

    def set_models_provider(self, provider: Callable[[], dict]) -> None:
        """``provider()`` returns the model settings to show (see providers.settings_view)."""
        self._models_provider = provider

    def on_models_change(self, callback: Callable[[dict], str]) -> None:
        """``callback(change)`` applies what the helper saved and returns a message to show."""
        self._models_cbs.append(callback)

    def set_mic_provider(self, provider: Callable[[], tuple[list[str], str | None]]) -> None:
        self._mic_provider = provider

    def on_mic_change(self, callback: Callable[[str | None], None]) -> None:
        self._mic_cbs.append(callback)

    def on_quick_launch(self, callback: Callable[[str], None]) -> None:
        self._quick_cbs.append(callback)

    def on_restart(self, callback: Callable[[], None]) -> None:
        self._restart_cbs.append(callback)

    def on_quit(self, callback: Callable[[], None]) -> None:
        self._quit_cbs.append(callback)

    def on_account_action(self, callback: Callable[[str, str], None]) -> None:
        """``callback(action, value)`` for the AI credit page: action is "open" (refresh), "create"
        (value = phone number), "topup" (value = dollars), "key" (value = a pasted key) or "setup".
        Answer later with :meth:`send_account`."""
        self._account_cbs.append(callback)

    def send_account(self, state: dict) -> None:
        """Draw the AI credit page (see protocol.account_message)."""
        self._send(protocol.account_message(state))

    def on_view_change(self, callback: Callable[[bool], None]) -> None:
        """``callback(minimised)`` when the window goes to the corner (True) or opens again (False)."""
        self._view_cbs.append(callback)

    # ------------------------------------------------------------------ global hotkey
    def enable_global_hotkey(self) -> bool:
        """System-wide hold-Ctrl+Space push-to-talk. False if unavailable; Ctrl+Space in the window
        and the Talk button still work.

        It polls the key state (GetAsyncKeyState) instead of installing a keyboard hook. The old hook
        (the `keyboard` package) ran in Python, so every key press on the whole computer waited for
        Inzwi: while the Shona voice model kept Python busy, Notepad got "nhasi eeeee" for a typed
        sentence. A poll can never slow or garble anyone's typing."""
        if sys.platform != "win32":
            return False
        try:
            import ctypes

            state = ctypes.windll.user32.GetAsyncKeyState
        except Exception as exc:
            log.warning("global Ctrl+Space hotkey unavailable: %s", exc)
            return False
        self._hotkey_stop = threading.Event()
        stop = self._hotkey_stop

        def down(vk: int) -> bool:
            return bool(state(vk) & 0x8000)

        def poll() -> None:
            held = False
            while not stop.wait(HOTKEY_POLL_S):
                try:
                    space = down(0x20)  # VK_SPACE
                    if not held and space and down(0x11):  # VK_CONTROL
                        held = True
                        self._signals.ptt.emit(True)
                    elif held and not space:
                        held = False
                        self._signals.ptt.emit(False)
                except Exception as exc:  # pragma: no cover - never kill the thread
                    log.debug("hotkey poll: %s", exc)

        threading.Thread(target=poll, name="inzwi-ptt-poll", daemon=True).start()
        return True

    def disable_global_hotkey(self) -> None:
        stop = getattr(self, "_hotkey_stop", None)
        if stop is not None:
            stop.set()
        self._hotkey_hooks = []

    # ------------------------------------------------------------------ messages from the window (Qt thread)
    @Slot(object)
    def _handle(self, msg: dict) -> None:
        kind = msg.get("type")
        if kind == "ready":
            self.set_mode(self.mode)
            self.update(self.state)
            if self._minimised:          # a restarted window comes back the way the user left it
                self.minimise()
        elif kind == "text":
            text = str(msg.get("text") or "").strip()
            if text:
                self._fire(self._text_cbs, text)
        elif kind == "ptt":
            self._ptt(bool(msg.get("down")))
        elif kind == "language":
            try:
                self._fire(self._language_cbs, LanguageMode(msg.get("value")))
            except ValueError:
                pass
        elif kind == "confirm":
            self._fire(self._confirm_cbs)
        elif kind == "cancel":
            self._fire(self._cancel_cbs)
        elif kind == "open_settings":
            self._send_settings()
        elif kind == "mic":
            self._fire(self._mic_cbs, msg.get("name") or None)
        elif kind == "quick":
            self._fire(self._quick_cbs, str(msg.get("key") or ""))
        elif kind == "models_save":
            self._save_models(msg.get("change") or {})
        elif kind == "account":
            self._fire(self._account_cbs, str(msg.get("action") or "open"), str(msg.get("value") or ""))
        elif kind == "view":
            minimised = msg.get("view") == "mini"
            if minimised != self._minimised:
                self._minimised = minimised
                self._fire(self._view_cbs, minimised)
        elif kind == "restart":
            self._fire(self._restart_cbs)
        elif kind == "quit":
            self._fire(self._quit_cbs)
        elif kind == "_exited":
            self._exited()

    def _exited(self) -> None:
        if self._closing:
            return
        if self._restarts >= MAX_RESTARTS:
            log.error("[appui] the window keeps closing; giving up after %d restarts", self._restarts)
            return
        self._restarts += 1
        log.warning("[appui] the window closed unexpectedly; restarting it (%d/%d)", self._restarts, MAX_RESTARTS)
        self._spawn()

    @Slot(bool)
    def _ptt(self, down: bool) -> None:
        if down and not self._ptt_active:
            self._ptt_active = True
            self._fire(self._ptt_pressed_cbs)
        elif not down and self._ptt_active:
            self._ptt_active = False
            self._fire(self._ptt_released_cbs)

    def _send_settings(self) -> None:
        mics: list[str] = []
        selected = None
        if self._mic_provider is not None:
            try:
                mics, selected = self._mic_provider()
            except Exception as exc:
                log.warning("mic provider failed: %s", exc)
        models = None
        if self._models_provider is not None:
            try:
                models = self._models_provider()
            except Exception as exc:
                log.warning("models provider failed: %s", exc)
        self._send(protocol.settings_message(mics, selected, models))

    def _save_models(self, change: dict) -> None:
        message = ""
        for callback in list(self._models_cbs):
            try:
                message = callback(change) or message
            except Exception as exc:
                log.warning("models callback failed: %s", exc)
                message = f"I couldn't save the model settings: {exc}"
        self._send({"type": "models_saved", "message": message})
        self._send_settings()

    def _fire(self, callbacks: list[Callable[..., None]], *args: Any) -> None:
        for cb in list(callbacks):
            try:
                cb(*args)
            except Exception:
                log.exception("window callback failed")
