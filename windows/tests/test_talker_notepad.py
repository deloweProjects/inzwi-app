"""The brain's talking part (one voice, results not running commentary) and the session notepad."""

from __future__ import annotations

import time

import pytest

from src.brain import notepad as notes
from src.brain.notepad import SessionNotepad, match_note_command, split_tasks
from src.brain.talker import Talker
from src.core.contracts import LanguageMode, RiskLevel
from tests.test_main import FakeVoice, make_app, plan

EN = LanguageMode.EN


# --------------------------------------------------------------------------- splitting
@pytest.mark.parametrize("request_text,parts", [
    ("find the apply button, then click it", ["find the apply button", "click it"]),
    ("open my documents and then find the budget file", ["open my documents", "find the budget file"]),
    ("check the weather in Harare; after that read the news", ["check the weather in Harare", "read the news"]),
    ("look at the page. Then read the first heading", ["look at the page", "read the first heading"]),
])
def test_sequences_split_into_tasks(request_text: str, parts: list[str]) -> None:
    assert split_tasks(request_text) == parts


@pytest.mark.parametrize("request_text", [
    "search for salt and pepper",  # plain "and" is not a sequence
    "go to the next chapter and read it",
    "send an email to Viola saying I'll eat then leave",  # dictated text is never split
    "open chrome then",  # a fragment isn't a task
    "what is the weather",
])
def test_non_sequences_stay_whole(request_text: str) -> None:
    assert split_tasks(request_text) == [request_text]


@pytest.mark.parametrize("said,kind,text", [
    ("What's on my list?", "list", ""),
    ("what is left to do", "list", ""),
    ("read me my tasks", "list", ""),
    ("Remind me to email my lecturer", "add", "email my lecturer"),
    ("write down buy airtime", "add", "buy airtime"),
    ("add check results to my list", "add", "check results"),
    ("clear my list", "clear", ""),
    ("carry on", "next", ""),
    ("do the next task", "next", ""),
])
def test_notepad_voice_commands(said: str, kind: str, text: str) -> None:
    cmd = match_note_command(said)
    assert cmd is not None and cmd.kind == kind and cmd.text == text


def test_ordinary_requests_are_not_notepad_commands() -> None:
    for said in ("open chrome", "what is a flip-flop", "remind me what you said", "continue reading"):
        cmd = match_note_command(said)
        assert cmd is None or cmd.kind != "add", said


def test_notepad_summary_reads_open_tasks_first() -> None:
    pad = SessionNotepad()
    a, b, c = pad.add("open Gmail"), pad.add("read my first email"), pad.add("buy airtime", kind="reminder")
    pad.done(a)
    pad.failed(b, "no unread emails")
    summary = pad.spoken_summary()
    assert summary.startswith("Two things still open: read my first email, didn't work; buy airtime, not started.")
    assert "Done so far: open Gmail." in summary and summary.endswith("Shall I do read my first email now?")
    assert pad.as_context(exclude=c) == ["1. open Gmail [done]", "2. read my first email [failed: no unread emails]"]
    assert SessionNotepad().spoken_summary().startswith("Your list is empty")


# --------------------------------------------------------------------------- talker
class SlowVoice(FakeVoice):
    def __init__(self, seconds: float = 0.3) -> None:
        super().__init__()
        self.seconds = seconds
        self.speaking = False
        self.windows: list[tuple[str, float, float]] = []

    def speak(self, text: str, language_mode: LanguageMode) -> None:
        self.speaking = True
        start = time.monotonic()
        time.sleep(self.seconds)
        self.speaking = False
        self.windows.append((text, start, time.monotonic()))
        super().speak(text, language_mode)


