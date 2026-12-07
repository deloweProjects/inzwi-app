"""On-PC speech recognition: audio decoding, model routing, confidence, VoiceIO's PC-first chain."""

from __future__ import annotations

import io
import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import numpy as np
import pytest

from src.core import netstate
from src.speech.offline import whisper_stt as st
from src.core.contracts import LanguageMode
from src.speech.offline.whisper_stt import OfflineSTT, OfflineSTTError, Transcript, resolve_model, wav_to_float
from src.speech.voice import VoiceIO


def make_wav(seconds: float = 0.5, rate: int = 16000, channels: int = 1, amp: float = 0.3) -> bytes:
    t = np.arange(int(seconds * rate)) / rate
    sig = (amp * np.sin(2 * np.pi * 220 * t) * 32767).astype(np.int16)
    if channels == 2:
        sig = np.stack([sig, sig], axis=1).reshape(-1)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(sig.tobytes())
    return buf.getvalue()


# --------------------------------------------------------------------------- audio + routing
def test_wav_to_float_resamples_and_downmixes() -> None:
    a = wav_to_float(make_wav(1.0, 16000))
    assert a.dtype == np.float32 and len(a) == 16000 and 0.25 < np.abs(a).max() <= 0.31
    b = wav_to_float(make_wav(1.0, 24000, channels=2))  # CAIMEx / other mics: 24 kHz stereo
    assert abs(len(b) - 16000) <= 1
    with pytest.raises(OfflineSTTError):
        wav_to_float(b"not a wav")


def test_routing_and_missing_models(tmp_path: Path) -> None:
    assert st.LANGUAGES == ("en", "sn")
    with pytest.raises(ValueError):
        resolve_model("nd", tmp_path)
    with pytest.raises(OfflineSTTError, match="download_speech_models"):
        resolve_model("sn", tmp_path)
    d = tmp_path / st.MODEL_IDS["sn"].split("/")[-1]
    d.mkdir()
    (d / "config.json").write_text("{}")
    (d / "model.safetensors").write_bytes(b"x")
    assert resolve_model("sn", tmp_path)[1] == d


def test_transcript_confidence_threshold() -> None:
    assert Transcript("vhura chrome", -0.2).confident
    assert not Transcript("vhura chrome", -2.0).confident
    assert not Transcript("", 0.0).confident


# --------------------------------------------------------------------------- engine with a fake Whisper
class FakeTok:
    unk_token_id = 0
    all_special_ids = [1, 2]

    def convert_tokens_to_ids(self, tok: str) -> int:
        return 7 if tok == "<|sn|>" else 0


class FakeProcessor:
    tokenizer = FakeTok()

    def __call__(self, audio: Any, sampling_rate: int, return_tensors: str) -> Any:
        import torch

        return SimpleNamespace(input_features=torch.zeros((1, 80, 3000)))

    def batch_decode(self, seqs: Any, skip_special_tokens: bool) -> list[str]:
        return [" Vhura Chrome "]


class FakeWhisper:
    def __init__(self) -> None:
        self.kwargs: dict = {}

    def generate(self, feats: Any, **kw: Any) -> Any:
        import torch

        self.kwargs = kw
        return SimpleNamespace(sequences=torch.tensor([[1, 2, 10, 11, 12]]), scores=[None] * 3)

    def compute_transition_scores(self, seqs: Any, scores: Any, normalize_logits: bool) -> Any:
        import torch

        return torch.tensor([[-0.1, -0.3, -0.2]])


@pytest.fixture
def fake_stt(tmp_path: Path) -> tuple[OfflineSTT, FakeWhisper]:
    pytest.importorskip("torch")
    for lang in ("en", "sn"):
        d = tmp_path / st.MODEL_IDS[lang].split("/")[-1]
        d.mkdir()
        (d / "config.json").write_text("{}")
        (d / "model.safetensors").write_bytes(b"x")
    model = FakeWhisper()
    return OfflineSTT(tmp_path, loader=lambda p: (model, FakeProcessor())), model


def test_engine_transcribes_with_language_token_and_confidence(fake_stt: Any) -> None:
    engine, model = fake_stt
    t = engine.transcribe(make_wav(), "sn")
    assert t.text == "Vhura Chrome" and t.confident and abs(t.confidence + 0.2) < 1e-6
    assert model.kwargs["language"] == "sn" and model.kwargs["task"] == "transcribe"
    engine.transcribe(make_wav(), "en")
    assert "language" not in model.kwargs  # whisper-*.en takes no language token


def test_engine_silence_short_circuits(fake_stt: Any) -> None:
    engine, model = fake_stt
    t = engine.transcribe(make_wav(amp=0.001), "en")
    assert t.silent and t.text == "" and model.kwargs == {}


# --------------------------------------------------------------------------- VoiceIO chain
def voice_with(local: Transcript | None, caimex_text: str | Exception = "caimex text") -> tuple[VoiceIO, MagicMock, list]:
    mock = MagicMock()
    if isinstance(caimex_text, Exception):
        mock.audio.transcriptions.create.side_effect = caimex_text
    else:
        mock.audio.transcriptions.create.return_value = SimpleNamespace(text=caimex_text)
    calls: list = []

    def stt(wav: bytes, lang: str) -> Transcript | None:
        calls.append(lang)
        return local

    return VoiceIO(mock, player=lambda *a: None, offline_stt=stt), mock, calls


