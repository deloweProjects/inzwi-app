"""Window / app / browser control for the agent loop (Win32 + UI Automation). Owner: Local Agent.

- `launch_or_focus(app)`: finds an existing top-level window of an allowlisted app (by process exe
  or title) and brings it to the front, or launches it and waits for its window.
- `open_url(url)`: focuses Chrome, locates the address bar (Omnibox) through UIA, types the URL and
  presses Enter, then waits for the page title to change. Falls back to `chrome.exe <url>`.
- `press_key`, `wait_for_title_change`, `screenshot` (PNG for the vision fallback).

Everything is defensive: methods return None/False instead of raising.
"""

from __future__ import annotations

import ctypes
import io
import logging
import os
import subprocess
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Any, Callable

log = logging.getLogger("inzwi.desktop")

try:
    import uiautomation as auto  # type: ignore
except Exception:  # pragma: no cover
    auto = None


@dataclass(frozen=True)
class AppSpec:
    key: str
    launch: str  # exe / shell target passed to os.startfile (or resolved path)
    exes: tuple[str, ...] = ()  # process image names that own its windows
    titles: tuple[str, ...] = ()  # window-title substrings (UWP apps run in ApplicationFrameHost)
    aliases: tuple[str, ...] = field(default_factory=tuple)


APPS: dict[str, AppSpec] = {
    spec.key: spec
    for spec in (
        AppSpec("chrome", "chrome", ("chrome.exe",), aliases=("google chrome", "browser", "the browser")),
        AppSpec("edge", "msedge", ("msedge.exe",), aliases=("microsoft edge",)),
        AppSpec("notepad", "notepad.exe", ("notepad.exe",), ("Notepad",)),
        AppSpec("calculator", "calc.exe", ("calculatorapp.exe",), ("Calculator",), ("calc",)),
        AppSpec("explorer", "explorer.exe", (), ("File Explorer",), ("file explorer", "files")),
        AppSpec("paint", "mspaint.exe", ("mspaint.exe",), ("Paint",)),
        AppSpec("word", "winword", ("winword.exe",), aliases=("microsoft word",)),
        AppSpec("excel", "excel", ("excel.exe",), aliases=("microsoft excel",)),
        AppSpec("settings", "ms-settings:", ("systemsettings.exe",), ("Settings",), ("windows settings",)),
    )
}

KEY_CODES: dict[str, str] = {
    "enter": "{Enter}", "tab": "{Tab}", "escape": "{Esc}", "backspace": "{Back}",
    "delete": "{Delete}", "space": "{Space}", "up": "{Up}", "down": "{Down}", "left": "{Left}",
    "right": "{Right}", "pageup": "{PageUp}", "pagedown": "{PageDown}", "home": "{Home}",
    "end": "{End}", "f5": "{F5}",
}

MODIFIER_CODES = {"control": "{Ctrl}", "ctrl": "{Ctrl}", "alt": "{Alt}", "shift": "{Shift}",
                  "windows": "{Win}", "win": "{Win}", "window": "{Win}"}


def key_code(key: str) -> str | None:
    """A spoken key or combination -> SendKeys code: "enter" -> "{Enter}", "control s" ->
    "{Ctrl}s", "control plus shift t" -> "{Ctrl}{Shift}t", "alt f4" -> "{Alt}{F4}". None if unknown.
    A bare letter needs a modifier (typing letters is the "type" command's job)."""
    import re

    words = [w for w in re.split(r"[\s+\-]+", (key or "").lower().strip()) if w and w not in ("plus", "and", "key")]
    mods: list[str] = []
    while words and words[0] in MODIFIER_CODES:
        mods.append(MODIFIER_CODES[words.pop(0)])
    rest = "".join(words)
    rest = {"return": "enter", "esc": "escape"}.get(rest, rest)
    if rest in KEY_CODES:
        base = KEY_CODES[rest]
    elif re.fullmatch(r"f(?:[1-9]|1[0-2])", rest):
        base = "{%s}" % rest.upper()
    elif mods and len(rest) == 1 and rest.isalnum():
        base = rest
    else:
        return None
    return "".join(dict.fromkeys(mods)) + base


