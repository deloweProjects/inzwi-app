"""Files offline: the user's folders, finding, listing and opening files."""

from __future__ import annotations

import ctypes
import logging
import os
import re
import time
from pathlib import Path

log = logging.getLogger("inzwi.control.files")

KNOWN_FOLDERS = {"Documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
                 "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
                 "Desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}"}
SEARCH_FOLDERS = ("Documents", "Desktop", "Downloads")


def known_folder(name: str) -> Path:
    """Real location of Documents / Downloads / Desktop (follows OneDrive redirection)."""
    if os.name == "nt":
        try:
            class GUID(ctypes.Structure):
                _fields_ = [("d1", ctypes.c_ulong), ("d2", ctypes.c_ushort), ("d3", ctypes.c_ushort),
                            ("d4", ctypes.c_ubyte * 8)]

            guid = GUID()
            ctypes.oledll.ole32.CLSIDFromString(KNOWN_FOLDERS[name], ctypes.byref(guid))
            out = ctypes.c_wchar_p()
            ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out))
            path = Path(out.value)
            ctypes.windll.ole32.CoTaskMemFree(out)
            if path.exists():
                return path
        except Exception as exc:
            log.debug("known folder %s: %s", name, exc)
    return Path.home() / name


def find_files(name: str, roots: list[Path] | None = None, limit: int = 5, budget_s: float = 3.0) -> list[Path]:
    """Files whose name contains every word of ``name`` under ``roots`` (default: Documents, Desktop,
    Downloads), newest first, time-boxed.

    Word-wise, so "electronics practical report" finds "Electronics_Practical_Report.docx" and
    "EEE3112 Electronics Practical - Report.docx", not only an exact "electronics practical report"."""
    needle = name.lower().strip().strip("'\"")
    words = [w for w in re.split(r"[\s_-]+", needle) if w]
    if not words:
        return []
    roots = roots or [known_folder(n) for n in SEARCH_FOLDERS]
    found: list[tuple[float, Path]] = []
    deadline = time.monotonic() + budget_s
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not d.startswith((".", "$")) and d not in ("node_modules", "AppData")]
            for f in filenames:
                fl = f.lower()
                if all(w in fl for w in words):
                    p = Path(dirpath) / f
                    try:
                        found.append((p.stat().st_mtime, p))
                    except OSError:
                        pass
            if time.monotonic() > deadline:
                break
    return [p for _m, p in sorted(found, reverse=True)[:limit]]


def list_folder(path: Path, limit: int = 6) -> list[Path]:
    """Folders first, then the newest files."""
    try:
        entries = [p for p in path.iterdir() if not p.name.startswith((".", "~$")) and p.name != "desktop.ini"]
    except OSError:
        return []
    entries.sort(key=lambda p: (not p.is_dir(), -_mtime(p)))
    return entries[:limit] if limit else entries


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def open_path(path: Path) -> None:
    """Open a file or folder with its default app."""
    os.startfile(str(path))  # type: ignore[attr-defined]
