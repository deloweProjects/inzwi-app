"""English, offline (no internet): everything runs on this PC.

STT: Whisper base.en; an unsure transcript is still used (there is no CAIMEx to double-check).
TTS: Kokoro -> MMS-TTS English (VoiceIO adds the Windows voice as the bridge / last resort).
"""

from __future__ import annotations

from typing import Any

from src.core.contracts import LanguageMode
from src.speech.offline import engines as local
from src.speech.protocol import OFFLINE, Engine, SpeechProtocol


class EnglishOffline(SpeechProtocol):
    language = LanguageMode.EN
    mode = OFFLINE
    stt_lang = "en"

    def transcribe(self, voice: Any, wav: bytes) -> str:
        voice.last_stt_source = None
        return local.offline_transcript(voice, local.local_transcribe(voice, wav, self.stt_lang))

    def can_transcribe(self, voice: Any) -> bool:
        return local.stt_available(voice, self.stt_lang)

    def tts_chain(self, voice: Any) -> list[Engine]:
        return [local.KOKORO, local.MMS_TTS]
