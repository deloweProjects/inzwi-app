"""100% offline text-to-speech for English and Shona (Meta MMS-TTS / VITS via Transformers).

Both languages share one lightweight CPU pipeline: ``VitsModel`` + ``VitsTokenizer`` (~36M params each).

    en -> facebook/mms-tts-eng
    sn -> facebook/mms-tts-sna

Models are fetched once by ``scripts/download_tts_models.py`` into ``./models/tts/`` and loaded here with
``local_files_only=True`` and HF_HUB_OFFLINE=1, so synthesis never touches the network.

LICENSE NOTE: Meta's ``facebook/mms-tts-*`` checkpoints are released under CC-BY-NC 4.0 — non-commercial use
only.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np

# Never reach for the network at runtime, even if a file is missing (fail fast instead).
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

log = logging.getLogger("inzwi.offline_tts")

ROOT = Path(__file__).resolve().parents[3]  # src/speech/offline/ -> project root
MODELS_DIR = Path(os.environ.get("INZWI_TTS_DIR", ROOT / "models" / "tts"))
SEED = 42
SENTENCE_PAUSE_S = 0.18

MODEL_IDS: dict[str, str] = {
    "en": "facebook/mms-tts-eng",
    "sn": "facebook/mms-tts-sna",
}
LANGUAGES = tuple(MODEL_IDS)


class OfflineTTSError(RuntimeError):
    """A model is not cached locally, or the text has nothing speakable in it."""


# --------------------------------------------------------------------------- model locations
def local_dir(model_id: str, models_dir: Path | None = None) -> Path:
    """facebook/mms-tts-sna -> ./models/tts/mms-tts-sna ; an existing folder path is returned as is."""
    p = Path(model_id)
    if p.is_dir():
        return p
    return Path(models_dir or MODELS_DIR) / model_id.split("/")[-1]


def _is_model_dir(path: Path) -> bool:
    return (path / "config.json").is_file() and (
        any(path.glob("*.safetensors")) or (path / "pytorch_model.bin").is_file())


def resolve_model(lang: str, models_dir: Path | None = None) -> tuple[str, Path]:
    """Return (model_id, local folder) for "en" or "sn"."""
    lang = (lang or "").strip().lower()
    if lang not in MODEL_IDS:
        raise ValueError(f"Unsupported language {lang!r}; expected one of {', '.join(LANGUAGES)}")
    model_id = MODEL_IDS[lang]
    path = local_dir(model_id, models_dir)
    if not _is_model_dir(path):
        raise OfflineTTSError(f"No local TTS model for {lang!r} ({model_id} not found in {path.parent}). "
                              "Run: python scripts/download_tts_models.py")
    return model_id, path


def is_available(lang: str, models_dir: Path | None = None) -> bool:
    """Cheap check (no torch import): language supported, model cached, torch + transformers installed."""
    import importlib.util

    try:
        resolve_model(lang, models_dir)
    except (ValueError, OfflineTTSError):
        return False
    return all(importlib.util.find_spec(m) is not None for m in ("torch", "transformers"))


# --------------------------------------------------------------------------- text preprocessing
_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen " \
        "sixteen seventeen eighteen nineteen".split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def number_to_words(n: int) -> str:
    """English words for 0..999,999,999 (MMS vocabularies contain no digits)."""
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("" if n % 10 == 0 else " " + _ONES[n % 10])
    for size, name in ((1_000_000, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= size:
            head, rest = divmod(n, size)
            return number_to_words(head) + " " + name + ("" if rest == 0 else " " + number_to_words(rest))
    return str(n)  # pragma: no cover


_SYMBOLS = {"%": " percent ", "°c": " degrees ", "°": " degrees ", "&": " and ", "+": " plus ", "@": " at "}
_DEFAULT_ALLOWED = frozenset("abcdefghijklmnopqrstuvwxyz '-")


def normalize_text(text: str, allowed: set[str] | frozenset[str] | None = None) -> str:
    """Lowercase, spell out numbers/symbols, strip accents and every character the tokenizer can't encode."""
    allowed = frozenset(allowed) if allowed else _DEFAULT_ALLOWED
    s = (text or "").lower()
    for sym, word in _SYMBOLS.items():
        s = s.replace(sym, word)
    s = re.sub(r"(?<=\d)[,\s](?=\d{3}\b)", "", s)  # 1,000 / 1 000 -> 1000
    s = re.sub(r"\d+", lambda m: f" {number_to_words(int(m.group()[:9]))} ", s)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.replace("’", "'").replace("‘", "'")
    s = "".join(ch if ch in allowed else ("" if ch.isalpha() else " ") for ch in s)  # OOV letters dropped
    s = re.sub(r"(?<![a-z])['-]|['-](?![a-z])", " ", s)  # keep only word-internal ' and -
    return re.sub(r"\s+", " ", s).strip()


def split_sentences(text: str, max_chars: int = 220) -> list[str]:
    """Sentence chunks keep VITS inputs short (faster, steadier prosody on CPU)."""
    parts = [p.strip() for p in re.split(r"(?<=[.!?;:])\s+|\n+", text or "") if p.strip()]
    out: list[str] = []
    for p in parts:
        while len(p) > max_chars:
            cut = p.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            out.append(p[:cut])
            p = p[cut:].strip()
        if p:
            out.append(p)
    return out


