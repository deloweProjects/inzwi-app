"""Persistent user settings (language, microphone, setup and the Inzwi account), saved as JSON per Windows user.

Location: %APPDATA%\\Inzwi\\settings.json (override with INZWI_SETTINGS_PATH, used by tests).
Never raises: a missing or corrupt file just gives defaults.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import asdict, dataclass
from pathlib import Path

from src.core.contracts import LanguageMode

log = logging.getLogger("inzwi.settings")


def default_path() -> Path:
    override = os.getenv("INZWI_SETTINGS_PATH")
    if override:
        return Path(override)
    base = os.getenv("APPDATA") or str(Path.home())
    return Path(base) / "Inzwi" / "settings.json"


@dataclass
class Settings:
    language: str = LanguageMode.EN.value
    mic_name: str | None = None  # None = system default input
    # First-run setup and AI credit (docs: android/docs/ACCOUNTS.md, same design on both apps).
    setup_done: bool = False
    key_source: str = ""        # "account" (Inzwi account), "own" (a key pasted in App Settings), "" (none, or .env)
    account_url: str = ""       # the Inzwi account server; "" = INZWI_ACCOUNT_URL
    api_key: str = ""           # the account token, or a key pasted in App Settings ("" = use .env)
    api_base_url: str = ""      # the address that key goes to (the account server's /v1, or CAIMEx)
    phone: str = ""             # the account's number, 2637XXXXXXXX
    device_id: str = ""         # random id for this computer, sent at sign-up

    @property
    def language_mode(self) -> LanguageMode:
        try:
            return LanguageMode(self.language)
        except ValueError:  # e.g. an old "auto" value
            return LanguageMode.EN


class SettingsStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_path()
        self._lock = threading.Lock()
        self.settings = self.load()

    def load(self) -> Settings:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            s = Settings(language=str(data.get("language", "en")), mic_name=data.get("mic_name"))
            for name in ("key_source", "account_url", "api_key", "api_base_url", "phone", "device_id"):
                setattr(s, name, str(data.get(name) or ""))
            # Older settings files (from before setup existed) belong to people already using Inzwi.
            s.setup_done = bool(data.get("setup_done", True))
            s.language = s.language_mode.value  # normalise (drops legacy "auto")
            return s
        except FileNotFoundError:
            return Settings()
        except Exception as exc:
            log.warning("settings unreadable (%s); using defaults", exc)
            return Settings()

    def save(self) -> None:
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(asdict(self.settings), indent=2), encoding="utf-8")
                os.replace(tmp, self.path)
            except Exception as exc:
                log.warning("could not save settings: %s", exc)

    def update(self, **changes: object) -> None:
        for key, value in changes.items():
            setattr(self.settings, key, value)
        self.save()