def test_say_returns_at_once_and_speak_waits_for_narration() -> None:
    voice = SlowVoice(0.2)
    talker = Talker(voice, heartbeat_s=60)
    try:
        t0 = time.monotonic()
        talker.say("One moment.")
        assert time.monotonic() - t0 < 0.05  # non-blocking
        talker.speak("I've opened Gmail.")
        assert [t for t, _ in voice.spoken] == ["One moment.", "I've opened Gmail."]
        assert talker.was_said("One moment.") and talker.idle
    finally:
        talker.close()


def test_cancel_drops_queued_lines() -> None:
    voice = SlowVoice(0.2)
    talker = Talker(voice, heartbeat_s=60)
    try:
        for line in ("One.", "Two.", "Three."):
            talker.say(line)
        time.sleep(0.05)
        talker.cancel()  # barge-in while "One." plays
        talker.drain()
        assert [t for t, _ in voice.spoken] == ["One."]
    finally:
        talker.close()


def test_heartbeat_fills_a_long_silence_while_working() -> None:
    voice = SlowVoice(0.01)
    talker = Talker(voice, heartbeat_s=0.3)
    try:
        talker.begin_turn()
        talker.working(True, "opening Gmail")
        time.sleep(0.9)
        talker.working(False)
        lines = [t for t, _ in voice.spoken]
        assert lines and lines[0] == "Still working on opening Gmail."
        n = len(lines)
        time.sleep(0.5)
        assert len(voice.spoken) == n  # not working any more: silent
    finally:
        talker.close()


def test_heartbeat_speaks_the_users_language() -> None:
    """A Shona user heard "Still working on it" in English: the waits follow the reply language."""
    from src.language.waiting import STILL_WORKING

    voice = SlowVoice(0.01)
    talker = Talker(voice, lambda: LanguageMode.SN, heartbeat_s=0.3)
    try:
        talker.begin_turn()
        talker.working(True, "opening Gmail")  # the brain's English task name is not used in Shona
        time.sleep(0.9)
        talker.working(False)
        assert voice.spoken and all(t in STILL_WORKING[LanguageMode.SN] for t, _ in voice.spoken)
        assert all(lang is LanguageMode.SN for _, lang in voice.spoken)
    finally:
        talker.close()


# --------------------------------------------------------------------------- app: Inzwi is the interface
def test_steps_are_done_quietly_and_only_the_result_is_spoken() -> None:
    app, hud, voice, reader, brain = make_app([
        plan("open_url", None, reply="Opening Google.", text="https://www.google.com", done=False),
        plan("speak_only", None, reply="Google is open. What would you like to search for?"),
    ])
    hud.cb["text"]("take me to google")
    assert [t for t, _ in voice.spoken] == ["Google is open. What would you like to search for?"]


def test_quick_launch_says_it_opened_and_asks_what_next() -> None:
    app, hud, voice, *_ = make_app([])
    hud.cb["text"]("open chrome")
    said = voice.spoken[-1][0]
    assert said.startswith("I've opened Google Chrome.") and said.endswith("What would you like to do?")

# --------------------------------------------------------------------------- app: notepad
def test_sequence_runs_task_by_task_and_ticks_each_off() -> None:
    app, hud, voice, reader, brain = make_app([
        plan("speak_only", None, reply="I found the Apply button.", done=True),
        plan("click", "0", reply="Clicking Apply."),
    ])
    app.agent.run = _with_steps(app.agent.run)
    hud.cb["text"]("find the apply button, then click it")
    assert [c[0] for c in brain.calls] == ["find the apply button", "click it"]
    assert [t.status for t in app.notepad.tasks] == [notes.DONE, notes.DONE]
    assert [t for t, _ in voice.spoken] == ["Clicking Apply."]  # middle task quiet, final result spoken


