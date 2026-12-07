"""Entry point of the installed Inzwi.exe (PyInstaller).

Runs before the app is imported. It points every file the app reads or writes at the right place
for an installed program, then starts src.main.

  <install dir>\\models\\...            speech models (read-only, shipped by the installer)
  %APPDATA%\\Inzwi\\.env                CAIMEx key (written by the installer, editable by the user)
  %LOCALAPPDATA%\\Inzwi\\ack            cached "One moment." phrases (must be writable)
  %LOCALAPPDATA%\\Inzwi\\inzwi.log      log file (the windowed exe has no console)

Settings and the user profile already live in %APPDATA%\\Inzwi (src/core/settings.py, src/memory/user_profile.py).
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent  # running from a checkout


def _data_root(base: Path) -> Path:
    """Folder holding models\\ (and maybe .env): beside the exe (installer layout) or, for the
    dev build in <project>\\exe\\Inzwi\\Inzwi.exe, the project root two levels up."""
    for cand in (base, base.parent, base.parent.parent):
        if (cand / "models" / "kokoro").is_dir():
            return cand
    return base


def _prepare_environment() -> Path:
    base = _data_root(_base_dir())
    models = base / "models"
    os.environ.setdefault("INZWI_STT_DIR", str(models / "stt"))
    os.environ.setdefault("INZWI_TTS_DIR", str(models / "tts"))
    os.environ.setdefault("INZWI_KOKORO_DIR", str(models / "kokoro"))

    local = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "Inzwi"
    local.mkdir(parents=True, exist_ok=True)
    ack = local / "ack"
    ack.mkdir(exist_ok=True)
    os.environ.setdefault("INZWI_ACK_DIR", str(ack))

    # Model downloads are never attempted from the installed app: everything ships with it.
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

    try:
        from dotenv import load_dotenv

        roaming = Path(os.getenv("APPDATA") or Path.home()) / "Inzwi" / ".env"
        for env_file in (roaming, base / ".env"):  # first one found wins (no override)
            if env_file.is_file():
                load_dotenv(env_file, override=False)
    except Exception:
        pass
    return local


def _setup_logging(local: Path) -> None:
    handlers: list[logging.Handler] = [logging.FileHandler(local / "inzwi.log", encoding="utf-8")]
    if sys.stderr is not None:  # console build / running from a terminal
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=os.getenv("INZWI_LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)


def run() -> int:
    local = _prepare_environment()
    _setup_logging(local)
    if sys.stdout is None:  # windowed exe: libraries that print must not crash
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    from src import main as inzwi_main

    return inzwi_main.main()


if __name__ == "__main__":
    sys.exit(run())
