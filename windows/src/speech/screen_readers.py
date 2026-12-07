"""Living alongside a screen reader (plan C3).

Many blind users already run NVDA or Windows Narrator. Two voices talking at once is unusable, so
while Inzwi speaks we ask the screen reader to be quiet:

* NVDA: ``nvdaController_cancelSpeech`` from NVDA's controller client DLL when it can be found
  (INZWI_NVDA_DLL, or next to NVDA), else a Control key tap, which silences NVDA and Narrator.
* Narrator: the Control key tap.

Detection is cheap (process list via Toolhelp32, cached a few seconds) and never raises.
"""

from __future__ import annotations

import ctypes
import logging
import os
import threading
import time
from ctypes import wintypes
from pathlib import Path

log = logging.getLogger("inzwi.screenreader")

READERS = {"nvda.exe": "NVDA", "narrator.exe": "Narrator", "jfw.exe": "JAWS"}
CACHE_S = 5.0
_cache: tuple[float, list[str]] | None = None
_lock = threading.Lock()
_nvda_dll: object | None = None
_nvda_dll_tried = False


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


def process_names() -> set[str]:
    """Lower-case exe names of running processes (empty off Windows or on failure)."""
    if os.name != "nt":
        return set()
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return set()
    names: set[str] = set()
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            names.add(entry.szExeFile.lower())
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return names


def running(force: bool = False) -> list[str]:
    """Names of screen readers running now, e.g. ['NVDA']."""
    global _cache
    now = time.monotonic()
    with _lock:
        if not force and _cache is not None and now - _cache[0] < CACHE_S:
            return list(_cache[1])
    try:
        procs = process_names()
    except Exception as exc:
        log.debug("process list failed: %s", exc)
        procs = set()
    found = [name for exe, name in READERS.items() if exe in procs]
    with _lock:
        _cache = (now, found)
    return found


def _load_nvda_dll() -> object | None:
    global _nvda_dll, _nvda_dll_tried
    if _nvda_dll_tried:
        return _nvda_dll
    _nvda_dll_tried = True
    candidates = [os.getenv("INZWI_NVDA_DLL", "")]
    for base in (os.getenv("ProgramFiles(x86)", ""), os.getenv("ProgramFiles", "")):
        if base:
            candidates += [str(Path(base) / "NVDA" / n) for n in ("nvdaControllerClient64.dll",
                                                                     "nvdaControllerClient.dll")]
    for path in candidates:
        if path and Path(path).exists():
            try:
                dll = ctypes.windll.LoadLibrary(path)
                if dll.nvdaController_testIfRunning() == 0:
                    _nvda_dll = dll
                    return dll
            except Exception as exc:
                log.debug("NVDA controller %s: %s", path, exc)
    return None


def _tap_control() -> None:
    if os.name != "nt":
        return
    vk_control = 0x11
    if ctypes.windll.user32.GetAsyncKeyState(vk_control) & 0x8000:
        return  # the user is holding Control (Ctrl+Space push-to-talk): a key-up would break it
    ctypes.windll.user32.keybd_event(vk_control, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk_control, 0, 2, 0)  # KEYEVENTF_KEYUP


def silence() -> str | None:
    """Stop any screen reader talking right now. Returns how ('nvda-api', 'control-key') or None."""
    readers = running()
    if not readers:
        return None
    try:
        if "NVDA" in readers:
            dll = _load_nvda_dll()
            if dll is not None:
                dll.nvdaController_cancelSpeech()  # type: ignore[attr-defined]
                if readers == ["NVDA"]:
                    return "nvda-api"
        _tap_control()
        return "control-key"
    except Exception as exc:
        log.debug("silencing %s failed: %s", readers, exc)
        return None


def reset_cache() -> None:
    global _cache
    with _lock:
        _cache = None
