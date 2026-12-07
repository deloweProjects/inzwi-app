"""Offline speech: used when there is no internet. Only engines that run on this PC.

Models: ``whisper_stt`` (EN/SN recognition), ``mms_tts`` (EN/SN voices), ``local_voices``
(Kokoro English voice, Windows SAPI voice). One protocol per language.
"""

from __future__ import annotations

from src.core.contracts import LanguageMode
from src.speech.offline.english import EnglishOffline
from src.speech.offline.ndebele import NdebeleOffline
from src.speech.offline.shona import ShonaOffline
from src.speech.protocol import SpeechProtocol

PROTOCOLS: dict[LanguageMode, SpeechProtocol] = {
    LanguageMode.EN: EnglishOffline(),
    LanguageMode.SN: ShonaOffline(),
    LanguageMode.ND: NdebeleOffline(),
}

__all__ = ["PROTOCOLS", "EnglishOffline", "ShonaOffline", "NdebeleOffline"]
