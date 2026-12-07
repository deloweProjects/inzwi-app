"""memory: reminders that survive a restart (and the notepad that uses them)."""

from __future__ import annotations

from src.brain import notepad as notes
from src.brain.notepad import SessionNotepad
from src.memory.reminders import ReminderStore


def test_reminder_store_round_trip_and_bad_files(tmp_path) -> None:
    store = ReminderStore(tmp_path / "r.json")
    assert store.load_open() == []
    store.save_open([{"text": "email my lecturer", "status": "pending", "note": ""}])
    assert ReminderStore(tmp_path / "r.json").load_open() == [{"text": "email my lecturer", "status": "pending",
                                                              "note": ""}]
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    assert ReminderStore(tmp_path / "bad.json").load_open() == []


def test_only_open_reminders_are_saved_and_restored(tmp_path) -> None:
    store = ReminderStore(tmp_path / "r.json")
    pad = SessionNotepad(store=store)
    a = pad.add("email my lecturer", kind="reminder")
    b = pad.add("buy airtime", kind="reminder")
    pad.add("click apply")  # an ordinary task: not kept across restarts
    pad.done(b)
    later = SessionNotepad(store=store)
    assert [(t.text, t.kind, t.status) for t in later.tasks] == [("email my lecturer", "reminder", notes.PENDING)]
    assert later.restored == later.tasks and a.text == "email my lecturer"
