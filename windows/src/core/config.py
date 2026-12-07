"""Load the project's .env once, before any module reads its settings.

Several modules read settings at import time (e.g. ``INZWI_SPEAK_LANGUAGE`` in main.py,
``CAIMEX_PLAN_MAX_TOKENS`` in caimex_client.py). Before this module existed, .env was only loaded
inside ``CaimexClient.__init__``, after those imports, so such settings in .env were silently ignored.
Importing ``src.core.config`` first (main.py and caimex_client.py do) fixes that.

* Always loads ``<project root>/.env`` by absolute path, whatever the working directory.
* ``override=False``: a variable already set in the real environment wins over .env.
* ``INZWI_NO_DOTENV=1`` disables loading (the test suite sets it, so tests never see a real key).
* Never logs or returns secret values.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

log = logging.getLogger("inzwi.config")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = PROJECT_ROOT / ".env"
# Values that mean "no key yet": empty, or the placeholder shipped in .env.example.
_PLACEHOLDER_KEYS = {"", "your-caimex-api-key-here"}

_loaded: Path | None = None


def load_env(path: Path | str | None = None) -> bool:
    """Load ``path`` (default: the project's .env) into os.environ without overriding real
    environment variables. Idempotent. True if a file was loaded (now or earlier)."""
    global _loaded
    if os.getenv("INZWI_NO_DOTENV", "").strip() == "1":
        return False
    target = Path(path) if path is not None else ENV_FILE
    if _loaded == target:
        return True
    if not target.is_file():
        return False
    try:
        from dotenv import load_dotenv
    except ImportError:  # pragma: no cover - python-dotenv is in requirements.txt
        log.warning("python-dotenv is not installed; %s was not loaded", target.name)
        return False
    load_dotenv(target, override=False)
    _loaded = target
    log.debug("loaded settings from %s", target)
    return True


def api_key_configured(key: str | None) -> bool:
    """True if ``key`` looks like a real key (not empty, not the .env.example placeholder).
    Only inspects the value; never logs it."""
    return (key or "").strip() not in _PLACEHOLDER_KEYS


# Load on first import, so `from src import config` at the top of an entry point is enough.
load_env()
