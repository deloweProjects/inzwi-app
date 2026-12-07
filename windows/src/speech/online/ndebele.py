"""Ndebele, online. There is no on-PC Ndebele model, so both flows rely on the network.

STT: CAIMEx STT (auto-detect).
TTS: CAIMEx TTS -> edge-tts isiZulu voice (zu-ZA, close kin to Ndebele).
"""

from __future__ import annotations

from typing import Any

from src.core.contracts import LanguageMode
from src.speech.online import engines as net
from src.speech.protocol import ONLINE, Engine, SpeechProtocol


class NdebeleOnline(SpeechProtocol):
    language = LanguageMode.ND
    mode = ONLINE

    def transcribe(self, voice: Any, wav: bytes) -> str:
        voice.last_stt_source = None
        text = net.caimex_stt(voice, wav)
        if text:
            voice.last_stt_source = "caimex"
        return text

    def can_transcribe(self, voice: Any) -> bool:
        return True

    def tts_chain(self, voice: Any) -> list[Engine]:
        return [net.CAIMEX_TTS, net.EDGE_TTS]
