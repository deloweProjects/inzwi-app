"""Session notepad: every task the user gives Inzwi this session, written down and ticked off.

The user is blind, so they can't glance at a to-do list. Inzwi keeps one for them:
- each request becomes a task, and a request with several steps in sequence ("open Gmail, then read
  my first email") becomes one task per step, run one after the other and checked off one by one;
- "remind me to ..." / "write down ..." adds a task without doing it yet;
- a task is only marked done when the action verifiably succeeded (AgentOutcome.succeeded); a failed,
  cancelled or Safety-Lock-held task stays open and Inzwi brings it up again;
- "what's on my list?" reads it back; the open tasks go into the brain's context so it can mention them.

Kept in memory for this session only (nothing written to disk).
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any
from dataclasses import dataclass, field

PENDING, DOING, WAITING, DONE, FAILED, CANCELLED = "pending", "doing", "waiting", "done", "failed", "cancelled"
OPEN_STATES = (PENDING, DOING, WAITING, FAILED)

STATUS_WORDS = {
    PENDING: "not started", DOING: "in progress", WAITING: "waiting for your confirmation",
    DONE: "done", FAILED: "didn't work", CANCELLED: "cancelled",
}


@dataclass
class Task:
    id: int
    text: str
    status: str = PENDING
    note: str = ""
    kind: str = "request"  # "request" (one thing asked) | "step" (part of "X, then Y") | "reminder"
    parent: int | None = None  # a step of the brain's own checklist for task ``parent``
    created: float = field(default_factory=time.time)

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATES

    def line(self) -> str:
        """For the brain's context: '2. read my first email [failed: no unread emails]'."""
        return f"{self.id}. {self.text} [{self.status}{': ' + self.note if self.note else ''}]"


