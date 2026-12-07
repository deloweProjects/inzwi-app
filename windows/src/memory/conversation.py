"""Conversation memory: what was said and done in this session, so follow-ups work.

Every finished request becomes one ``Turn`` (always in English, because the brain thinks in English:
Shona/Ndebele are translated at the edges by ``src.speech.online.translate``). The brain receives the last
``max_turns`` turns verbatim plus a running ``summary`` of everything older, so "open it",
"read that again" or "no, the second one" resolve against what just happened.

Older turns are folded into the summary by an injectable ``summarizer(previous_summary, old_turns_text)``
(main.py uses the CAIMEx fast model). If it fails or is absent, a plain truncated digest is used,
so memory never blocks or raises.

Only text that was already spoken or shown is stored; agent step lines are written by
``agent.describe_step`` which never contains sensitive field contents.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

log = logging.getLogger("inzwi.memory")

MAX_TURNS = 10
MAX_SUMMARY_CHARS = 1200
MAX_FIELD_CHARS = 400

Summarizer = Callable[[str, str], str]


@dataclass
class Turn:
    user: str
    reply: str
    actions: list[str] = field(default_factory=list)
    window: str = ""
    at: float = field(default_factory=time.time)

    def as_dict(self) -> dict:
        out: dict = {"user": self.user[:MAX_FIELD_CHARS], "inzwi": self.reply[:MAX_FIELD_CHARS]}
        if self.actions:
            out["did"] = [a[:160] for a in self.actions[-6:]]
        if self.window:
            out["window"] = self.window[:120]
        return out

    def as_line(self) -> str:
        did = f" [did: {'; '.join(self.actions[-3:])}]" if self.actions else ""
        return f"User: {self.user} | Inzwi: {self.reply}{did}"


class ConversationMemory:
    def __init__(self, max_turns: int = MAX_TURNS, summarizer: Summarizer | None = None) -> None:
        self.max_turns = max_turns
        self.summarizer = summarizer
        self.summary = ""
        self.turns: list[Turn] = []
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ write
    def add(self, user: str, reply: str, actions: list[str] | None = None, window: str = "") -> None:
        user, reply = (user or "").strip(), (reply or "").strip()
        if not user and not reply:
            return
        with self._lock:
            self.turns.append(Turn(user, reply, list(actions or []), window or ""))
            overflow = self.turns[: max(0, len(self.turns) - self.max_turns)]
            self.turns = self.turns[len(overflow):]
            previous = self.summary
        if overflow:
            self._fold(previous, overflow)

    def _fold(self, previous: str, old: list[Turn]) -> None:
        text = "\n".join(t.as_line() for t in old)
        new = ""
        if self.summarizer is not None:
            try:
                new = (self.summarizer(previous, text) or "").strip()
            except Exception as exc:
                log.debug("summarizer failed: %s", exc)
        if not new:
            new = (previous + "\n" + text).strip()
        with self._lock:
            self.summary = new[-MAX_SUMMARY_CHARS:]

    def clear(self) -> None:
        with self._lock:
            self.turns, self.summary = [], ""

    # ------------------------------------------------------------------ read
    @property
    def last_reply(self) -> str:
        with self._lock:
            return self.turns[-1].reply if self.turns else ""

    @property
    def last_user(self) -> str:
        with self._lock:
            return self.turns[-1].user if self.turns else ""

    def context(self) -> dict:
        """JSON-ready block for the brain; {} when nothing has happened yet."""
        with self._lock:
            out: dict = {}
            if self.summary:
                out["earlier_summary"] = self.summary
            if self.turns:
                out["recent_turns"] = [t.as_dict() for t in self.turns]
            return out

    def __len__(self) -> int:
        return len(self.turns)
