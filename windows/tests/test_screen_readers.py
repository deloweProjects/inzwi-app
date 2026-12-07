"""Screen reader coexistence and MINIMAL-mode speech (C3)."""

from __future__ import annotations

import sys

import pytest

from src.core import netstate

from src.speech import screen_readers
from src.speech import voice as vio
from src.core.contracts import LanguageMode
from src.speech.voice import VoiceIO


@pytest.fixture(autouse=True)
def _fresh() -> None:
    screen_readers.reset_cache()


def test_detects_running_readers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(screen_readers, "process_names", lambda: {"explorer.exe", "nvda.exe"})
    assert screen_readers.running() == ["NVDA"]
    monkeypatch.setattr(screen_readers, "process_names", lambda: {"narrator.exe"})
    assert screen_readers.running() == ["NVDA"]  # cached
    assert screen_readers.running(force=True) == ["Narrator"]


def test_silence_prefers_the_nvda_api_and_falls_back_to_control(monkeypatch: pytest.MonkeyPatch) -> None:
    taps: list = []
    monkeypatch.setattr(screen_readers, "_tap_control", lambda: taps.append(1))
    monkeypatch.setattr(screen_readers, "process_names", lambda: set())
    assert screen_readers.silence() is None and taps == []
    calls: list = []

    class DLL:
        def nvdaController_cancelSpeech(self) -> int:  # noqa: N802
            calls.append("cancel")
            return 0

    monkeypatch.setattr(screen_readers, "process_names", lambda: {"nvda.exe"})
    monkeypatch.setattr(screen_readers, "_load_nvda_dll", lambda: DLL())
    screen_readers.reset_cache()
    assert screen_readers.silence() == "nvda-api" and calls == ["cancel"] and taps == []
    monkeypatch.setattr(screen_readers, "_load_nvda_dll", lambda: None)
    assert screen_readers.silence() == "control-key" and taps == [1]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows process list")
def test_real_process_list() -> None:
    names = screen_readers.process_names()
    assert "python.exe" in names or any(n.startswith("python") for n in names)
    assert isinstance(screen_readers.running(force=True), list)


def test_voice_quiets_the_screen_reader_before_each_clip(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list = []
    monkeypatch.setattr(vio, "_default_silence_screen_reader", lambda: events.append("quiet"))
    voice = VoiceIO(None, player=lambda a, s: events.append("play"), kokoro_synth=lambda t, l: b"WAV")
    voice.speak("Hello there.", LanguageMode.EN)
    assert events == ["quiet", "play"]


@pytest.mark.usefixtures("per_language_voice")
def test_minimal_mode_still_speaks_shona_with_the_windows_voice() -> None:
    netstate.CAIMEX.mark_down("x")
    played: list = []
    voice = VoiceIO(None, player=lambda a, s: played.append(a), offline_tts_synth=lambda t, l: None,
                    sapi_synth=lambda t, l: b"SAPI")
    voice.speak("Inguva 08:23.", LanguageMode.SN)
    assert played == [b"SAPI"] and voice.last_tts_source == "sapi"
