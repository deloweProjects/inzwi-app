"""Extra local speech engines used by voice_io's routing.

* Windows SAPI (built into every Windows install): instant, robotic, English-only voices. Used as the
  bridge voice while the natural local voices are still loading, and as the last resort when nothing
  else works (MINIMAL mode).
* Kokoro-82M (ONNX, CPU): the natural local English voice, first in the English chain.
"""

from __future__ import annotations

import io
import os
import logging
import threading
import wave
from pathlib import Path

log = logging.getLogger("inzwi.engines")

SAPI_RATE = 22050
_SAFT_22K_16BIT_MONO = 18
_sapi_local = threading.local()


def _sapi_voice() -> object:
    """One SpVoice per thread (COM objects are apartment-bound)."""
    voice = getattr(_sapi_local, "voice", None)
    if voice is None:
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitialize()
        except OSError:
            pass  # already initialised on this thread
        voice = comtypes.client.CreateObject("SAPI.SpVoice")
        _sapi_local.voice = voice
    return voice


def sapi_available() -> bool:
    try:
        import importlib.util

        return importlib.util.find_spec("comtypes") is not None
    except Exception:  # pragma: no cover
        return False


def sapi_synth(text: str, lang: str = "en") -> bytes | None:
    """WAV bytes from the Windows built-in voice (English voices only). None if SAPI is unavailable."""
    if lang != "en" or not text.strip() or not sapi_available():
        return None
    try:
        import comtypes.client

        voice = _sapi_voice()
        stream = comtypes.client.CreateObject("SAPI.SpMemoryStream")
        fmt = comtypes.client.CreateObject("SAPI.SpAudioFormat")
        fmt.Type = _SAFT_22K_16BIT_MONO
        stream.Format = fmt
        voice.AudioOutputStream = stream
        voice.Speak(text, 0)
        pcm = bytes(stream.GetData())
    except Exception as exc:
        log.warning("SAPI voice failed: %s", exc)
        return None
    if not pcm:
        return None
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAPI_RATE)
        w.writeframes(pcm)
    return buf.getvalue()


# --------------------------------------------------------------------------- Kokoro-82M (English)
# Natural English voice that runs on the CPU via ONNX (kokoro-onnx, Apache-2.0 weights).
# Files: models/kokoro/kokoro-v1.0.int8.onnx + voices-v1.0.bin (scripts/download_speech_models.py).
KOKORO_DIR = Path(os.getenv("INZWI_KOKORO_DIR", Path(__file__).resolve().parents[3] / "models" / "kokoro"))
KOKORO_MODEL = "kokoro-v1.0.int8.onnx"
KOKORO_VOICES = "voices-v1.0.bin"
KOKORO_VOICE = os.getenv("INZWI_KOKORO_VOICE", "af_heart")
KOKORO_SPEED = float(os.getenv("INZWI_KOKORO_SPEED", "1.05"))
_kokoro: object | None = None
_kokoro_lock = threading.Lock()


def kokoro_available() -> bool:
    if os.getenv("INZWI_KOKORO", "1") == "0":
        return False
    try:
        import importlib.util

        return (importlib.util.find_spec("kokoro_onnx") is not None
                and (KOKORO_DIR / KOKORO_MODEL).exists() and (KOKORO_DIR / KOKORO_VOICES).exists())
    except Exception:  # pragma: no cover
        return False


def kokoro_is_loaded() -> bool:
    return _kokoro is not None


def kokoro_preload() -> bool:
    """Load the model (about 1-2 s; run off the GUI thread). False if not installed."""
    global _kokoro
    if _kokoro is not None:
        return True
    if not kokoro_available():
        return False
    with _kokoro_lock:
        if _kokoro is None:
            try:
                from kokoro_onnx import Kokoro

                model = Kokoro(str(KOKORO_DIR / KOKORO_MODEL), str(KOKORO_DIR / KOKORO_VOICES))
                try:  # the first inference is ~4x slower: pay it here, not on the first reply
                    model.create("Ready.", voice=KOKORO_VOICE, speed=KOKORO_SPEED, lang="en-us")
                except Exception as exc:
                    log.debug("Kokoro warm-up failed: %s", exc)
                _kokoro = model
            except Exception as exc:
                log.warning("Kokoro voice failed to load: %s", exc)
                return False
    return True


_kokoro_thread: threading.Thread | None = None
_kokoro_start_lock = threading.Lock()


def kokoro_wait(timeout: float) -> bool:
    """Block until Kokoro is loaded (starting the load if nobody has), at most ``timeout`` s.
    False if it isn't installed, failed, or is still loading at the deadline."""
    global _kokoro_thread
    if _kokoro is not None:
        return True
    if not kokoro_available():
        return False
    with _kokoro_start_lock:
        if _kokoro_thread is None or not _kokoro_thread.is_alive():
            _kokoro_thread = threading.Thread(target=kokoro_preload, name="kokoro-load", daemon=True)
            _kokoro_thread.start()
    _kokoro_thread.join(timeout)
    return _kokoro is not None


def kokoro_synth(text: str, lang: str = "en") -> bytes | None:
    """WAV bytes from Kokoro (English only). None if it isn't installed or fails."""
    if lang != "en" or not text.strip() or not kokoro_preload():
        return None
    try:
        import numpy as np

        samples, rate = _kokoro.create(text, voice=KOKORO_VOICE, speed=KOKORO_SPEED, lang="en-us")  # type: ignore[attr-defined]
        pcm = (np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0) * 32767).astype(np.int16).tobytes()
    except Exception as exc:
        log.warning("Kokoro voice failed: %s", exc)
        return None
    if not pcm:
        return None
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(rate))
        w.writeframes(pcm)
    return buf.getvalue()
