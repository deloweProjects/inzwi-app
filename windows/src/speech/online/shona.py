"""Shona, online.

STT: CAIMEx and the on-PC Shona Whisper run in parallel. CAIMEx is the better Shona recogniser, so
     its answer wins if it arrives within SHONA_RACE_S; otherwise the local transcript is used
     rather than keep the user waiting. While the local model is still loading: CAIMEx first.
TTS: CAIMEx TTS -> MMS-TTS Shona (edge-tts has no Shona voice; its Zulu voice mangled Shona).
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

from src.core.contracts import LanguageMode
from src.speech.offline import engines as local
from src.speech.online import engines as net
from src.speech.online.english import EnglishOnline
from src.speech.protocol import Engine

log = logging.getLogger("inzwi.voice")

SHONA_RACE_S = float(os.getenv("INZWI_SHONA_RACE_S", "3.0"))  # CAIMEx's head start over local Shona STT


class ShonaOnline(EnglishOnline):
    language = LanguageMode.SN
    stt_lang = "sn"

    def transcribe(self, voice: Any, wav: bytes) -> str:
        if not local.stt_ready(voice, self.stt_lang):
            return super().transcribe(voice, wav)  # CAIMEx first, then local
        voice.last_stt_source = None
        return self._race(voice, wav)

    def _race(self, voice: Any, wav: bytes) -> str:
        start = time.monotonic()
        done = threading.Event()
        box: dict[str, str] = {}

        def remote() -> None:
            try:
                box["text"] = net.caimex_stt(voice, wav)
            finally:
                done.set()

        threading.Thread(target=remote, name="inzwi-stt-caimex", daemon=True).start()
        heard = local.local_transcribe(voice, wav, self.stt_lang)
        if heard is not None and getattr(heard, "silent", False):
            voice.last_stt_source = "offline"
            return ""
        local_text = (getattr(heard, "text", "") or "") if heard is not None else ""
        wait = SHONA_RACE_S - (time.monotonic() - start) if local_text else voice.stt_timeout
        if done.wait(max(0.0, wait)) and box.get("text"):
            voice.last_stt_source = "caimex"
            log.info("[stt] CAIMEx won the Shona race in %.2f s", time.monotonic() - start)
            return box["text"]
        if local_text:
            voice.last_stt_source = "offline" if getattr(heard, "confident", False) else "offline-unsure"
            return local_text
        return ""

    def tts_chain(self, voice: Any) -> list[Engine]:
        return [net.CAIMEX_TTS, local.MMS_TTS]