def test_failed_step_stops_the_sequence_and_offers_the_rest() -> None:
    app, hud, voice, reader, brain = make_app([
        plan("click", "9", reply="Clicking Results."),  # no element 9: fails
        plan("speak_only", None, reply="I couldn't find a Results button."),
    ])
    hud.cb["text"]("open the results tab, then read the marks")
    first, second = app.notepad.tasks
    assert first.status == notes.FAILED and second.status == notes.PENDING
    assert voice.spoken[-1][0].endswith("Next on the list was read the marks. Shall I try it anyway?")
    brain.plans += [plan("summarize", None, reply="Your marks are all passes.")]
    app.agent.run = _with_steps(app.agent.run)
    hud.cb["text"]("yes")
    assert brain.calls[-1][0] == "read the marks" and second.status == notes.DONE


def test_reminders_list_and_decline() -> None:
    app, hud, voice, _, brain = make_app([])
    hud.cb["text"]("remind me to email my lecturer")
    assert voice.spoken[-1][0] == "Okay, I've written that down: email my lecturer. Shall I do it now?"
    hud.cb["text"]("not now")
    assert "keep it on your list" in voice.spoken[-1][0] and brain.calls == []
    hud.cb["text"]("what's on my list")
    assert "email my lecturer, not started" in voice.spoken[-1][0]


def test_open_tasks_reach_the_brain_and_are_offered_after_the_next_task() -> None:
    app, hud, voice, _, brain = make_app([plan("click", "0", reply="Clicking Apply.")])
    hud.cb["text"]("remind me to check my results")
    hud.cb["text"]("click apply")  # not an answer to the offer: a new request
    assert brain.contexts[-1]["session_tasks"] == ["1. check my results [pending]"]
    assert voice.spoken[-1][0] == "By the way, check my results is still on your list. Shall I do it now?"
    hud.cb["text"]("click apply")
    assert not voice.spoken[-1][0].startswith("By the way")  # each task is offered once


def test_conversation_is_not_written_down_but_actions_are() -> None:
    app, hud, *_ = make_app([plan("speak_only", None, reply="I'm well, thanks!"), plan("click", "0")])
    hud.cb["text"]("how are you")
    assert app.notepad.tasks == []
    hud.cb["text"]("click apply")
    assert [(t.text, t.status) for t in app.notepad.tasks] == [("click apply", notes.DONE)]


def test_safety_lock_task_waits_then_is_done_or_cancelled() -> None:
    app, hud, voice, reader, _ = make_app([plan("click", "1", risk=RiskLevel.HIGH, reply="This submits it.")])
    hud.cb["text"]("submit the form")
    task = app.notepad.tasks[0]
    assert task.status == notes.WAITING
    hud.cb["text"]("yes")
    assert task.status == notes.DONE and reader.controls["1"].clicks == 1

    app2, hud2, *_ = make_app([plan("click", "1", risk=RiskLevel.HIGH, reply="This submits it.")])
    hud2.cb["text"]("submit the form")
    hud2.cb["text"]("no")
    assert app2.notepad.tasks[0].status == notes.CANCELLED


def test_barge_in_leaves_the_task_on_the_list() -> None:
    app, hud, voice, *_ = make_app([])

    class Interrupted:
        def run(self, goal, language, on_step=None, should_stop=lambda: False, **_kw):
            hud.cb["ptt"][0]()
            from src.brain.online.agent_loop import AgentOutcome
            return AgentOutcome(cancelled=True)

    app.agent = Interrupted()
    hud.cb["text"]("open the timetable")
    task = app.notepad.tasks[0]
    assert task.status == notes.PENDING and task.note == "interrupted"


def _with_steps(run):
    """speak_only outcomes have no steps; mark them as having done something so they count as tasks."""
    def wrapped(*a, **kw):
        outcome = run(*a, **kw)
        if not outcome.steps:
            outcome.steps = ["(looked at the screen)"]
        return outcome
    return wrapped


