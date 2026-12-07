"""Language not known yet, online: let CAIMEx STT auto-detect English / Shona / Ndebele.

No local model is run (we wouldn't know which one to pick). Speaking always has a language, so
the TTS chain is English's.
"""

from __future__ import annotations

from typing import Any

from src.speech.online import engines as net
from src.speech.online.english import EnglishOnline


class AutoDetectOnline(EnglishOnline):
    @property
    def name(self) -> str:
        return "online/auto"

    def transcribe(self, voice: Any, wav: bytes) -> str:
        voice.last_stt_source = None
        text = net.caimex_stt(voice, wav)
        if text:
            voice.last_stt_source = "caimex"
        return text