# Named shortcuts for voice commands ("copy", "go back", ...): uiautomation SendKeys syntax.
HOTKEYS: dict[str, str] = {
    "copy": "{Ctrl}c", "paste": "{Ctrl}v", "cut": "{Ctrl}x", "undo": "{Ctrl}z", "redo": "{Ctrl}y",
    "select_all": "{Ctrl}a", "save": "{Ctrl}s", "find": "{Ctrl}f", "new_tab": "{Ctrl}t",
    "close_tab": "{Ctrl}w", "next_tab": "{Ctrl}{Tab}", "previous_tab": "{Ctrl}{Shift}{Tab}",
    "back": "{Alt}{Left}", "forward": "{Alt}{Right}", "refresh": "{F5}", "zoom_in": "{Ctrl}{Add}",
    "zoom_out": "{Ctrl}{Subtract}", "switch_window": "{Alt}{Tab}", "show_desktop": "{Win}d",
}

OMNIBOX_CLASS = "OmniboxViewViews"  # Chrome/Edge address bar (not localized, unlike its Name)
RELOAD_CLASS = "ReloadButton"  # its Name flips Reload <-> Stop while a page loads
BROWSER_EXES = ("chrome.exe", "msedge.exe")


def resolve_app(name: str | None) -> AppSpec | None:
    key = " ".join((name or "").lower().replace(".exe", "").split())
    if key in APPS:
        return APPS[key]
    return next((s for s in APPS.values() if key in s.aliases), None)


# ---------------------------------------------------------------------- Win32 helpers
if os.name == "nt":
    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32
else:  # pragma: no cover
    _user32 = _kernel32 = None


def ensure_dpi_aware() -> None:
    """Make UIA rects, window rects and screenshots agree on physical pixels (scripts only;
    Qt already does this for the app)."""
    if os.name != "nt":
        return
    try:
        _user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
    except Exception:
        pass


class _MouseInput(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _KeybdInput(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("mi", _MouseInput), ("ki", _KeybdInput), ("pad", ctypes.c_byte * 32)]

    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _nudge_input() -> None:
    """Send an empty mouse input (no movement, no buttons). Windows lets the process that sent the
    last input take the foreground; unlike a key press it can't trigger menus or shortcuts."""
    if _user32 is None:
        return
    try:
        item = _Input(type=0)  # INPUT_MOUSE, all zero
        _user32.SendInput(1, ctypes.byref(item), ctypes.sizeof(_Input))
    except Exception as exc:
        log.debug("input nudge failed: %s", exc)


def unicode_key_events(text: str) -> list[tuple[int, int, int]]:
    """(virtual key, scan code, flags) for each key event that types ``text``: letters go as Unicode
    characters (any language, whatever the keyboard layout), a new line as the Enter key."""
    events: list[tuple[int, int, int]] = []
    for ch in (text or "").replace("\r\n", "\n").replace("\r", "\n"):
        if ch == "\n":
            events += [(0x0D, 0, 0), (0x0D, 0, 2)]  # VK_RETURN down / up
            continue
        units = ch.encode("utf-16-le")
        for i in range(0, len(units), 2):  # characters outside the BMP are two UTF-16 units
            code = int.from_bytes(units[i:i + 2], "little")
            events += [(0, code, 4), (0, code, 4 | 2)]  # KEYEVENTF_UNICODE, + KEYEVENTF_KEYUP
    return events


def send_text(text: str, chunk: int = 200) -> bool:
    """Type text into whatever has keyboard focus, in a few atomic SendInput calls.

    Typing letter by letter with pauses (uiautomation SendKeys) garbled text in the live test: while
    the Shona voice loaded, Notepad got "mangwanani oooooooooo" for "mangwanani ndiri kunyora". One
    SendInput call queues all its keys together, so nothing can come between them."""
    if _user32 is None:
        return False
    events = unicode_key_events(text)
    try:
        for start in range(0, len(events), chunk):
            part = events[start:start + chunk]
            arr = (_Input * len(part))()
            for item, (vk, scan, flags) in zip(arr, part):
                item.type = 1  # INPUT_KEYBOARD
                item.u.ki = _KeybdInput(vk, scan, flags, 0, 0)
            sent = _user32.SendInput(len(part), arr, ctypes.sizeof(_Input))
            if sent != len(part):
                log.warning("send_text: %d of %d key events went through", sent, len(part))
                return False
            time.sleep(0.02)
        return True
    except Exception as exc:
        log.warning("send_text failed: %s", exc)
        return False


TEXT_CLIPBOARD_FORMATS = {1, 7, 13, 16}  # CF_TEXT, CF_OEMTEXT, CF_UNICODETEXT, CF_LOCALE


def paste_text(text: str, settle_s: float = 0.35) -> bool:
    """Put text in with one paste (Ctrl+V) into whatever has keyboard focus, then give the user's
    clipboard back. False (nothing done) when that isn't safe, and the caller types instead.

    Why: apps with autocorrect race against machine-speed typing. In the live test Notepad turned
    "nhasi ndaedza Inzwi..." into "nhasi eeeee" right after the first word it didn't know, and
    every Shona word is one it doesn't know. A paste is one edit: nothing to race.
    Only when the clipboard holds plain text (or nothing): a picture or files the user copied are
    never thrown away for this."""
    if auto is None or not text:
        return False
    try:
        formats = set(auto.GetClipboardFormats() or {})
        if formats - TEXT_CLIPBOARD_FORMATS:
            return False
        old = auto.GetClipboardText() if formats else None
        if not auto.SetClipboardText(text):
            return False
        auto.SendKeys("{Ctrl}v", waitTime=0.05)
        time.sleep(settle_s)  # the app reads the clipboard after the key press arrives
        if old is not None:
            auto.SetClipboardText(old)
        elif _user32 is not None and _user32.OpenClipboard(None):
            _user32.EmptyClipboard()
            _user32.CloseClipboard()
        return True
    except Exception as exc:
        log.warning("paste_text failed: %s", exc)
        return False


def window_title(hwnd: int) -> str:
    if not hwnd or _user32 is None:
        return ""
    buf = ctypes.create_unicode_buffer(512)
    _user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def window_class(hwnd: int) -> str:
    """Win32 class name ('#32770' = a standard dialog box)."""
    if not hwnd or _user32 is None:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    _user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def window_exe(hwnd: int) -> str:
    if not hwnd or _user32 is None:
        return ""
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    handle = _kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        _kernel32.CloseHandle(handle)


def top_level_windows() -> list[int]:
    """Visible, titled, top-level windows in Z-order (front first)."""
    if _user32 is None:
        return []
    found: list[int] = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd: int, _lp: int) -> bool:
        if _user32.IsWindowVisible(hwnd) and _user32.GetWindowTextLengthW(hwnd) > 0 \
                and not _user32.GetWindow(hwnd, 4):  # GW_OWNER: skip owned popups
            found.append(int(hwnd))
        return True

    _user32.EnumWindows(proto(_cb), 0)
    return found