def test_confident_local_transcript_never_calls_caimex() -> None:
    voice, mock, calls = voice_with(Transcript("open chrome", -0.1))
    assert voice.transcribe(b"WAV", LanguageMode.EN) == "open chrome"
    assert calls == ["en"] and mock.audio.transcriptions.create.call_count == 0
    assert voice.last_stt_source == "offline"


def test_unsure_local_transcript_asks_caimex() -> None:
    voice, mock, calls = voice_with(Transcript("vura krom", -1.9), "Vhura Chrome")
    assert voice.transcribe(b"WAV", LanguageMode.SN) == "Vhura Chrome"
    assert calls == ["sn"] and voice.last_stt_source == "caimex"


def test_unsure_local_used_when_caimex_unreachable() -> None:
    from tests.test_offline_mode import conn_error

    voice, mock, _ = voice_with(Transcript("vura krom", -1.9), conn_error())
    assert voice.transcribe(b"WAV", LanguageMode.SN) == "vura krom"
    assert voice.last_stt_source == "offline-unsure" and netstate.CAIMEX.is_down


def test_silence_is_not_sent_to_caimex() -> None:
    voice, mock, _ = voice_with(Transcript("", 0.0, silent=True))
    assert voice.transcribe(b"WAV", LanguageMode.EN) == "" and mock.audio.transcriptions.create.call_count == 0


def test_ndebele_and_unknown_language_use_caimex_only() -> None:
    voice, mock, calls = voice_with(Transcript("x", 0.0), "Salibonani")
    assert voice.transcribe(b"WAV", LanguageMode.ND) == "Salibonani" and calls == []
    assert voice.transcribe(b"WAV") == "Salibonani" and calls == []


def test_models_not_installed_falls_back_to_caimex() -> None:
    voice, mock, calls = voice_with(None, "open chrome")
    assert voice.transcribe(b"WAV", LanguageMode.EN) == "open chrome" and voice.last_stt_source == "caimex"
    assert voice.can_transcribe_offline(LanguageMode.EN) and not voice.can_transcribe_offline(LanguageMode.ND)


def test_offline_push_to_talk_message_only_when_pc_cannot_transcribe() -> None:
    from tests.test_main import make_app

    app, hud, voice, *_ = make_app([], transcript="")
    app.english_voice_only = False  # native-language replies (INZWI_SPEAK_LANGUAGE=native)
    netstate.CAIMEX.mark_down("x")
    voice.can_transcribe_offline = lambda mode: mode is LanguageMode.EN  # type: ignore[attr-defined]
    pressed, released = hud.cb["ptt"]
    pressed(); released()
    assert "didn't catch" in voice.spoken[-1][0]  # PC heard nothing -> ask again, not "you're offline"
    app.on_language_change(LanguageMode.ND)
    pressed(); released()
    assert "ubhale" in voice.spoken[-1][0]  # Ndebele needs CAIMEx for speech -> "please type"


# --------------------------------------------------------------------------- real models (if downloaded)
def _have(lang: str) -> bool:
    return st.is_available(lang) and __import__("src.speech.offline.mms_tts", fromlist=["x"]).is_available(lang)


@pytest.mark.skipif(not _have("en"), reason="run scripts/download_speech_models.py first")
def test_real_english_round_trip() -> None:
    from src.speech.offline import mms_tts as offline_tts

    wav = offline_tts.get_engine().synthesize_wav_bytes("Open Chrome and check my email.", "en")
    t = st.transcribe_speech(wav, "en")
    words = t.text.lower()
    assert "chrome" in words and "mail" in words, t  # the robotic MMS voice's "email" can come back as "mail"
    assert t.confident
    assert t.seconds < 10


def test_repetition_loops_are_never_trusted() -> None:
    assert st.looks_like_a_loop("kuti vachitambira kuti vachitambira kuti vachitambira kuti vachitambira")
    assert not st.looks_like_a_loop("go to google dot com and search for bulawayo weather")
    assert not st.looks_like_a_loop("vhura chrome")


def test_only_generated_tokens_are_decoded(fake_stt: Any) -> None:
    """The vocabulary hint sits in the output sequence; it must never leak into the transcript."""
    engine, model = fake_stt
    seen: list = []
    proc = engine._get("sn").processor
    proc.batch_decode = lambda seqs, skip_special_tokens: (seen.append(seqs.tolist()), ["Vhura Chrome"])[1]
    engine.transcribe(make_wav(), "sn")
    assert seen == [[[10, 11, 12]]]  # the last 3 (generated) tokens only, not [1, 2, ...]


def test_hint_vocab_covers_language_switch_words() -> None:
    for lang in ("en", "sn"):
        assert "Shona" in st.HINTS["en"] and "English" in st.HINTS["sn"] and "Inzwi" in st.HINTS[lang]
    assert st.MODEL_IDS["sn"] == "CasperMuz/whisper-base-sna" and "CasperMuz/whisper-base-sna" in st.TOKENIZER_FROM
