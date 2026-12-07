"""Offline TTS (English + Shona): normalisation, routing, caching, WAV output, real models if cached."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from src.speech.offline import mms_tts as ot
from src.speech.offline.mms_tts import OfflineTTS, OfflineTTSError, normalize_text, number_to_words, resolve_model


# --------------------------------------------------------------------------- preprocessing
def test_normalize_lowercases_and_strips_unsupported() -> None:
    assert normalize_text("Hello, World! (Inzwi) — «ready»?") == "hello world inzwi ready"
    assert normalize_text("Mhoro!!! Makadii??") == "mhoro makadii"


def test_normalize_numbers_symbols_accents() -> None:
    assert normalize_text("21°C, 82% humidity") == "twenty one degrees eighty two percent humidity"
    assert normalize_text("1,000 emails") == "one thousand emails"
    assert normalize_text("Café naïve") == "cafe naive"


def test_normalize_keeps_word_internal_apostrophe_and_hyphen() -> None:
    assert normalize_text("I'm 'here' - e-mail") == "i'm here e-mail"


def test_normalize_respects_tokenizer_vocab() -> None:
    assert normalize_text("xoxo quiz", allowed=set("abcdefghijklmnopqrstuvwyz ")) == "oo quiz"


def test_number_to_words() -> None:
    assert number_to_words(0) == "zero"
    assert number_to_words(105) == "one hundred five"
    assert number_to_words(2_026) == "two thousand twenty six"
    assert number_to_words(3_000_017) == "three million seventeen"


def test_split_sentences_chunks_long_text() -> None:
    parts = ot.split_sentences("One. Two! " + "word " * 100)
    assert parts[:2] == ["One.", "Two!"] and all(len(p) <= 220 for p in parts)


# --------------------------------------------------------------------------- routing
def make_model(root: Path, name: str) -> Path:
    d = root / name
    d.mkdir(parents=True)
    (d / "config.json").write_text("{}")
    (d / "model.safetensors").write_bytes(b"x")
    return d


def test_routes_en_and_sn(tmp_path: Path) -> None:
    make_model(tmp_path, "mms-tts-eng")
    make_model(tmp_path, "mms-tts-sna")
    assert resolve_model("EN", tmp_path)[0] == "facebook/mms-tts-eng"
    assert resolve_model("sn", tmp_path) == ("facebook/mms-tts-sna", tmp_path / "mms-tts-sna")


def test_only_english_and_shona(tmp_path: Path) -> None:
    assert ot.LANGUAGES == ("en", "sn")
    for lang in ("nd", "fr", ""):
        with pytest.raises(ValueError):
            resolve_model(lang, tmp_path)


def test_missing_model_points_to_download_script(tmp_path: Path) -> None:
    with pytest.raises(OfflineTTSError, match="download_tts_models"):
        resolve_model("en", tmp_path)


# --------------------------------------------------------------------------- engine with a fake VITS
class FakeTokenizer:
    def __init__(self) -> None:
        self.seen: list[str] = []

    def get_vocab(self) -> dict[str, int]:
        return {c: i for i, c in enumerate("abcdefghijklmnopqrstuvwyz '-")}  # no 'x', like mms-tts-sna

    def __call__(self, text: str, return_tensors: str) -> dict[str, Any]:
        import torch

        self.seen.append(text)
        return {"input_ids": torch.ones((1, len(text)), dtype=torch.long)}


class FakeModel:
    config = type("C", (), {"sampling_rate": 16000})()

    def __call__(self, input_ids: Any) -> Any:
        import torch

        return type("O", (), {"waveform": torch.full((1, 1600), 0.5)})()


@pytest.fixture
def fake_engine(tmp_path: Path) -> tuple[OfflineTTS, list[Path], FakeTokenizer]:
    pytest.importorskip("torch")
    pytest.importorskip("transformers")
    for name in ("mms-tts-eng", "mms-tts-sna"):
        make_model(tmp_path, name)
    loads: list[Path] = []
    tok = FakeTokenizer()

    def loader(path: Path) -> tuple[Any, Any]:
        loads.append(path)
        return FakeModel(), tok

    return OfflineTTS(tmp_path, loader=loader), loads, tok


def test_synthesize_speech_writes_wav_and_caches(fake_engine: Any, tmp_path: Path) -> None:
    from scipy.io import wavfile

    engine, loads, tok = fake_engine
    out = engine.synthesize_to_file("Mhoro! Makadii? Xylophone.", "sn", tmp_path / "o" / "a.wav")
    rate, data = wavfile.read(out)
    assert rate == 16000 and data.dtype == np.int16
    assert len(data) == 3 * 1600 + 2 * int(16000 * ot.SENTENCE_PAUSE_S)  # 3 sentences + 2 pauses
    assert tok.seen == ["mhoro", "makadii", "ylophone"]  # lowercased, punctuation and OOV 'x' stripped
    engine.synthesize("Again", "sn")
    engine.synthesize("Hello", "en")
    assert [p.name for p in loads] == ["mms-tts-sna", "mms-tts-eng"]  # lazy, once per language


def test_nothing_speakable_raises(fake_engine: Any) -> None:
    engine, _loads, _tok = fake_engine
    with pytest.raises(OfflineTTSError):
        engine.synthesize("?!… —", "en")


def test_module_level_function_uses_shared_engine(fake_engine: Any, tmp_path: Path,
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    engine, _loads, _tok = fake_engine
    monkeypatch.setattr(ot, "_default", engine)
    path = ot.synthesize_speech("Hello", "en", str(tmp_path / "x.wav"))
    assert path.endswith("x.wav") and Path(path).stat().st_size > 44


def test_licence_note_present() -> None:
    assert "CC-BY-NC 4.0" in (ot.__doc__ or "")


def test_runtime_is_offline() -> None:
    import os

    assert os.environ.get("HF_HUB_OFFLINE") == "1"


# --------------------------------------------------------------------------- real models (if downloaded)
REAL = all((ot.MODELS_DIR / n / "config.json").exists() for n in ("mms-tts-eng", "mms-tts-sna"))


@pytest.mark.skipif(not REAL, reason="run scripts/download_tts_models.py first")
@pytest.mark.parametrize("lang,text", [("en", "Hello, I am Inzwi."), ("sn", "Mhoro, ndini Inzwi.")])
def test_real_offline_synthesis_is_deterministic(lang: str, text: str, tmp_path: Path) -> None:
    pytest.importorskip("transformers")
    engine = ot.get_engine()
    a, rate = engine.synthesize(text, lang)
    t0 = time.perf_counter()
    b, _ = engine.synthesize(text, lang)
    assert time.perf_counter() - t0 < 10  # warm CPU synthesis of one sentence
    assert rate == 16000 and 0.5 < len(a) / rate < 6 and np.abs(a).max() > 0.01
    assert np.array_equal(a, b)  # fixed seed -> identical output


def test_wav_bytes_preload_and_availability(fake_engine: Any, tmp_path: Path) -> None:
    engine, loads, _tok = fake_engine
    engine.preload()
    assert sorted(p.name for p in loads) == ["mms-tts-eng", "mms-tts-sna"]
    wav = engine.synthesize_wav_bytes("Mhoro", "sn")
    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"
    assert len(loads) == 2  # preload cached both; no reload
    assert ot.is_available("sn", tmp_path) and not ot.is_available("nd", tmp_path)
    assert not ot.is_available("en", tmp_path / "empty")


def test_synthesize_waits_for_a_preload_in_progress(tmp_path: Path) -> None:
    """Startup race: the greeting must wait for the background preload, not import half-loaded modules."""
    import threading

    pytest.importorskip("torch")
    for name in ("mms-tts-eng", "mms-tts-sna"):
        make_model(tmp_path, name)
    loading = threading.Event()
    release = threading.Event()
    loads: list[str] = []

    def slow_loader(path: Path) -> tuple[Any, Any]:
        loads.append(path.name)
        loading.set()
        release.wait(5)
        return FakeModel(), FakeTokenizer()

    engine = OfflineTTS(tmp_path, loader=slow_loader)
    pre = threading.Thread(target=engine.preload, args=(("en",),))
    pre.start()
    assert loading.wait(2)
    out: dict[str, Any] = {}
    th = threading.Thread(target=lambda: out.setdefault("r", engine.synthesize("Hello", "en")))
    th.start()
    th.join(0.3)
    assert th.is_alive()  # blocked on the preload, not failing
    release.set()
    th.join(5)
    pre.join(5)
    assert out["r"][1] == 16000 and loads == ["mms-tts-eng"]  # loaded once, shared