def foreground_hwnd() -> int:
    return int(_user32.GetForegroundWindow() or 0) if _user32 is not None else 0


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    if _user32 is None or not _user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return (0, 0, 0, 0)
    return (r.left, r.top, r.right, r.bottom)


def chrome_path() -> str | None:
    """chrome.exe from the App Paths registry key, then the usual install folders."""
    try:
        import winreg

        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe") as k:
                    path = winreg.QueryValue(k, None)
                    if path and os.path.exists(path):
                        return path
            except OSError:
                continue
    except Exception:
        pass
    for base in (os.getenv("PROGRAMFILES"), os.getenv("PROGRAMFILES(X86)"), os.getenv("LOCALAPPDATA")):
        if base:
            path = os.path.join(base, "Google", "Chrome", "Application", "chrome.exe")
            if os.path.exists(path):
                return path
    return None


class _UIAThread:
    def __enter__(self) -> "_UIAThread":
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


# ---------------------------------------------------------------------- Desktop
class Desktop:
    def __init__(self, sleep: Callable[[float], None] = time.sleep) -> None:
        self._sleep = sleep

    # ------------------------------------------------------------ windows
    def find_window(self, spec: AppSpec) -> int | None:
        for hwnd in top_level_windows():
            exe = window_exe(hwnd)
            if spec.exes and exe in spec.exes:
                return hwnd
            # UWP apps (Calculator, Settings) live in ApplicationFrameHost; Explorer in explorer.exe.
            if spec.titles and exe in ("applicationframehost.exe", "explorer.exe"):
                title = window_title(hwnd).lower()
                if any(t.lower() in title for t in spec.titles):
                    return hwnd
        return None

    def find_window_titled(self, text: str) -> int | None:
        """The open window best matching ``text``: an app name ("chrome") or part of a title."""
        want = " ".join((text or "").lower().split())
        if not want:
            return None
        spec = resolve_app(want)
        if spec is not None:
            hwnd = self.find_window(spec)
            if hwnd:
                return hwnd
        windows = [(h, window_title(h).lower()) for h in top_level_windows()]
        windows = [(h, t) for h, t in windows if t and "inzwi" not in t and t != "program manager"]
        for test in (lambda t: t.startswith(want), lambda t: want in t,
                     lambda t: all(w in t for w in want.split())):
            hit = next((h for h, t in windows if test(t)), None)
            if hit:
                return hit
        return None

    def focus(self, hwnd: int, timeout: float = 2.0) -> bool:
        """Restore + bring to front, getting past Windows' foreground lock with an empty mouse
        input (not the old Alt tap: in Windows 11 apps an Alt tap shows the menu key tips, which then
        swallowed the first letters typed), then verify."""
        if not hwnd or _user32 is None:
            return False
        try:
            if _user32.IsIconic(hwnd):
                _user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            if foreground_hwnd() == hwnd:
                return True
            _nudge_input()  # counts as user input, so SetForegroundWindow is allowed
            _user32.SetForegroundWindow(hwnd)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if foreground_hwnd() == hwnd:
                    return True
                self._sleep(0.05)
                _user32.SetForegroundWindow(hwnd)
            if auto is not None:
                with _UIAThread():
                    auto.ControlFromHandle(hwnd).SetActive()
            return foreground_hwnd() == hwnd
        except Exception as exc:
            log.warning("focus failed: %s", exc)
            return False

    def launch_or_focus(self, name: str, timeout: float = 12.0) -> int | None:
        spec = resolve_app(name)
        if spec is None:
            log.info("app %r is not on the allowlist", name)
            return None
        hwnd = self.find_window(spec)
        if hwnd:
            self.focus(hwnd)
            log.info("[desktop] focused %s (%s)", spec.key, window_title(hwnd))
            return hwnd
        try:
            target = chrome_path() if spec.key == "chrome" else None
            if target:
                subprocess.Popen([target], close_fds=True)
            else:
                os.startfile(spec.launch)  # type: ignore[attr-defined]  # allowlisted
        except Exception as exc:
            log.warning("launch %s failed: %s", spec.key, exc)
            return None
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self._sleep(0.25)
            hwnd = self.find_window(spec)
            if hwnd:
                self._sleep(0.6)  # let the first paint / accessibility tree settle
                self.focus(hwnd)
                log.info("[desktop] launched %s (%s)", spec.key, window_title(hwnd))
                return hwnd
        log.warning("launched %s but no window appeared", spec.key)
        return None

    def wait_for_title_change(self, hwnd: int, old_title: str, timeout: float = 10.0,
                              settle: float = 0.8) -> str:
        deadline = time.monotonic() + timeout
        title = window_title(hwnd)
        while time.monotonic() < deadline:
            title = window_title(hwnd)
            if title and title != old_title and "loading" not in title.lower():
                break
            self._sleep(0.15)
        self._sleep(settle)
        return window_title(hwnd) or title

    # ------------------------------------------------------------ page-load detection
    def is_browser(self, hwnd: int | None) -> bool:
        return bool(hwnd) and window_exe(hwnd) in BROWSER_EXES

    def reload_button_name(self, hwnd: int | None) -> str | None:
        """Name of the browser's Reload/Stop button right now (None if not a browser).
        Sample it BEFORE navigating: that is the idle name in the user's UI language."""
        if auto is None or not self.is_browser(hwnd):
            return None
        try:
            with _UIAThread():
                btn = auto.ControlFromHandle(hwnd).ButtonControl(searchDepth=14, ClassName=RELOAD_CLASS)
                return btn.Name if btn.Exists(0.5, 0.1) else None
        except Exception:
            return None

    def wait_for_load(self, hwnd: int, idle_name: str | None, start_timeout: float = 1.0,
                      timeout: float = 15.0, settle: float = 0.4) -> bool:
        """After an action that may navigate: wait for loading to start (button leaves its idle
        name) and finish (back to idle). Returns True if a navigation happened."""
        if idle_name is None or auto is None:
            self._sleep(settle)
            return False
        navigated = False
        try:
            with _UIAThread():
                btn = auto.ControlFromHandle(hwnd).ButtonControl(searchDepth=14, ClassName=RELOAD_CLASS)
                start = time.monotonic()
                while time.monotonic() - start < start_timeout:
                    if btn.Name != idle_name:
                        navigated = True
                        break
                    self._sleep(0.05)
                if navigated:
                    deadline = time.monotonic() + timeout
                    while time.monotonic() < deadline and btn.Name != idle_name:
                        self._sleep(0.1)
        except Exception as exc:
            log.debug("wait_for_load: %s", exc)
        self._sleep(settle)
        return navigated

    # ------------------------------------------------------------ browser
    def open_url(self, url: str, timeout: float = 12.0) -> int | None:
        """Navigate Chrome to url via the Omnibox (UIA). Returns the Chrome hwnd or None."""
        spec = APPS["chrome"]
        hwnd = self.find_window(spec)
        if not hwnd:
            path = chrome_path()
            if not path:
                log.warning("Chrome not installed")
                return None
            subprocess.Popen([path, url], close_fds=True)
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline and not hwnd:
                self._sleep(0.25)
                hwnd = self.find_window(spec)
            if hwnd:
                self.wait_for_title_change(hwnd, "", timeout=timeout)
                self.focus(hwnd)
            return hwnd

        old_title = window_title(hwnd)
        idle = self.reload_button_name(hwnd)
        if self.focus(hwnd) and self._type_in_omnibox(hwnd, url):
            if idle is not None:
                self.wait_for_load(hwnd, idle, start_timeout=3.0, timeout=timeout)
            else:
                self.wait_for_title_change(hwnd, old_title, timeout=timeout)
            log.info("[desktop] omnibox -> %s (%s)", url, window_title(hwnd))
            return hwnd
        log.info("[desktop] omnibox unavailable; opening %s via chrome.exe", url)
        path = chrome_path()
        if path:
            subprocess.Popen([path, url], close_fds=True)
            self.wait_for_title_change(hwnd, old_title, timeout=timeout)
            self.focus(hwnd)
        return hwnd

    def _type_in_omnibox(self, hwnd: int, text: str) -> bool:
        if auto is None:
            return False
        try:
            with _UIAThread():
                window = auto.ControlFromHandle(hwnd)
                omni = window.EditControl(searchDepth=16, ClassName=OMNIBOX_CLASS)
                if not omni.Exists(2, 0.1):
                    return False
                omni.SetFocus()
                if foreground_hwnd() != hwnd:
                    return False
                try:
                    omni.GetValuePattern().SetValue(text)
                except Exception:
                    omni.SendKeys("{Ctrl}a", waitTime=0.05)
                    omni.SendKeys(_escape_keys(text), interval=0.005, waitTime=0.05)
                if foreground_hwnd() != hwnd:  # never type Enter into another app
                    return False
                omni.SendKeys("{Enter}", waitTime=0.1)
                return True
        except Exception as exc:
            log.warning("omnibox typing failed: %s", exc)
            return False

    # ------------------------------------------------------------ keys / pixels
    def press_key(self, key: str, hwnd: int | None = None, control: Any | None = None) -> bool:
        code = key_code(key)
        if code is None or auto is None:
            return False
        try:
            with _UIAThread():
                if hwnd:
                    self.focus(hwnd)
                if control is not None:
                    control.SendKeys(code, waitTime=0.1)
                else:
                    auto.SendKeys(code, waitTime=0.1)
            return True
        except Exception as exc:
            log.warning("press_key %s failed: %s", key, exc)
            return False

    def hotkey(self, name: str, hwnd: int | None = None) -> bool:
        """A named keyboard shortcut ("copy", "undo", "new_tab", ...) in the target window."""
        combo = HOTKEYS.get((name or "").lower())
        if combo is None or auto is None:
            return False
        try:
            with _UIAThread():
                if hwnd:
                    self.focus(hwnd)
                auto.SendKeys(combo, waitTime=0.1)
            return True
        except Exception as exc:
            log.warning("hotkey %s failed: %s", name, exc)
            return False

    def focus_control(self, control: Any) -> bool:
        """Move keyboard focus to an accessibility element (NVDA-style navigation lands on it)."""
        if control is None:
            return False
        try:
            with _UIAThread():
                control.SetFocus()
            return True
        except Exception as exc:
            log.debug("focus_control failed: %s", exc)
            return False

    def show_control(self, control: Any) -> bool:
        """Bring an element into view (headings and other text can't usually take focus): scroll it
        into view, then focus it if it accepts focus. True if either worked."""
        if control is None:
            return False
        shown = False
        try:
            with _UIAThread():
                pattern = control.GetScrollItemPattern() if hasattr(control, "GetScrollItemPattern") else None
                if pattern is not None:
                    pattern.ScrollIntoView()
                    shown = True
        except Exception as exc:
            log.debug("scroll into view failed: %s", exc)
        return self.focus_control(control) or shown

    def screenshot(self, hwnd: int | None, max_width: int = 1600) -> bytes:
        """PNG of the window (or the whole screen when hwnd is falsy). b'' on failure."""
        try:
            from PIL import ImageGrab

            bbox = None
            if hwnd:
                left, top, right, bottom = window_rect(hwnd)
                if right - left > 50 and bottom - top > 50:
                    bbox = (max(left, 0), max(top, 0), right, bottom)
            img = ImageGrab.grab(bbox=bbox, all_screens=True)
            if img.width > max_width:
                img = img.resize((max_width, int(img.height * max_width / img.width)))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="PNG", optimize=True)
            return buf.getvalue()
        except Exception as exc:
            log.warning("screenshot failed: %s", exc)
            return b""


def _escape_keys(text: str) -> str:
    return text.replace("{", "{{}").replace("}", "{}}")