# --------------------------------------------------------------------------- engine
@dataclass
class _Loaded:
    model_id: str
    model: Any
    tokenizer: Any
    allowed: frozenset[str]
    sampling_rate: int


def _load_vits(path: Path) -> tuple[Any, Any]:
    from transformers import VitsModel, VitsTokenizer
    from transformers.utils import logging as hf_logging

    hf_logging.disable_progress_bar()

    tokenizer = VitsTokenizer.from_pretrained(path, local_files_only=True)
    model = VitsModel.from_pretrained(path, local_files_only=True)
    model.eval()
    return model, tokenizer


class OfflineTTS:
    """Lazy, per-language, in-memory cached MMS-TTS engine. Thread-safe."""

    def __init__(self, models_dir: Path | None = None,
                 loader: Callable[[Path], tuple[Any, Any]] = _load_vits) -> None:
        self.models_dir = Path(models_dir) if models_dir else MODELS_DIR
        self._loader = loader
        self._cache: dict[str, _Loaded] = {}
        self._lock = threading.Lock()

    def model_id(self, lang: str) -> str:
        return resolve_model(lang, self.models_dir)[0]

    def _get(self, lang: str) -> _Loaded:
        lang = (lang or "").strip().lower()
        with self._lock:
            if lang not in self._cache:
                model_id, path = resolve_model(lang, self.models_dir)
                t0 = time.perf_counter()
                model, tokenizer = self._loader(path)
                vocab = tokenizer.get_vocab() if hasattr(tokenizer, "get_vocab") else {}
                chars = frozenset(k for k in vocab if len(k) == 1)
                allowed = (chars | {" "}) if chars else _DEFAULT_ALLOWED
                rate = int(getattr(getattr(model, "config", None), "sampling_rate", 16000) or 16000)
                self._cache[lang] = _Loaded(model_id, model, tokenizer, allowed, rate)
                log.info("[tts] loaded %s for %s in %.2fs", model_id, lang, time.perf_counter() - t0)
            return self._cache[lang]

    def synthesize(self, text: str, lang: str) -> tuple[np.ndarray, int]:
        """Return (float32 mono waveform in [-1, 1], sampling rate)."""
        # Load first, and import under the engine lock: importing transformers on this thread while a
        # preload thread is mid-import yields a half-initialised module ("cannot import name 'set_seed'").
        eng = self._get(lang)
        with self._lock:
            import torch
            from transformers import set_seed

        chunks = [c for c in (normalize_text(s, eng.allowed) for s in split_sentences(text)) if c]
        if not chunks:
            raise OfflineTTSError(f"Nothing speakable in {text!r} after normalisation")
        pause = np.zeros(int(eng.sampling_rate * SENTENCE_PAUSE_S), dtype=np.float32)
        pieces: list[np.ndarray] = []
        with torch.inference_mode():
            for chunk in chunks:
                inputs = eng.tokenizer(chunk, return_tensors="pt")
                if inputs["input_ids"].shape[-1] == 0:
                    continue
                set_seed(SEED)  # VITS samples noise: a fixed seed makes the same text sound the same
                wav = eng.model(**inputs).waveform[0].cpu().numpy().astype(np.float32)
                if pieces:
                    pieces.append(pause)
                pieces.append(wav)
        if not pieces:
            raise OfflineTTSError(f"Nothing speakable in {text!r} for the {lang} tokenizer")
        return np.concatenate(pieces), eng.sampling_rate

    def preload(self, langs: tuple[str, ...] = LANGUAGES) -> None:
        """Load models now (e.g. in a background thread at app start) so a later fallback is instant."""
        for lang in langs:
            if is_available(lang, self.models_dir):
                self._get(lang)

    def synthesize_wav_bytes(self, text: str, lang: str) -> bytes:
        """Synthesize to an in-memory 16-bit PCM WAV (for direct playback)."""
        import io

        from scipy.io import wavfile

        audio, rate = self.synthesize(text, lang)
        buf = io.BytesIO()
        wavfile.write(buf, rate, (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16))
        return buf.getvalue()

    def synthesize_to_file(self, text: str, lang: str, output_path: str | os.PathLike[str]) -> str:
        from scipy.io import wavfile

        audio, rate = self.synthesize(text, lang)
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
        wavfile.write(out, rate, pcm)
        return str(out)


_default: OfflineTTS | None = None
_default_lock = threading.Lock()


def get_engine() -> OfflineTTS:
    global _default
    with _default_lock:
        if _default is None:
            _default = OfflineTTS()
        return _default


def synthesize_speech(text: str, lang: str, output_path: str) -> str:
    """Synthesize ``text`` in ``lang`` ("en" or "sn") fully offline and save a 16-bit WAV.

    Returns the path written. Raises ValueError for an unknown language and OfflineTTSError when the
    model is not downloaded or the text has nothing speakable.
    """
    return get_engine().synthesize_to_file(text, lang, output_path)


def is_loaded(lang: str) -> bool:
    """True when ``lang``'s model is already in memory (synthesis won't block on loading). Never loads."""
    eng = _default
    return eng is not None and (lang or "").strip().lower() in eng._cache
