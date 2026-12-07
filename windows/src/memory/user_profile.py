"""User profile: facts the user asked Inzwi to remember, kept on this PC across restarts.

Examples: "My name is Tino", "Mom's email is ...", "I prefer short answers", "My assignments are in
Documents\\NUST". The brain gets every fact on every request and may only add one when the user
asked it to remember something or said yes to its offer ("Should I remember that ...?"); it may
remove facts when the user says "forget ...".

Location: %APPDATA%\\Inzwi\\profile.json (override with INZWI_PROFILE_PATH, used by tests).
Never raises: a missing or corrupt file gives an empty profile.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path

log = logging.getLogger("inzwi.profile")

MAX_FACTS = 60
MAX_FACT_CHARS = 200
_SENSITIVE = re.compile(r"\b(?:password|passcode|pin|cvv|cvc|otp|secret|card number|ecocash pin)\b", re.I)


def default_path() -> Path:
    override = os.getenv("INZWI_PROFILE_PATH")
    if override:
        return Path(override)
    base = os.getenv("APPDATA") or str(Path.home())
    return Path(base) / "Inzwi" / "profile.json"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s@.'-]", " ", (text or "").lower())).strip(" .'-")


class UserProfile:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_path()
        self._lock = threading.Lock()
        self.facts: list[str] = self._load()

    def _load(self) -> list[str]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            facts = data.get("facts", []) if isinstance(data, dict) else []
            return [str(f)[:MAX_FACT_CHARS] for f in facts if str(f).strip()][:MAX_FACTS]
        except FileNotFoundError:
            return []
        except Exception as exc:
            log.warning("profile unreadable (%s); starting empty", exc)
            return []

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"facts": self.facts}, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)
        except Exception as exc:
            log.warning("could not save profile: %s", exc)

    # ------------------------------------------------------------------ edits
    def remember(self, fact: str) -> bool:
        """Add a fact (deduplicated). Refuses secrets. Returns True if stored."""
        fact = " ".join((fact or "").split())[:MAX_FACT_CHARS]
        if not fact or _SENSITIVE.search(fact):
            return False
        key = _norm(fact)
        with self._lock:
            if any(_norm(f) == key for f in self.facts):
                return False
            self.facts.append(fact)
            self.facts = self.facts[-MAX_FACTS:]
            self._save()
        log.info("[profile] remembered: %s", fact)
        return True

    def forget(self, query: str) -> list[str]:
        """Remove facts matching ``query`` ("everything"/"all" clears the profile). Returns removed facts."""
        q = _norm(query)
        if not q:
            return []
        with self._lock:
            if q in ("everything", "all", "all of it", "everything about me"):
                removed, self.facts = self.facts, []
            else:
                words = [w for w in q.split() if len(w) > 2] or q.split()
                removed = [f for f in self.facts if q in _norm(f)
                           or all(w in _norm(f) for w in words)]
                self.facts = [f for f in self.facts if f not in removed]
            if removed:
                self._save()
        if removed:
            log.info("[profile] forgot %d fact(s)", len(removed))
        return removed

    def as_list(self) -> list[str]:
        with self._lock:
            return list(self.facts)
