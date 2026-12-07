"""English, online.

STT: on-PC Whisper (base.en) answers first; if it is unsure or still loading, CAIMEx STT decides.
     If CAIMEx then fails, the unsure local guess is still better than nothing.
TTS: Kokoro (natural, on-PC) -> edge-tts -> MMS-TTS -> CAIMEx TTS.
"""

from __future__ import annotations

from typing import Any

from src.core.contracts import LanguageMode
from src.speech.offline import engines as local
from src.speech.online import engines as net
from src.speech.protocol import ONLINE, Engine, SpeechProtocol


class EnglishOnline(SpeechProtocol):
    language = LanguageMode.EN
    mode = ONLINE
    stt_lang = "en"

    def transcribe(self, voice: Any, wav: bytes) -> str:
        voice.last_stt_source = None
        if not local.stt_ready(voice, self.stt_lang):
            # Local model still loading at startup: it would wait for torch (~10 s);
            # CAIMEx answers in ~1-2 s.
            text = net.caimex_stt(voice, wav)
            if text:
                voice.last_stt_source = "caimex"
                return text
        return self._local_then_caimex(voice, wav)

    def _local_then_caimex(self, voice: Any, wav: bytes) -> str:
        heard = local.local_transcribe(voice, wav, self.stt_lang)
        if heard is not None:
            if getattr(heard, "silent", False):
                voice.last_stt_source = "offline"
                return ""  # nothing said: no need to ask CAIMEx
            if heard.confident:
                voice.last_stt_source = "offline"
                return heard.text
        text = net.caimex_stt(voice, wav)
        if text:
            voice.last_stt_source = "caimex"
            return text
        if heard is not None and heard.text:
            voice.last_stt_source = "offline-unsure"  # CAIMEx unreachable: an unsure guess beats nothing
            return heard.text
        return ""

    def can_transcribe(self, voice: Any) -> bool:
        return True

    def tts_chain(self, voice: Any) -> list[Engine]:
        return [local.KOKORO, net.EDGE_TTS, local.MMS_TTS, net.CAIMEX_TTS]
