"""Network speech engines: CAIMEx speech-to-text / text-to-speech and Microsoft edge-tts.

Each engine function takes the VoiceIO facade first (it holds the CAIMEx client, timeouts and the
injectable edge-tts synth) and never raises: failures are logged, trip the service's circuit
breaker on connection errors, and return ``""`` / ``None`` so the next engine is tried.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
import threading
from typing import Any

from src.core import netstate
from src.core.contracts import LanguageMode
from src.speech.protocol import Engine

log = logging.getLogger("inzwi.voice")

EDGE_VOICE_EN = "en-ZA-LeahNeural"
EDGE_VOICE_ZU = "zu-ZA-ThandoNeural"


def edge_voice_for(language: LanguageMode) -> str:
    """edge-tts voice: English -> en-ZA-LeahNeural; Shona & Ndebele -> zu-ZA-ThandoNeural."""
    if language in (LanguageMode.SN, LanguageMode.ND):
        return os.getenv("EDGE_TTS_VOICE_ZU", EDGE_VOICE_ZU)
    return os.getenv("EDGE_TTS_VOICE_EN", EDGE_VOICE_EN)


def default_edge_tts_synth(text: str, voice: str) -> bytes:
    """Synthesize MP3 bytes with edge-tts (runs its asyncio API safely from any thread)."""
    import edge_tts  # lazy: optional dependency

    async def _run() -> bytes:
        out = bytearray()
        async for chunk in edge_tts.Communicate(text, voice).stream():
            if chunk.get("type") == "audio":
                out += chunk["data"]
        return bytes(out)

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_run())
    # Already inside an event loop (e.g. Qt+asyncio): run in a worker thread.
    result: dict[str, Any] = {}

    def worker() -> None:
        try:
            result["v"] = asyncio.run(_run())
        except Exception as exc:  # pragma: no cover
            result["e"] = exc

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    t.join(30)
    if "e" in result:
        raise result["e"]
    return result.get("v", b"")


# --------------------------------------------------------------------------- CAIMEx
def _listening_breaker(voice: Any) -> Any:
    """The listening provider's breaker (CAIMEx's unless the app handed in another provider's)."""
    return getattr(voice, "stt_breaker", None) or netstate.CAIMEX


def _speaking_breaker(voice: Any) -> Any:
    return getattr(voice, "tts_breaker", None) or netstate.CAIMEX


def caimex_ready(voice: Any, _language: LanguageMode | None = None) -> bool:
    return voice.client is not None and not _listening_breaker(voice).is_down


def _speaking_client(voice: Any) -> Any:
    return getattr(voice, "tts_client", None) or voice.client


def caimex_tts_ready(voice: Any, _language: LanguageMode | None = None) -> bool:
    return _speaking_client(voice) is not None and not _speaking_breaker(voice).is_down


def caimex_stt(voice: Any, wav_bytes: bytes) -> str:
    """CAIMEx STT with NO locked language (auto-detect EN/SN/ND). '' on failure."""
    if not caimex_ready(voice):
        return ""
    try:
        # Deliberately no `language=` argument so EN/SN/ND auto-detect works.
        resp = voice.client.audio.transcriptions.create(
            model=voice.stt_model,
            file=("speech.wav", io.BytesIO(wav_bytes), "audio/wav"),
            timeout=voice.stt_timeout,
        )
    except Exception as exc:
        log.warning("Online STT failed: %s", exc)
        _listening_breaker(voice).record_failure(exc)
        return ""
    _listening_breaker(voice).mark_up()
    text = getattr(resp, "text", None)
    if text is None:
        text = resp.get("text", "") if isinstance(resp, dict) else str(resp or "")
    return str(text).strip()


def speaking_model(voice: Any, language: LanguageMode) -> str:
    """The speaking model for this text: Shona and Ndebele go to the model that speaks them
    (``voice.tts_native_model``, which providers picks: CAIMEx's African-language voice by default),
    because an English voice reads Shona words with English sounds. English: ``voice.tts_model``."""
    native = getattr(voice, "tts_native_model", None)
    if native and language in (LanguageMode.SN, LanguageMode.ND):
        return native
    return voice.tts_model


def caimex_tts(voice: Any, text: str, language: LanguageMode) -> tuple[bytes, str] | None:
    if not caimex_tts_ready(voice):
        return None
    try:
        resp = _speaking_client(voice).audio.speech.create(
            model=speaking_model(voice, language),
            voice=voice.tts_voice,
            input=text,
            response_format="mp3",
            timeout=voice.tts_timeout,
        )
        audio = resp.read() if hasattr(resp, "read") else getattr(resp, "content", resp)
        if isinstance(audio, (bytes, bytearray)) and audio:
            _speaking_breaker(voice).mark_up()
            voice.last_tts_source = "caimex"
            return bytes(audio), ".mp3"
        raise ValueError("empty TTS audio")
    except Exception as exc:
        log.warning("Online TTS failed: %s", exc)
        _speaking_breaker(voice).record_failure(exc)
    return None


# --------------------------------------------------------------------------- edge-tts
def edge_ready(_voice: Any, _language: LanguageMode | None = None) -> bool:
    return not netstate.EDGE_TTS.is_down


def edge_tts(voice: Any, text: str, language: LanguageMode) -> tuple[bytes, str] | None:
    if netstate.EDGE_TTS.is_down:
        return None
    try:
        audio = voice.edge_tts_synth(text, edge_voice_for(language))
        if audio:
            netstate.EDGE_TTS.mark_up()
            voice.last_tts_source = "edge-tts"
            return bytes(audio), ".mp3"
    except Exception as exc:
        log.warning("edge-tts fallback failed: %s", exc)
        netstate.EDGE_TTS.record_failure(exc)
    return None


CAIMEX_TTS = Engine("caimex", caimex_tts, caimex_tts_ready)
EDGE_TTS = Engine("edge-tts", edge_tts, edge_ready)
