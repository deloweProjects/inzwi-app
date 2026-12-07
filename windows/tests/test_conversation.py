"""conversation: yes/no answers, hands-free answers, echo detection, task checks, latency."""

from __future__ import annotations

import io
import wave

from src.conversation.hands_free import HandsFree, is_echo, wav_seconds
from src.conversation.replies import is_confirmation, is_decline
from src.conversation.turns import TurnTimer, task_verified


def _wav(seconds: float) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(b"\0\0" * int(16000 * seconds))
    return buf.getvalue()


def test_yes_and_no():
    assert is_confirmation("Yes, do it") and is_confirmation("hongu") and is_confirmation("yebo")
    assert is_decline("not now") and is_decline("kwete") and not is_decline("now please")


def test_hands_free_only_after_questions_and_capped():
    hf = HandsFree(limit=2)
    assert not hf.should_listen("I've opened Chrome.")
    assert hf.should_listen("What next?") and hf.should_listen("And then?")
    assert not hf.should_listen("Anything else?") and hf.count == 0  # cap reached, run ends
    assert not hf.should_listen("What next?", enabled=False)
    assert not hf.should_listen("What next?", can_listen=False)


def test_hands_free_answer_length_and_endings():
    hf = HandsFree()
    hf.should_listen("What next?")
    assert hf.is_answer(_wav(1.0)) and not hf.is_answer(_wav(0.2)) and hf.count == 0
    assert hf.ended("", "What next?") == "nothing heard"
    assert hf.ended("what would you like to do next", "What would you like to do next?") == "echo"
    assert hf.ended("open youtube", "What next?") is None
    assert abs(wav_seconds(_wav(1.5)) - 1.5) < 0.01 and wav_seconds(b"junk") == 0.0


def test_echo():
    assert is_echo("I've opened Google Chrome", "I've opened Google Chrome. What would you like to do?")
    assert not is_echo("yes", "Shall I?") and not is_echo("open my documents folder", "What next?")


class Outcome:
    def __init__(self, ok=True, steps=None):
        self.succeeded, self.steps = ok, steps or []


def test_task_verified():
    assert task_verified(Outcome())
    assert not task_verified(Outcome(ok=False))
    assert not task_verified(Outcome(steps=["click 'Send' -> FAILED"]))


def test_turn_timer():
    t = iter([0.0, 1.0, 2.5, 2.5])
    timer = TurnTimer(clock=lambda: next(t))
    timer.start()
    timer.mark("stt")
    timer.mark("brain")
    assert timer.line(0.3) == "stt 1.00s · brain 1.50s · first sound 0.30s | to first sound 2.80s"
    assert timer.line() is None


def test_stray_one_word_hands_free_answer_ends_the_run() -> None:
    from src.conversation.hands_free import is_stray_word

    hf = HandsFree()
    assert hf.ended("Iwe.", "Ndingakubatsira here?") == "stray word"
    for kept in ("Yes.", "hongu", "no", "kwete", "2", "open my email please"):
        assert hf.ended(kept, "Shall I open it?") is None, kept
    # a known command stays, even as one word
    assert hf.ended("Stop", "Shall I go on?", is_command=lambda t: t.lower() == "stop") is None
    assert is_stray_word("Iwe.") and not is_stray_word("Iwe, ndibatsire")
    assert not is_stray_word("Help", is_command=lambda t: True)