class SessionNotepad:
    """Thread-safe list of this session's tasks."""

    def __init__(self, store: Any | None = None) -> None:
        """``store``: memory.ReminderStore (save_open / load_open). Open reminders are saved there
        and come back on the next start."""
        self._lock = threading.Lock()
        self._tasks: list[Task] = []
        self._next_id = 1
        self.store = store
        self.restored: list[Task] = []
        if store is not None:
            try:
                saved = store.load_open()
            except Exception:
                saved = []
            for item in saved:
                status = item.get("status") if item.get("status") in (PENDING, FAILED) else PENDING
                self.restored.append(self.add(item["text"], status=status, kind="reminder", save=False))

    def _save(self) -> None:
        if self.store is None:
            return
        items = [{"text": t.text, "status": t.status, "note": t.note}
                 for t in self.tasks if t.kind == "reminder" and t.is_open]
        try:
            self.store.save_open(items)
        except Exception:
            pass

    # ----------------------------------------------------------------- writing
    def add(self, text: str, status: str = PENDING, kind: str = "request", parent: int | None = None,
            save: bool = True) -> Task:
        with self._lock:
            task = Task(self._next_id, _tidy(text), status, kind=kind, parent=parent)
            self._next_id += 1
            self._tasks.append(task)
        if save and kind == "reminder":
            self._save()
        return task

    def add_many(self, texts: list[str], kind: str = "request") -> list[Task]:
        return [self.add(t, kind=kind) for t in texts if t.strip()]

    def _set(self, task: Task | None, status: str, note: str = "") -> None:
        if task is None:
            return
        with self._lock:
            task.status, task.note = status, _tidy(note)[:160]
        if task.kind == "reminder":
            self._save()

    def start(self, task: Task | None) -> None:
        self._set(task, DOING)

    def done(self, task: Task | None, note: str = "") -> None:
        self._set(task, DONE, note)

    def failed(self, task: Task | None, note: str = "") -> None:
        self._set(task, FAILED, note)

    def waiting(self, task: Task | None, note: str = "") -> None:
        self._set(task, WAITING, note)

    def cancel(self, task: Task | None) -> None:
        self._set(task, CANCELLED)

    def reopen(self, task: Task | None, note: str = "") -> None:
        """Back to pending (e.g. interrupted by the user talking over it)."""
        self._set(task, PENDING, note)

    def remove(self, task: Task | None) -> None:
        with self._lock:
            self._tasks = [t for t in self._tasks if t is not task]
        self._save()

    def clear(self) -> int:
        with self._lock:
            n = len(self._tasks)
            self._tasks.clear()
        self._save()
        return n

    # ----------------------------------------------------------------- the brain's checklist
    def sync_checklist(self, parent: Task | None, items: list[dict] | None) -> list[Task]:
        """The brain's own list of the parts of ``parent`` ({"task", "done"} dicts, sent with each
        step): parts become step tasks under ``parent``, ticked off as the brain reports them done."""
        if parent is None or not items or len(items) < 2:
            return self.children(parent)
        kids = {_key(t.text): t for t in self.children(parent)}
        for item in items[:8]:
            text = _tidy(str(item.get("task") or ""))
            if not text:
                continue
            task = kids.get(_key(text)) or self.add(text, kind="step", parent=parent.id)
            kids[_key(text)] = task
            if item.get("done") and task.status != DONE:
                self.done(task)
        doing = next((t for t in self.children(parent) if t.is_open), None)
        if doing is not None and doing.status == PENDING:
            self.start(doing)  # the part the brain is on now
        return self.children(parent)

    def children(self, parent: Task | None) -> list[Task]:
        return [t for t in self.tasks if parent is not None and t.parent == parent.id]

    def settle_children(self, parent: Task | None, ok: bool) -> None:
        """The parent task is finished: verified done -> every part done; failed -> parts the brain
        never ticked off are marked as not finished (they stay open)."""
        for t in self.children(parent):
            if not t.is_open:
                continue
            if ok:
                self.done(t)
            else:
                self.failed(t, "not finished")

    # ----------------------------------------------------------------- reading
    @property
    def tasks(self) -> list[Task]:
        with self._lock:
            return list(self._tasks)

    def open_tasks(self) -> list[Task]:
        return [t for t in self.tasks if t.is_open]

    def next_pending(self) -> Task | None:
        return next((t for t in self.tasks if t.status == PENDING), None)

    def find(self, task_id: int) -> Task | None:
        return next((t for t in self.tasks if t.id == task_id), None)

    def as_context(self, exclude: Task | None = None) -> list[str]:
        """Task lines for the brain (latest 12), or [] when there's nothing besides ``exclude``."""
        lines = [t.line() for t in self.tasks if t is not exclude]
        return lines[-12:]

    def spoken_summary(self) -> str:
        """'What's on my list?' answered aloud, open tasks first."""
        tasks = self.tasks
        if not tasks:
            return "Your list is empty. Tell me what you'd like to do and I'll write it down."
        open_ = [t for t in tasks if t.is_open]
        done = [t for t in tasks if t.status == DONE]
        parts: list[str] = []
        if open_:
            items = "; ".join(f"{t.text}, {STATUS_WORDS[t.status]}" for t in open_[:5])
            parts.append(f"{_count(len(open_), 'thing')} still open: {items}.")
        else:
            parts.append("Everything on your list is done.")
        if done:
            parts.append(f"Done so far: {'; '.join(t.text for t in done[-4:])}.")
        if open_:
            parts.append(f"Shall I do {open_[0].text} now?")
        return " ".join(parts)


# --------------------------------------------------------------------------- splitting requests
# Only explicit sequence words split a request ("and" alone doesn't: "salt and pepper").
_SEQUENCE_RE = re.compile(
    r"\s*(?:,\s*|\s)(?:and\s+then|then|after\s+that|afterwards|and\s+also)\s*,?\s+|\s*;\s*|"
    r"\.\s+(?=(?:then|also|after\s+that|next)\b)",
    re.IGNORECASE,
)
_LEAD_RE = re.compile(r"^(?:then|also|after\s+that|next)\s*,?\s+", re.IGNORECASE)
# Dictated text (an email body, a message, something to type) may contain "then" itself: never split.
_DICTATION_RE = re.compile(
    r"\b(?:e-?mail|send|message|text|type|write|writing|saying|say\s+that|tell\s+\w+\s+that|reply|"
    r"tumira|thumela|nyora|bhala)\b",
    re.IGNORECASE,
)
MAX_SPLIT = 5