# --------------------------------------------------------------------------- the brain's checklist (#7)
def test_brain_checklist_becomes_parts_on_the_notepad() -> None:
    p1 = plan("open_url", None, reply="Opening Gmail.", text="https://mail.google.com", done=False)
    p1.tasks = [{"task": "open Gmail", "done": False}, {"task": "read my first email", "done": False}]
    p2 = plan("speak_only", None, reply="Your first email is from Rudo about the exam. Shall I reply?")
    p2.tasks = [{"task": "open Gmail", "done": True}, {"task": "read my first email", "done": True}]
    app, hud, voice, *_ = make_app([p1, p2])
    hud.cb["text"]("go to my university portal and look up my first lecture")
    parent, *parts = app.notepad.tasks
    assert parent.status == notes.DONE
    assert [(t.text, t.status, t.parent) for t in parts] == [("open Gmail", notes.DONE, parent.id),
                                                             ("read my first email", notes.DONE, parent.id)]


def test_unfinished_checklist_parts_stay_open_when_the_task_fails() -> None:
    p1 = plan("click", "9", reply="Clicking Results.")  # no element 9: fails
    p1.tasks = [{"task": "open results", "done": False}, {"task": "read the marks", "done": False}]
    p2 = plan("speak_only", None, reply="I couldn't find the results.")
    app, hud, *_ = make_app([p1, p2])
    hud.cb["text"]("open my results and read the marks")
    parent, *parts = app.notepad.tasks
    assert parent.status == notes.FAILED and all(t.status == notes.FAILED and t.is_open for t in parts)


# --------------------------------------------------------------------------- reminders across restarts (#5)
def test_reminders_come_back_after_a_restart() -> None:
    app, hud, voice, *_ = make_app([])
    hud.cb["text"]("remind me to email my lecturer")
    app2, hud2, voice2, *_ = make_app([])  # a new start, same reminders file
    app2.startup()
    assert voice2.spoken[-1][0] == ("From last time, you asked me to remind you to email my lecturer. "
                                    "Shall I do email my lecturer now?")
    assert app2._offered_task is not None and app2._offered_task.text == "email my lecturer"


# --------------------------------------------------------------------------- hands-free answers (#6)
def _hands_free(app, voice, answers: list[str]):
    import io
    import wave

    def wav(seconds: float) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
            w.writeframes(b"\x00\x00" * int(16000 * seconds))
        return buf.getvalue()

    queue = list(answers)
    app.follow_up_enabled, app._sleep = True, lambda s: None
    voice.listen_once = lambda max_seconds=5.0: wav(1.0) if queue else b""
    voice.transcribe = lambda w, lang=None: queue.pop(0) if queue else ""


def test_hands_free_conversation_keeps_going_past_two_answers() -> None:
    plans = [plan("speak_only", None, reply=f"Answer {i}. Anything else?") for i in range(4)]
    app, hud, voice, _, brain = make_app(plans)
    _hands_free(app, voice, ["tell me more", "and then?", "one more thing"])
    app.handle_command("tell me a story")
    assert len(brain.calls) == 4  # the old limit stopped after 2 hands-free answers


def test_hands_free_stops_when_it_hears_itself() -> None:
    app, hud, voice, _, brain = make_app([plan("speak_only", None, reply="Your exam is on Monday. Want a reminder?")])
    _hands_free(app, voice, ["your exam is on monday want a reminder"])
    app.handle_command("when is my exam")
    assert len(brain.calls) == 1 and app.state.status == "Ready"


# --------------------------------------------------------------------------- windows announced on their own (#3)
def test_a_new_dialog_is_announced_with_its_choices() -> None:
    app, hud, voice, reader, _ = make_app([], names=["Save", "Don't Save", "Cancel"])
    reader.last_hwnd = 55
    app._announce_window(55, True)
    said = voice.spoken[-1][0]
    assert said.startswith("A window opened: Test page.") and said.endswith("Your choices are Save, Don't Save or Cancel.")


def test_no_announcement_while_inzwi_is_busy() -> None:
    app, hud, voice, reader, _ = make_app([], names=["OK"])
    reader.last_hwnd = 55
    app._set(status="Thinking")
    app._announce_window(55, True)
    assert voice.spoken == []
