"""On-PC speech recognition for English and Shona (Whisper via Transformers, CPU, fully offline).

    en -> openai/whisper-base.en        (MIT, ~74M params)
    sn -> CasperMuz/whisper-base-sna    (Apache-2.0, whisper-base fine-tuned on Google WAXAL Shona)

Measured on 6 spoken commands each (CAIMEx voice, 2026-12-05), with the vocabulary hint below:
English ~0.8 s per command, 7 % word error rate; Shona ~1.0 s, 21 %. The larger
CasperMuz/whisper-small-sna (reported 37 % vs 41 % WER on WAXAL) is ~3x slower and 1 GB; select it with
INZWI_STT_SN_MODEL=CasperMuz/whisper-small-sna if the PC has room.

Override with INZWI_STT_EN_MODEL / INZWI_STT_SN_MODEL (a Hugging Face id or a local folder).
Models are fetched once by ``scripts/download_speech_models.py`` into ``./models/stt/`` and loaded with
``local_files_only=True``; nothing here touches the network.

Every transcript carries the model's own confidence (mean token log-probability). Local Shona models
are far weaker than CAIMEx, so ``voice_io`` treats a low-confidence result as "ask CAIMEx instead".
"""

from __future__ import annotations

import io
import logging
import os
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

log = logging.getLogger("inzwi.offline_stt")

ROOT = Path(__file__).resolve().parents[3]  # src/speech/offline/ -> project root
MODELS_DIR = Path(os.environ.get("INZWI_STT_DIR", ROOT / "models" / "stt"))
SAMPLE_RATE = 16000
MAX_SECONDS = 30  # Whisper's window; push-to-talk commands are far shorter
SILENCE_PEAK = 0.02  # below this peak amplitude the clip is treated as silence (no Whisper hallucinations)
MIN_LOGPROB = float(os.getenv("INZWI_STT_MIN_LOGPROB", "-0.7"))

MODEL_IDS: dict[str, str] = {
    "en": os.getenv("INZWI_STT_EN_MODEL", "openai/whisper-base.en"),
    "sn": os.getenv("INZWI_STT_SN_MODEL", "CasperMuz/whisper-base-sna"),
}
WHISPER_LANGUAGE = {"en": "en", "sn": "sn"}
# Some fine-tunes ship without tokenizer files; they reuse the stock multilingual Whisper tokenizer.
TOKENIZER_FROM = {"CasperMuz/whisper-small-sna": "openai/whisper-small",
                  "CasperMuz/whisper-base-sna": "openai/whisper-base"}
# Vocabulary hint (Whisper "prompt"): command words and names the user is likely to say, so
# "Switch to Shona" isn't heard as "Switch to Sean". Set INZWI_STT_HINTS=0 to disable.
HINTS = {
    "en": "Inzwi. Switch to Shona. Switch to Ndebele. Switch to English. Open Chrome, Gmail, YouTube, "
          "WhatsApp. Bulawayo weather. Harare. NUST.",
    "sn": "Inzwi. Vhura Chrome. Tarisa email yangu. Pfupikisa peji iri. Switch to English. "
          "Switch to Ndebele. Gmail, YouTube, WhatsApp, Bulawayo, Harare.",
}
USE_HINTS = os.getenv("INZWI_STT_HINTS", "1") != "0"
LANGUAGES = tuple(MODEL_IDS)


class OfflineSTTError(RuntimeError):
    """Model missing locally, or audio unreadable."""


@dataclass
class Transcript:
    text: str
    confidence: float  # mean log-probability of the generated tokens (0 = certain; < -1 = guessing)
    seconds: float = 0.0
    silent: bool = False
    model_id: str = ""

    @property
    def confident(self) -> bool:
        return bool(self.text) and self.confidence >= MIN_LOGPROB


# --------------------------------------------------------------------------- model locations
def local_dir(model_id: str, models_dir: Path | None = None) -> Path:
    p = Path(model_id)
    if p.is_dir():
        return p
    return Path(models_dir or MODELS_DIR) / model_id.split("/")[-1]


