"""Speech-out routing while local models load (fast startup), and the Windows SAPI bridge voice."""

from __future__ import annotations

import sys
from unittest.mock import MagicMock

import pytest

from src.core import netstate
from src.speech import voice as vio
from src.core.contracts import LanguageMode
from src.speech.offline.local_voices import sapi_synth
from src.speech.voice import VoiceIO


def build(monkeypatch: pytest.MonkeyPatch, *, loaded: bool, caimex: bool, sapi: bool, log: list) -> VoiceIO:
    def offline(text: str, lang: str) -> bytes:
        log.append(("offline", lang))
        return b"MMS"

    def sapi_fn(text: str, lang: str) -> bytes | None:
        log.append(("sapi", lang))
        return b"SAPI" if sapi else None

    monkeypatch.setattr("src.speech.offline.engines.default_offline_tts_synth", offline)  # the real default path, not injected
    monkeypatch.setattr("src.speech.offline.mms_tts.is_loaded", lambda lang: loaded)
    mock = MagicMock()
    if caimex:
        mock.audio.speech.create.return_value = MagicMock(read=lambda: b"CAIMEX")
    else:
        netstate.CAIMEX.mark_down("test")
    netstate.EDGE_TTS.mark_down("test")
    return VoiceIO(mock, player=lambda a, s: log.append(("play", a)), sapi_synth=sapi_fn)


def test_still_loading_online_uses_caimex_without_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    log: list = []
    voice = build(monkeypatch, loaded=False, caimex=True, sapi=True, log=log)
    voice.speak("Inzwi is ready.", LanguageMode.EN)
    assert log == [("play", b"CAIMEX")] and voice.last_tts_source == "caimex"


def test_still_loading_offline_bridges_with_windows_voice(monkeypatch: pytest.MonkeyPatch) -> None:
    log: list = []
    voice = build(monkeypatch, loaded=False, caimex=False, sapi=True, log=log)
    voice.speak("Inzwi is ready.", LanguageMode.EN)
    assert log == [("sapi", "en"), ("play", b"SAPI")] and voice.last_tts_source == "sapi"


def test_no_bridge_voice_then_waits_for_local_model(monkeypatch: pytest.MonkeyPatch) -> None:
    log: list = []
    voice = build(monkeypatch, loaded=False, caimex=False, sapi=False, log=log)
    voice.speak("Inzwi is ready.", LanguageMode.EN)
    assert log == [("sapi", "en"), ("offline", "en"), ("play", b"MMS")]


def test_loaded_local_voice_comes_first(monkeypatch: pytest.MonkeyPatch) -> None:
    log: list = []
    voice = build(monkeypatch, loaded=True, caimex=True, sapi=True, log=log)
    voice.speak("Hello.", LanguageMode.EN)
    assert log == [("offline", "en"), ("play", b"MMS")] and voice.last_tts_source == "offline"


@pytest.mark.usefixtures("per_language_voice")
def test_shona_never_uses_the_english_windows_voice(monkeypatch: pytest.MonkeyPatch) -> None:
    log: list = []
    voice = build(monkeypatch, loaded=False, caimex=False, sapi=True, log=log)
    voice.speak("Mhoro.", LanguageMode.SN)
    assert ("sapi", "en") not in log and log[-1] == ("play", b"MMS")


def test_windows_voice_is_last_resort_when_everything_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    log: list = []
    monkeypatch.setattr("src.speech.offline.mms_tts.is_loaded", lambda lang: True)
    netstate.CAIMEX.mark_down("x")
    netstate.EDGE_TTS.mark_down("x")
    voice = VoiceIO(None, player=lambda a, s: log.append(a), offline_tts_synth=lambda t, l: None,
                    sapi_synth=lambda t, l: b"SAPI")
    voice.speak("Hello.", LanguageMode.EN)
    assert log == [b"SAPI"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows SAPI")
def test_real_sapi_renders_wav() -> None:
    wav = sapi_synth("Hello from Inzwi.", "en")
    assert wav is not None and wav[:4] == b"RIFF" and len(wav) > 20000
    assert sapi_synth("Mhoro", "sn") is None and sapi_synth("   ", "en") is None


# ---------------------------------------------------------------- the user's voice pick (src/providers)

def _picky_voice(pick: str, log: list) -> VoiceIO:
    def kokoro(text, lang):
        log.append("kokoro")
        return b"RIFFkokoro"

    def mms(text, lang):
        log.append("mms")
        return b"RIFFmms"

    def sapi(text, lang):
        log.append("sapi")
        return b"RIFFsapi"

    return VoiceIO(None, player=lambda a, s: None, kokoro_synth=kokoro, offline_tts_synth=mms, sapi_synth=sapi,
                   voice_pick=pick)


def test_the_offline_voice_pick_goes_first(monkeypatch):
    from src.speech.offline import engines as local

    monkeypatch.setattr(vio, "UNIVERSAL_VOICE", False)
    monkeypatch.setattr(local, "kokoro_ready", lambda v, l=None: True)
    monkeypatch.setattr(local, "mms_ready", lambda v, l=None: True)
    for pick, first in (("sapi", "sapi"), ("mms", "mms"), ("kokoro", "kokoro"), ("", "kokoro")):
        log: list = []
        voice = _picky_voice(pick, log)
        voice.synthesize("Hello there.", LanguageMode.EN)
        assert log and log[0] == first, (pick, log)


def test_set_connections_switches_providers_and_clears_old_voice_phrases():
    voice = VoiceIO("caimex-client", player=lambda a, s: None)
    voice._phrase_cache[(LanguageMode.EN, "Hi")] = (b"x", ".wav", "kokoro")
    stt_b, tts_b = netstate.Breaker("caimex"), netstate.Breaker("openai")
    voice.set_connections("caimex-client", tts_client="openai-client", tts_model="tts-1", tts_voice="nova",
                          stt_breaker=stt_b, tts_breaker=tts_b, voice_pick="sapi")
    assert (voice.tts_client, voice.tts_model, voice.tts_voice, voice.voice_pick) == ("openai-client", "tts-1", "nova", "sapi")
    assert voice.tts_breaker is tts_b and not voice._phrase_cache


def test_speaking_provider_failures_trip_its_own_breaker_not_caimex():
    from src.speech.online import engines as net

    failing = MagicMock()
    failing.audio.speech.create.side_effect = RuntimeError("openai down")
    own = netstate.Breaker("openai")
    voice = VoiceIO(MagicMock(), tts_client=failing, tts_breaker=own, player=lambda a, s: None)
    seen = []
    own.record_failure = lambda exc: seen.append(exc) or False
    assert net.caimex_tts(voice, "Hi", LanguageMode.EN) is None
    assert seen and not netstate.CAIMEX.is_down
