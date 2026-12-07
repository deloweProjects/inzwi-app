"""Reminders that survive a restart.

"Remind me to email my lecturer" goes on the session notepad (brain); the open reminders are saved
here so Inzwi can bring them up next time it starts.

Location: %APPDATA%\\Inzwi\\reminders.json (override with INZWI_REMINDERS_PATH, used by tests).
Never raises: a missing or corrupt file means no reminders.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

log = logging.getLogger("inzwi.reminders")

MAX_REMINDERS = 30
MAX_CHARS = 200


def default_path() -> Path:
    override = os.getenv("INZWI_REMINDERS_PATH")
    if override:
        return Path(override)
    base = os.getenv("APPDATA") or str(Path.home())
    return Path(base) / "Inzwi" / "reminders.json"


class ReminderStore:
    """``save_open(items)`` / ``load_open()``: items are {"text", "status", "note"} dicts."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else default_path()
        self._lock = threading.Lock()

    def load_open(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        items = data.get("reminders", []) if isinstance(data, dict) else []
        out = []
        for item in items[:MAX_REMINDERS]:
            if isinstance(item, dict) and str(item.get("text") or "").strip():
                out.append({"text": str(item["text"])[:MAX_CHARS], "status": str(item.get("status") or "pending"),
                            "note": str(item.get("note") or "")[:MAX_CHARS]})
        return out

    def save_open(self, items: list[dict]) -> None:
        payload = {"reminders": [{"text": str(i.get("text", ""))[:MAX_CHARS], "status": i.get("status", "pending"),
                                  "note": str(i.get("note", ""))[:MAX_CHARS]} for i in items[:MAX_REMINDERS]]}
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
                os.replace(tmp, self.path)
            except OSError as exc:
                log.warning("could not save reminders: %s", exc)
