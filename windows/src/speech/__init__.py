"""Speech: everything Inzwi hears and says, kept apart from the brain.

    speech/
      voice.py          VoiceIO: microphone, speakers, earcons, acknowledgements. Routes every
                        STT / TTS call to the protocol for (mode, language).
      protocol.py       the protocol contract + ``protocol_for(language, online)``
      online/           internet up (CAIMEx reachable)
        english.py  shona.py  ndebele.py    one protocol per language (STT + TTS flows)
        engines.py      CAIMEx STT/TTS, edge-tts
      offline/          no internet: on-PC engines only
        english.py  shona.py  ndebele.py
        engines.py      Whisper / Kokoro / MMS-TTS / SAPI wrappers
        whisper_stt.py  mms_tts.py  local_voices.py   the local models themselves

Flow:  mic -> VoiceIO.transcribe -> protocol (online|offline, language) -> text
            -> (language.Interpreter: English for the brain) -> brain -> reply -> VoiceIO.speak
"""

from __future__ import annotations

from src.speech.online.engines import EDGE_VOICE_EN, EDGE_VOICE_ZU, edge_voice_for
from src.speech.protocol import OFFLINE, ONLINE, SpeechProtocol, is_online, protocol_for
from src.speech.voice import VoiceIO
from src.core import netstate as _netstate


def local_speech_available() -> bool:
    """Any natural on-PC voice installed (cheap: file checks, no torch import)."""
    try:
        from src.speech.offline import local_voices

        if local_voices.kokoro_available():
            return True
    except Exception:
        pass
    try:
        from src.speech.offline import mms_tts

        return any(mms_tts.is_available(lang) for lang in ("en", "sn"))
    except Exception:
        return False


_netstate.register_local_speech(local_speech_available)  # BASIC vs MINIMAL offline mode

__all__ = [
    "VoiceIO", "SpeechProtocol", "protocol_for", "is_online", "ONLINE", "OFFLINE",
    "edge_voice_for", "EDGE_VOICE_EN", "EDGE_VOICE_ZU",
]
