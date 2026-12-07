"""Shona, offline (no internet): everything runs on this PC.

STT: Whisper fine-tuned on Shona (CasperMuz/whisper-base-sna). It is weaker than CAIMEx, so the
     offline brain matches Shona against closed phrase tables rather than open text.
TTS: MMS-TTS Shona (VoiceIO falls back to the Windows English voice reading it phonetically).
"""

from __future__ import annotations

from typing import Any

from src.core.contracts import LanguageMode
from src.speech.offline import engines as local
from src.speech.protocol import OFFLINE, Engine, SpeechProtocol


class ShonaOffline(SpeechProtocol):
    language = LanguageMode.SN
    mode = OFFLINE
    stt_lang = "sn"

    def transcribe(self, voice: Any, wav: bytes) -> str:
        voice.last_stt_source = None
        return local.offline_transcript(voice, local.local_transcribe(voice, wav, self.stt_lang))

    def can_transcribe(self, voice: Any) -> bool:
        return local.stt_available(voice, self.stt_lang)

    def tts_chain(self, voice: Any) -> list[Engine]:
        return [local.MMS_TTS]
