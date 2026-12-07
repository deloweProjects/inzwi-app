"""The contract every per-language speech protocol follows, and how one is picked.

    speech/
      online/<language>.py    used while CAIMEx (the internet) is reachable
      offline/<language>.py   used when it is not: only engines that run on this PC

A protocol owns both flows for one language in one mode:
  * ``transcribe(voice, wav)``  speech -> text (sets ``voice.last_stt_source``)
  * ``tts_chain(voice)``        text -> speech engines, tried in order

``voice`` is the VoiceIO facade: it owns the microphone, the speakers and the injected engines
(tests swap those), so a protocol stays a small, stateless recipe.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from src.core import netstate
from src.core.contracts import LanguageMode

ONLINE, OFFLINE = "online", "offline"

# synth(voice, text, language) -> (audio_bytes, suffix) | None ; ready(voice, language) -> bool
Synth = Callable[[Any, str, LanguageMode], "tuple[bytes, str] | None"]
Ready = Callable[[Any, LanguageMode], bool]


@dataclass(frozen=True)
class Engine:
    name: str
    synth: Synth
    ready: Ready


class SpeechProtocol:
    """Base protocol: hears nothing and has no voice. Subclasses fill in a language."""

    language: LanguageMode = LanguageMode.EN
    mode: str = OFFLINE

    @property
    def name(self) -> str:
        return f"{self.mode}/{self.language.value}"

    def transcribe(self, voice: Any, wav: bytes) -> str:
        voice.last_stt_source = None
        return ""

    def can_transcribe(self, voice: Any) -> bool:
        return False

    def tts_chain(self, voice: Any) -> list[Engine]:
        return []

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self.name}>"


def is_online(voice: Any) -> bool:
    """Online = the internet is reachable. With a CAIMEx client that is its circuit breaker; with no
    CAIMEx key, the internet can still serve edge-tts, so edge-tts's breaker decides."""
    if getattr(voice, "client", None) is not None:
        return not netstate.CAIMEX.is_down
    return not netstate.EDGE_TTS.is_down


def protocol_for(language: LanguageMode | None, online: bool) -> SpeechProtocol:
    """The protocol for ``language`` in the given mode. ``None`` = language not known: online,
    CAIMEx auto-detects it; offline, nothing can (each local model is for one language)."""
    from src.speech import offline as offline_pkg
    from src.speech import online as online_pkg

    if language is None:
        return online_pkg.AUTO if online else SpeechProtocol()
    table = online_pkg.PROTOCOLS if online else offline_pkg.PROTOCOLS
    return table.get(LanguageMode(language)) or table[LanguageMode.EN]