def split_tasks(request: str) -> list[str]:
    """'open Gmail, then read my first email' -> ['open Gmail', 'read my first email'].
    Returns [request] when it isn't a clear sequence."""
    text = (request or "").strip()
    if not text or _DICTATION_RE.search(text):
        return [text] if text else []
    parts = [_LEAD_RE.sub("", p).strip(" ,.") for p in _SEQUENCE_RE.split(text)]
    parts = [p for p in parts if p]
    if len(parts) < 2 or len(parts) > MAX_SPLIT or any(len(p.split()) < 2 for p in parts):
        return [text]
    return parts


# --------------------------------------------------------------------------- notepad voice commands
_LIST_RE = re.compile(
    r"^(?:what(?:'s| is| are)?\s+(?:on\s+)?(?:my|the)\s+(?:list|tasks?|notes?|to-?do(?:\s+list)?)|"
    r"(?:read|tell me)\s+(?:me\s+)?(?:my|the)\s+(?:list|tasks?|notes?|notepad|to-?do(?:\s+list)?)|"
    r"what(?:'s| is)\s+left(?:\s+to\s+do)?|what\s+have\s+you\s+done(?:\s+so\s+far)?|"
    r"what\s+(?:else\s+)?(?:do\s+)?(?:i|we)\s+(?:still\s+)?(?:have|need)\s+to\s+do)\b",
    re.IGNORECASE,
)
_ADD_RE = re.compile(
    r"^(?:please\s+)?(?:remind\s+me\s+to|(?:write|note|jot)\s+(?:down|that)\s*:?|"
    r"add\s+(.+?)\s+to\s+(?:my|the)\s+(?:list|tasks|notes|to-?do(?:\s+list)?)$|"
    r"put\s+(.+?)\s+on\s+(?:my|the)\s+list$)\s*(.*)$",
    re.IGNORECASE,
)
_CLEAR_RE = re.compile(r"^(?:clear|empty|wipe|delete)\s+(?:my|the)\s+(?:list|tasks|notes|notepad|to-?do(?:\s+list)?)\b",
                       re.IGNORECASE)
_NEXT_RE = re.compile(
    r"^(?:(?:ok(?:ay)?|yes|alright|sure)[,\s]+)?(?:do|start|run)\s+(?:the\s+)?(?:next|first)\s+(?:one|task|thing)|"
    r"^(?:carry\s+on|continue|keep\s+going)(?:\s+with\s+(?:the|my)\s+(?:list|tasks))?\b",
    re.IGNORECASE,
)


@dataclass
class NoteCommand:
    kind: str  # "list" | "add" | "clear" | "next"
    text: str = ""


def match_note_command(text: str) -> NoteCommand | None:
    t = (text or "").strip().rstrip(".?!")
    if _LIST_RE.match(t):
        return NoteCommand("list")
    if _CLEAR_RE.match(t):
        return NoteCommand("clear")
    if _NEXT_RE.match(t):
        return NoteCommand("next")
    m = _ADD_RE.match(t)
    if m:
        item = (m.group(1) or m.group(2) or m.group(3) or "").strip(" ,.:")
        if item:
            return NoteCommand("add", item)
    return None


def _key(text: str) -> str:
    return re.sub(r"[^\w]+", " ", (text or "").lower()).strip()


def _tidy(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).rstrip(".")


def _count(n: int, noun: str) -> str:
    words = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five"}
    return f"{words.get(n, str(n))} {noun}{'' if n == 1 else 's'}"
