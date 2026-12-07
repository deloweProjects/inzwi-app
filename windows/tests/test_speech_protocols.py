"""Speech module routing: online vs offline, one protocol per language."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from src.core import netstate
from src.core.contracts import LanguageMode
from src.speech import OFFLINE, ONLINE, VoiceIO, protocol_for
from src.speech.offline import NdebeleOffline, ShonaOffline
from src.speech.online import AutoDetectOnline, EnglishOnline, NdebeleOnline, ShonaOnline


def test_each_language_has_an_online_and_an_offline_protocol() -> None:
    for lang in LanguageMode:
        on, off = protocol_for(lang, True), protocol_for(lang, False)
        assert (on.mode, on.language) == (ONLINE, lang)
        assert (off.mode, off.language) == (OFFLINE, lang)
    assert isinstance(protocol_for(LanguageMode.SN, True), ShonaOnline)
    assert isinstance(protocol_for(LanguageMode.ND, False), NdebeleOffline)
    assert isinstance(protocol_for(None, True), AutoDetectOnline)


def _client(text: str) -> MagicMock:
    client = MagicMock()
    client.audio.transcriptions.create.return_value = SimpleNamespace(text=text)
    return client


def test_voice_switches_to_offline_protocols_when_caimex_is_down() -> None:
    voice = VoiceIO(_client("hi"))
    assert voice.is_online() and isinstance(voice.protocol(LanguageMode.EN), EnglishOnline)
    netstate.CAIMEX.mark_down("test")
    assert not voice.is_online() and isinstance(voice.protocol(LanguageMode.SN), ShonaOffline)


def test_offline_shona_uses_only_the_local_model() -> None:
    client = _client("from caimex")
    heard = SimpleNamespace(text="vhura chrome", confidence=-2.0, confident=False, silent=False)
    voice = VoiceIO(client, offline_stt=lambda wav, lang: heard)
    netstate.CAIMEX.mark_down("test")
    assert voice.transcribe(b"WAV", LanguageMode.SN) == "vhura chrome"
    assert voice.last_stt_source == "offline-unsure"
    client.audio.transcriptions.create.assert_not_called()


def test_ndebele_online_asks_caimex_and_offline_hears_nothing() -> None:
    client = _client("Salibonani")
    voice = VoiceIO(client, offline_stt=lambda wav, lang: None)
    assert isinstance(voice.protocol(LanguageMode.ND), NdebeleOnline)
    assert voice.transcribe(b"WAV", LanguageMode.ND) == "Salibonani"
    netstate.CAIMEX.mark_down("test")
    assert voice.transcribe(b"WAV", LanguageMode.ND) == ""
    assert not voice.can_transcribe_offline(LanguageMode.ND)


def test_offline_tts_chain_has_no_network_engines() -> None:
    voice = VoiceIO(None)
    for lang in LanguageMode:
        names = {e.name for e in protocol_for(lang, False).tts_chain(voice)}
        assert not names & {"caimex", "edge-tts"}