def _is_model_dir(path: Path) -> bool:
    return (path / "config.json").is_file() and (
        any(path.glob("*.safetensors")) or (path / "pytorch_model.bin").is_file())


def resolve_model(lang: str, models_dir: Path | None = None) -> tuple[str, Path]:
    lang = (lang or "").strip().lower()
    if lang not in MODEL_IDS:
        raise ValueError(f"Unsupported language {lang!r}; expected one of {', '.join(LANGUAGES)}")
    model_id = MODEL_IDS[lang]
    path = local_dir(model_id, models_dir)
    if not _is_model_dir(path):
        raise OfflineSTTError(f"No local speech-recognition model for {lang!r} ({model_id} not in {path.parent}). "
                              "Run: python scripts/download_speech_models.py")
    return model_id, path


def is_available(lang: str, models_dir: Path | None = None) -> bool:
    """Cheap check (no torch import)."""
    import importlib.util

    try:
        resolve_model(lang, models_dir)
    except (ValueError, OfflineSTTError):
        return False
    return all(importlib.util.find_spec(m) is not None for m in ("torch", "transformers"))


# --------------------------------------------------------------------------- audio
def wav_to_float(wav_bytes: bytes) -> np.ndarray:
    """16 kHz mono float32 in [-1, 1] from a PCM WAV (the push-to-talk recorder writes 16 kHz mono)."""
    try:
        with wave.open(io.BytesIO(wav_bytes)) as w:
            rate, channels, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
            raw = w.readframes(w.getnframes())
    except Exception as exc:
        raise OfflineSTTError(f"unreadable WAV: {exc}") from exc
    dtype = {1: np.uint8, 2: np.int16, 4: np.int32}.get(width)
    if dtype is None:
        raise OfflineSTTError(f"unsupported sample width {width}")
    audio = np.frombuffer(raw, dtype=dtype).astype(np.float32)
    if width == 1:
        audio = (audio - 128.0) / 128.0
    else:
        audio /= float(2 ** (8 * width - 1))
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    if rate != SAMPLE_RATE and len(audio):
        from math import gcd

        from scipy.signal import resample_poly

        g = gcd(rate, SAMPLE_RATE)
        audio = resample_poly(audio, SAMPLE_RATE // g, rate // g).astype(np.float32)
    return audio[: SAMPLE_RATE * MAX_SECONDS]


def looks_like_a_loop(text: str) -> bool:
    """Whisper sometimes repeats a phrase until the token limit; real commands don't."""
    words = text.lower().split()
    return len(words) >= 8 and len(set(words)) / len(words) < 0.5


# --------------------------------------------------------------------------- engine
@dataclass
class _Loaded:
    model_id: str
    model: Any
    processor: Any
    language: str | None
    prompt_ids: Any = None


def _load_whisper(path: Path) -> tuple[Any, Any]:
    from transformers import WhisperForConditionalGeneration, WhisperProcessor
    from transformers.utils import logging as hf_logging

    hf_logging.disable_progress_bar()
    processor = WhisperProcessor.from_pretrained(path, local_files_only=True)
    model = WhisperForConditionalGeneration.from_pretrained(path, local_files_only=True)
    model.eval()
    return model, processor


class OfflineSTT:
    """Lazy, per-language, in-memory cached Whisper engine. Thread-safe."""

    def __init__(self, models_dir: Path | None = None,
                 loader: Callable[[Path], tuple[Any, Any]] = _load_whisper) -> None:
        self.models_dir = Path(models_dir) if models_dir else MODELS_DIR
        self._loader = loader
        self._cache: dict[str, _Loaded] = {}
        self._warm: set[str] = set()  # languages that have run once (first inference is much slower)
        self._lock = threading.Lock()

    def _get(self, lang: str) -> _Loaded:
        lang = (lang or "").strip().lower()
        with self._lock:
            if lang not in self._cache:
                model_id, path = resolve_model(lang, self.models_dir)
                t0 = time.perf_counter()
                model, processor = self._loader(path)
                language = None  # English-only (.en) checkpoints take no language token
                tok = getattr(processor, "tokenizer", None)
                code = WHISPER_LANGUAGE.get(lang)
                if not model_id.endswith(".en") and tok is not None and code:
                    if tok.convert_tokens_to_ids(f"<|{code}|>") not in (None, tok.unk_token_id):
                        language = code
                prompt_ids = None
                if USE_HINTS and HINTS.get(lang) and hasattr(processor, "get_prompt_ids"):
                    try:
                        prompt_ids = processor.get_prompt_ids(HINTS[lang], return_tensors="pt")
                    except Exception as exc:  # pragma: no cover - older transformers
                        log.debug("no prompt hint: %s", exc)
                self._cache[lang] = _Loaded(model_id, model, processor, language, prompt_ids)
                log.info("[stt] loaded %s for %s in %.2fs", model_id, lang, time.perf_counter() - t0)
            return self._cache[lang]

    def preload(self, langs: tuple[str, ...] = LANGUAGES) -> None:
        """Load and warm up (one throw-away inference on a short tone) each installed language."""
        for lang in langs:
            if is_available(lang, self.models_dir):
                self._get(lang)
                try:
                    t = np.arange(int(0.6 * 16000)) / 16000
                    tone = (0.3 * np.sin(2 * np.pi * 220 * t) * 32767).astype(np.int16).tobytes()
                    self.transcribe(_wav16k(tone), lang)
                except Exception as exc:  # pragma: no cover - warm-up is best effort
                    log.debug("STT warm-up %s failed: %s", lang, exc)
                self._warm.add(lang)

    def transcribe(self, wav_bytes: bytes, lang: str) -> Transcript:
        audio = wav_to_float(wav_bytes)
        eng = self._get(lang)
        if not len(audio) or float(np.abs(audio).max()) < SILENCE_PEAK:
            return Transcript("", 0.0, silent=True, model_id=eng.model_id)
        with self._lock:  # one inference at a time; also guards the lazy torch import
            import torch

            t0 = time.perf_counter()
            feats = eng.processor(audio, sampling_rate=SAMPLE_RATE, return_tensors="pt").input_features
            kwargs: dict[str, Any] = {"max_new_tokens": 96, "return_dict_in_generate": True, "output_scores": True}
            if eng.language:
                kwargs.update(language=eng.language, task="transcribe")
            if eng.prompt_ids is not None:
                kwargs["prompt_ids"] = eng.prompt_ids
            with torch.inference_mode():
                out = eng.model.generate(feats, **kwargs)
                scores = eng.model.compute_transition_scores(out.sequences, out.scores, normalize_logits=True)
            seq = out.sequences[0]
            special = set(getattr(eng.processor.tokenizer, "all_special_ids", []) or [])
            gen = seq[-scores.shape[-1]:]
            logps = [float(s) for t, s in zip(gen.tolist(), scores[0].tolist()) if t not in special and np.isfinite(s)]
            # Decode only the newly generated tokens (the sequence also holds the vocabulary hint).
            text = eng.processor.batch_decode(gen.unsqueeze(0), skip_special_tokens=True)[0].strip()
            conf = float(np.mean(logps)) if logps else -10.0
            if looks_like_a_loop(text):
                conf = min(conf, -5.0)  # Whisper repetition loop: never trust it
            self._warm.add(lang)
            return Transcript(text, conf, time.perf_counter() - t0, model_id=eng.model_id)


_default: OfflineSTT | None = None
_default_lock = threading.Lock()


def get_engine() -> OfflineSTT:
    global _default
    with _default_lock:
        if _default is None:
            _default = OfflineSTT()
        return _default


def transcribe_speech(wav_bytes: bytes, lang: str) -> Transcript:
    """Transcribe a WAV in ``lang`` ("en" or "sn") on this PC."""
    return get_engine().transcribe(wav_bytes, lang)


def is_loaded(lang: str) -> bool:
    """True when ``lang``'s model is loaded and warmed up (transcribing won't take ~10 s). Never loads."""
    eng = _default
    return eng is not None and (lang or "").strip().lower() in eng._warm


def _wav16k(pcm: bytes) -> bytes:
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm)
    return buf.getvalue()
