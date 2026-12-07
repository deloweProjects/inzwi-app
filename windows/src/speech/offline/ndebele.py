"""Ndebele, offline (no internet). There is no on-PC Ndebele model yet.

STT: none: Inzwi says it can't hear Ndebele offline (main.py picks the reply).
TTS: none of its own; VoiceIO's last resort is the Windows English voice reading it phonetically.

To add offline Ndebele later, fill in transcribe / tts_chain with a local model here.
"""

from __future__ import annotations

from typing import Any

from src.core.contracts import LanguageMode
from src.speech.protocol import OFFLINE, Engine, SpeechProtocol


class NdebeleOffline(SpeechProtocol):
    language = LanguageMode.ND
    mode = OFFLINE

    def transcribe(self, voice: Any, wav: bytes) -> str:
        voice.last_stt_source = None
        return ""

    def can_transcribe(self, voice: Any) -> bool:
        return False

    def tts_chain(self, voice: Any) -> list[Engine]:
        return []
