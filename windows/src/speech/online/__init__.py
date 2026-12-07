"""Online speech: used while the internet (CAIMEx) is reachable. One protocol per language.

Also home of the language bridge (``translate``): whatever language the user speaks, their words
are translated to English for the brain.
"""

from __future__ import annotations

from src.core.contracts import LanguageMode
from src.speech.online.auto import AutoDetectOnline
from src.speech.online.english import EnglishOnline
from src.speech.online.ndebele import NdebeleOnline
from src.speech.online.shona import ShonaOnline
from src.speech.protocol import SpeechProtocol

PROTOCOLS: dict[LanguageMode, SpeechProtocol] = {
    LanguageMode.EN: EnglishOnline(),
    LanguageMode.SN: ShonaOnline(),
    LanguageMode.ND: NdebeleOnline(),
}
AUTO: SpeechProtocol = AutoDetectOnline()  # language not known: CAIMEx auto-detects it

__all__ = ["PROTOCOLS", "AUTO", "EnglishOnline", "ShonaOnline", "NdebeleOnline", "AutoDetectOnline"]
