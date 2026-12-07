"""Capture fix (plan §3.1): pre-roll, tail, silence trim, normalisation, hands-free listen_once."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace
from typing import Any

import numpy as np

from src.speech import capture
from src.speech.voice import PREROLL_S, VoiceIO

RATE = 16000


def tone(seconds: float, amp: float = 0.3) -> bytes:
    t = np.arange(int(seconds * RATE)) / RATE
    return capture.to_pcm(amp * np.sin(2 * np.pi * 220 * t))


def silence(seconds: float, noise: float = 0.001) -> bytes:
    rng = np.random.default_rng(0)
    return capture.to_pcm(rng.normal(0, noise, int(seconds * RATE)))


def secs(pcm: bytes) -> float:
    return len(pcm) / 2 / RATE


# --------------------------------------------------------------------------- DSP
def test_trim_keeps_speech_plus_padding() -> None:
    out = capture.trim_silence(silence(1.0) + tone(1.0) + silence(1.0), RATE)
    assert 1.0 <= secs(out) <= 1.0 + 2 * capture.PAD_S + 0.07


def test_pure_silence_is_dropped_and_all_speech_is_kept() -> None:
    assert capture.clean(silence(2.0), RATE) == b""
    assert capture.clean(b"", RATE) == b""
    assert abs(secs(capture.trim_silence(tone(1.0), RATE)) - 1.0) < 0.05  # no quiet frames at all


def test_normalize_raises_quiet_mic_with_capped_gain() -> None:
    peak = lambda pcm: float(np.abs(capture.to_float(pcm)).max())  # noqa: E731
    assert abs(peak(capture.normalize(tone(0.5, amp=0.1))) - capture.TARGET_PEAK) < 0.01
    assert abs(peak(capture.normalize(tone(0.5, amp=0.01))) - 0.01 * capture.MAX_GAIN) < 0.01


def test_speech_ended_detection() -> None:
    assert capture.speech_ended(silence(1.0), RATE) == (False, False)
    assert capture.speech_ended(silence(0.3) + tone(0.5), RATE) == (True, False)
    assert capture.speech_ended(silence(0.3) + tone(0.5) + silence(1.0), RATE) == (True, True)


# --------------------------------------------------------------------------- always-on mic with pre-roll
class FakeMic:
    def __init__(self) -> None:
        self.streams: list[dict] = []
        self.callback: Any = None

    def InputStream(self, **kw: Any) -> Any:
        self.streams.append(kw)
        self.callback = kw["callback"]
        return SimpleNamespace(start=lambda: None, stop=lambda: None, close=lambda: None)

    def feed(self, pcm: bytes, chunk: int = 1024) -> None:
        for i in range(0, len(pcm), chunk):
            self.callback(SimpleNamespace(tobytes=lambda b=pcm[i:i + chunk]: b), 0, None, None)


def test_preroll_keeps_the_first_syllable() -> None:
    mic = FakeMic()
    voice = VoiceIO(None, recorder_backend=mic, player=lambda *a: None)
    assert voice.open_mic() and len(mic.streams) == 1
    mic.feed(silence(2.0) + tone(0.3))  # user starts talking just before the key registers
    voice.start_recording()
    mic.feed(tone(0.7) + silence(0.2))
    wav = voice.stop_recording(tail=0)
    pcm = wav[44:]
    assert 0.95 <= secs(pcm) <= 1.0 + 2 * capture.PAD_S + 0.07  # all 1.0 s of speech, incl. pre-roll
    assert len(mic.streams) == 1  # the stream stays open between presses


def test_preroll_is_capped_and_never_holds_inzwis_own_voice() -> None:
    mic = FakeMic()
    voice = VoiceIO(None, recorder_backend=mic, player=lambda *a: None)
    voice.open_mic()
    mic.feed(silence(3.0))
    assert voice._ring_bytes <= (PREROLL_S * RATE) * 2 + 2048
    voice.speaking = True
    mic.feed(tone(1.0))  # Inzwi talking through the speakers
    voice.speaking = False
    assert voice._ring_bytes == 0


def test_tail_waits_after_release() -> None:
    mic = FakeMic()
    voice = VoiceIO(None, recorder_backend=mic, player=lambda *a: None)
    voice.open_mic()
    voice.start_recording()
    mic.feed(tone(0.5))
    t0 = time.monotonic()
    voice.stop_recording(tail=0.2)
    assert time.monotonic() - t0 >= 0.19


def test_switching_mic_reopens_the_always_on_stream() -> None:
    mic = FakeMic()
    mic.query_devices = lambda kind=None: {"hostapi": 0} if kind == "input" else [  # type: ignore[attr-defined]
        {"name": "Mic A", "hostapi": 0, "max_input_channels": 1},
        {"name": "Mic B", "hostapi": 0, "max_input_channels": 1}]
    voice = VoiceIO(None, recorder_backend=mic, player=lambda *a: None)
    voice.open_mic()
    assert voice.set_input_device("Mic B")
    assert len(mic.streams) == 2 and mic.streams[-1]["device"] == 1 and voice._mic is not None


def test_listen_once_ends_on_pause_and_returns_empty_on_silence() -> None:
    mic = FakeMic()
    voice = VoiceIO(None, recorder_backend=mic, player=lambda *a: None)
    voice.open_mic()

    def talk(pcm: bytes) -> None:
        for i in range(0, len(pcm), 640):  # 20 ms chunks, in real time
            mic.feed(pcm[i:i + 640], chunk=640)
            time.sleep(0.02)

    th = threading.Thread(target=talk, args=(silence(0.2) + tone(0.4) + silence(1.5),))
    t0 = time.monotonic()
    th.start()
    wav = voice.listen_once(max_seconds=4.0, silence_s=0.3)
    took = time.monotonic() - t0
    th.join()
    assert wav[:4] == b"RIFF" and took < 2.0  # ended on the pause, not the 4 s limit

    th = threading.Thread(target=talk, args=(silence(0.8),))
    th.start()
    assert voice.listen_once(max_seconds=0.5, silence_s=0.3) == b""
    th.join()


def test_hands_free_turn_never_hears_inzwis_own_cue() -> None:
    mic = FakeMic()
    voice = VoiceIO(None, recorder_backend=mic, player=lambda *a: None, earcon_player=lambda wav: None)
    voice.open_mic()
    voice.earcon("listening")  # the beep that announces a follow-up turn...
    mic.feed(tone(0.3))  # ...reaches the mic: not pre-roll, not speech
    assert voice._ring_bytes == 0
    voice.start_recording(skip_preroll=True)
    voice._drop_held = True
    mic.feed(tone(0.2))  # still the cue's echo
    assert voice._frames == []
    voice._hold_until = 0.0
    mic.feed(tone(0.5) + silence(0.2))  # the user
    assert 0.45 <= secs(voice.stop_recording(tail=0)[44:]) <= 0.5 + 2 * capture.PAD_S + 0.07


def test_push_to_talk_keeps_audio_during_the_cue() -> None:
    mic = FakeMic()
    voice = VoiceIO(None, recorder_backend=mic, player=lambda *a: None, earcon_player=lambda wav: None)
    voice.open_mic()
    voice.start_recording()
    voice.earcon("listening")  # PTT: the user may already be talking over the beep
    mic.feed(tone(0.5))
    assert voice._frames
