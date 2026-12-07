"""On-PC speech engines: Whisper STT, Kokoro / MMS-TTS voices and the Windows built-in (SAPI) voice.

Nothing here touches the network. The heavy models (torch, transformers, onnx) are imported
lazily, so importing this module is cheap. The ``default_*`` callables are what VoiceIO uses
unless a test injects its own engine; the ``*_ready`` checks let routing skip a model that is
still loading at startup instead of waiting ~15 s for torch.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from src.core.contracts import LanguageMode
from src.speech.protocol import Engine

log = logging.getLogger("inzwi.voice")

# Languages with on-PC models (Ndebele has none: it is online-only).
OFFLINE_SPEECH_LANGS = {LanguageMode.EN: "en", LanguageMode.SN: "sn"}
KOKORO_WAIT_S = float(os.getenv("INZWI_KOKORO_WAIT_S", "8"))


# --------------------------------------------------------------------------- default engines
def default_offline_stt(wav: bytes, lang: str) -> Any:
    """Transcript from the local Whisper models, or None when they aren't installed/downloaded."""
    from src.speech.offline import whisper_stt  # lazy: torch + transformers are optional

    if not whisper_stt.is_available(lang):
        return None
    return whisper_stt.get_engine().transcribe(wav, lang)


def default_offline_tts_synth(text: str, lang: str) -> bytes | None:
    """WAV bytes from the local MMS-TTS models, or None when they aren't installed/downloaded."""
    from src.speech.offline import mms_tts  # lazy: torch + transformers are optional (requirements-tts.txt)

    if not mms_tts.is_available(lang):
        return None
    return mms_tts.get_engine().synthesize_wav_bytes(text, lang)


def default_sapi_synth(text: str, lang: str) -> bytes | None:
    from src.speech.offline.local_voices import sapi_synth

    return sapi_synth(text, lang)


def default_kokoro_synth(text: str, lang: str) -> bytes | None:
    from src.speech.offline.local_voices import kokoro_synth

    return kokoro_synth(text, lang)


# --------------------------------------------------------------------------- Whisper (STT)
def stt_ready(voice: Any, lang: str) -> bool:
    """The local Whisper model for ``lang`` is loaded (so a transcription won't wait for torch)."""
    if voice.offline_stt is not default_offline_stt:
        return True  # injected engine (tests)
    try:
        from src.speech.offline import whisper_stt

        return whisper_stt.is_loaded(lang)
    except Exception:
        return False


def stt_available(voice: Any, lang: str) -> bool:
    """A local Whisper model for ``lang`` is installed (it may still need loading)."""
    if voice.offline_stt is not default_offline_stt:
        return True
    try:
        from src.speech.offline import whisper_stt

        return whisper_stt.is_available(lang)
    except Exception:
        return False


def local_transcribe(voice: Any, wav: bytes, lang: str) -> Any:
    """Run the on-PC recogniser; the Transcript (text, confidence, silent) or None. Never raises."""
    try:
        local = voice.offline_stt(wav, lang)
    except Exception as exc:
        log.warning("on-PC speech recognition failed: %s", exc)
        return None
    if local is not None and not getattr(local, "silent", False):
        log.info("[stt] local %s (%.2fs, confidence %.2f): %s", lang, getattr(local, "seconds", 0.0),
                 getattr(local, "confidence", 0.0), getattr(local, "text", ""))
    return local


def offline_transcript(voice: Any, local: Any) -> str:
    """Use a local transcript as the final answer (no CAIMEx to double-check it)."""
    if local is None:
        return ""
    if getattr(local, "silent", False):
        voice.last_stt_source = "offline"
        return ""
    text = getattr(local, "text", "") or ""
    if text:
        voice.last_stt_source = "offline" if getattr(local, "confident", False) else "offline-unsure"
    return text


# --------------------------------------------------------------------------- Kokoro (English voice)
def kokoro_ready(voice: Any, _language: LanguageMode | None = None) -> bool:
    if voice.kokoro_synth is not default_kokoro_synth:
        return True  # injected engine (tests)
    try:
        from src.speech.offline import local_voices

        return local_voices.kokoro_is_loaded()
    except Exception:
        return False


def await_kokoro(voice: Any) -> None:
    """Universal voice: if Kokoro is installed but still loading (~3 s after start), wait for it
    (up to KOKORO_WAIT_S) rather than speak in a different voice."""
    if voice.kokoro_synth is not default_kokoro_synth:
        return
    try:
        from src.speech.offline import local_voices

        if not local_voices.kokoro_is_loaded() and local_voices.kokoro_available():
            if not local_voices.kokoro_wait(KOKORO_WAIT_S):
                log.warning("Kokoro voice not ready after %.0f s: using a fallback voice", KOKORO_WAIT_S)
    except Exception as exc:
        log.debug("waiting for Kokoro failed: %s", exc)


def kokoro(voice: Any, text: str, language: LanguageMode) -> tuple[bytes, str] | None:
    if language is not LanguageMode.EN:
        return None
    try:
        audio = voice.kokoro_synth(text, "en")
    except Exception as exc:
        log.warning("Kokoro voice failed: %s", exc)
        return None
    if audio:
        voice.last_tts_source = "kokoro"
        return bytes(audio), ".wav"
    return None


# --------------------------------------------------------------------------- MMS-TTS (EN / SN voices)
def mms_ready(voice: Any, language: LanguageMode) -> bool:
    if voice.offline_tts_synth is not default_offline_tts_synth:
        return True  # injected engine (tests)
    lang = OFFLINE_SPEECH_LANGS.get(language)
    try:
        from src.speech.offline import mms_tts

        return lang is not None and mms_tts.is_loaded(lang)
    except Exception:
        return False


def mms(voice: Any, text: str, language: LanguageMode) -> tuple[bytes, str] | None:
    lang = OFFLINE_SPEECH_LANGS.get(language)
    if lang is None:
        return None
    try:
        audio = voice.offline_tts_synth(text, lang)
        if audio:
            voice.last_tts_source = "offline"
            return bytes(audio), ".wav"
    except Exception as exc:
        log.warning("offline TTS fallback failed: %s", exc)
    return None


# --------------------------------------------------------------------------- Windows SAPI voice
def sapi(voice: Any, text: str, language: LanguageMode, any_language: bool = False) -> tuple[bytes, str] | None:
    """Instant robotic English voice: the bridge while models load, and the last resort."""
    if language is not LanguageMode.EN and not any_language:
        return None  # Windows' built-in voices are English only: not a bridge for Shona
    try:
        audio = voice.sapi_synth(text, "en")
    except Exception as exc:
        log.warning("SAPI voice failed: %s", exc)
        return None
    if audio:
        voice.last_tts_source = "sapi"
        return bytes(audio), ".wav"
    return None


KOKORO = Engine("kokoro", kokoro, kokoro_ready)
MMS_TTS = Engine("offline", mms, mms_ready)
