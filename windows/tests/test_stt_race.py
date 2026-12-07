"""Shona speech recognition online (A2): CAIMEx races the local model, with a 3 s window."""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.core import netstate
from src.speech import voice as vio
from src.core.contracts import LanguageMode
from src.speech.voice import VoiceIO

SN, EN = LanguageMode.SN, LanguageMode.EN


def local_result(text: str, confident: bool = True, delay: float = 0.0, silent: bool = False):
    def stt(wav: bytes, lang: str):
        time.sleep(delay)
        return SimpleNamespace(text=text, confident=confident, confidence=0.9 if confident else 0.3,
                               silent=silent, seconds=delay)
    return stt


def caimex(text: str, delay: float = 0.0) -> MagicMock:
    client = MagicMock()

    def create(**kw):
        time.sleep(delay)
        return SimpleNamespace(text=text)

    client.audio.transcriptions.create.side_effect = create
    return client


@pytest.fixture(autouse=True)
def _short_race(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("src.speech.online.shona.SHONA_RACE_S", 0.3)


def test_caimex_wins_when_it_answers_in_time() -> None:
    voice = VoiceIO(caimex("Vhura Notepad", delay=0.1), offline_stt=local_result("vura notipadi", delay=0.05))
    assert voice.transcribe(b"RIFF", SN) == "Vhura Notepad" and voice.last_stt_source == "caimex"


def test_local_is_used_when_caimex_is_slow_and_does_not_block() -> None:
    voice = VoiceIO(caimex("late", delay=2.0), offline_stt=local_result("vhura notepad"))
    t0 = time.monotonic()
    assert voice.transcribe(b"RIFF", SN) == "vhura notepad" and voice.last_stt_source == "offline"
    assert time.monotonic() - t0 < 0.6


def test_both_run_in_parallel() -> None:
    voice = VoiceIO(caimex("Mhoro", delay=0.25), offline_stt=local_result("mhoro", delay=0.25))
    t0 = time.monotonic()
    assert voice.transcribe(b"RIFF", SN) == "Mhoro"
    assert time.monotonic() - t0 < 0.45  # not 0.5 s of back-to-back calls


def test_local_failure_waits_for_caimex_and_silence_returns_at_once() -> None:
    voice = VoiceIO(caimex("Mhoro", delay=0.5), offline_stt=local_result(""))
    assert voice.transcribe(b"RIFF", SN) == "Mhoro"  # past the race window, but local had nothing
    voice = VoiceIO(caimex("hallucination", delay=1.0), offline_stt=local_result("", silent=True))
    t0 = time.monotonic()
    assert voice.transcribe(b"RIFF", SN) == "" and time.monotonic() - t0 < 0.3


def test_unsure_local_is_marked_and_offline_skips_the_race() -> None:
    voice = VoiceIO(caimex("", delay=0.0), offline_stt=local_result("mhoro", confident=False))
    assert voice.transcribe(b"RIFF", SN) == "mhoro" and voice.last_stt_source == "offline-unsure"
    netstate.CAIMEX.mark_down("test")
    client = caimex("never")
    voice = VoiceIO(client, offline_stt=local_result("mhoro"))
    assert voice.transcribe(b"RIFF", SN) == "mhoro"
    client.audio.transcriptions.create.assert_not_called()


def test_english_stays_local_first() -> None:
    client = caimex("never")
    voice = VoiceIO(client, offline_stt=local_result("open notepad"))
    assert voice.transcribe(b"RIFF", EN) == "open notepad"
    client.audio.transcriptions.create.assert_not_called()


def test_while_the_local_model_loads_online_goes_straight_to_caimex(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list = []
    monkeypatch.setattr("src.speech.offline.engines.default_offline_stt", lambda w, l: calls.append(l) or SimpleNamespace(
        text="local", confident=True, confidence=0.9, silent=False, seconds=9.0))
    monkeypatch.setattr("src.speech.offline.whisper_stt.is_loaded", lambda lang: False)
    for mode in (EN, SN):
        voice = VoiceIO(caimex("Open Notepad"))
        assert voice.transcribe(b"RIFF", mode) == "Open Notepad" and voice.last_stt_source == "caimex"
    assert calls == []  # never waited for the model to load
    voice = VoiceIO(caimex(""))  # CAIMEx had nothing: the loading local model is still the fallback
    assert voice.transcribe(b"RIFF", EN) == "local" and calls == ["en"]
    monkeypatch.setattr("src.speech.offline.whisper_stt.is_loaded", lambda lang: True)
    client = caimex("never")
    assert VoiceIO(client).transcribe(b"RIFF", EN) == "local"  # loaded: English is local-first again
    client.audio.transcriptions.create.assert_not_called()
