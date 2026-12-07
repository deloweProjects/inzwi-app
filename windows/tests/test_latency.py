"""Speed between speech and brain: cached fixed replies, short first chunk, early acknowledgement."""

from __future__ import annotations

import logging

from src.core.contracts import LanguageMode
from src.speech import VoiceIO
from src.speech.voice import FIRST_CHUNK_MAX, split_sentences

EN, SN = LanguageMode.EN, LanguageMode.SN


def _counting_voice() -> tuple[VoiceIO, list[str]]:
    calls: list[str] = []

    def kokoro(text: str, lang: str) -> bytes:
        calls.append(text)
        return b"WAV:" + text.encode()

    return VoiceIO(None, player=lambda a, s: None, kokoro_synth=kokoro), calls


def test_prerendered_phrase_is_spoken_without_synthesis() -> None:
    voice, calls = _counting_voice()
    assert voice.prerender_phrases([("Google Chrome is open.", EN), ("", EN)]) == 1
    calls.clear()
    assert voice.synthesize("Google Chrome is open.", EN) == (b"WAV:Google Chrome is open.", ".wav")
    assert calls == [] and voice.last_tts_source == "kokoro"
    voice.synthesize("Something new.", EN)
    assert calls == ["Something new."]  # replies that aren't fixed are still synthesised


def test_robotic_bridge_voice_is_never_cached() -> None:
    voice = VoiceIO(None, player=lambda a, s: None, sapi_synth=lambda t, l: b"SAPI",
                    kokoro_synth=lambda t, l: None, offline_tts_synth=lambda t, l: None,
                    edge_tts_synth=lambda t, v: b"")
    assert voice.prerender_phrases([("Google Chrome is open.", EN)]) == 0


def test_long_first_sentence_is_split_at_its_first_clause() -> None:
    text = ("I checked your inbox, and there are three new emails from the university about exams. "
            "The first one is urgent.")
    parts = split_sentences(text)
    assert parts[0] == "I checked your inbox," and len(parts[0]) <= FIRST_CHUNK_MAX
    assert parts[1].startswith("and there are three") and parts[-1] == "The first one is urgent."
    assert split_sentences("Open the settings page and then scroll down to the privacy section now.") == [
        "Open the settings page and then scroll down to the privacy section now."]  # no clause: kept whole


def test_first_audio_time_is_measured() -> None:
    voice, _ = _counting_voice()
    voice.speak("Hello there, how are you today?", EN)
    assert isinstance(voice.last_first_audio_s, float) and voice.last_first_audio_s >= 0


def test_shona_turn_acknowledges_before_translating(caplog) -> None:
    from tests.test_main import make_app, plan

    app, *_ = make_app([plan("speak_only", None, reply="It is sunny.")])
    events: list[str] = []
    app.voice.acknowledge = lambda lang: events.append("ack") or True
    app.bridge.to_english = lambda text, lang: events.append("translate") or "what is the weather"
    app._apply_language(SN)
    with caplog.at_level(logging.INFO, logger="inzwi.main"):
        app.handle_command("mamiriro ekunze akamira sei")
    assert events[:2] == ["ack", "translate"] and events.count("ack") == 1
    assert any("[latency]" in r.message and "translate" in r.message for r in caplog.records)


def test_common_phrases_cover_quick_launch_replies() -> None:
    from tests.test_main import make_app

    app, *_ = make_app([])
    texts = [t for t, _ in app.common_phrases()]
    assert any(t.startswith("I've opened Google Chrome.") for t in texts) and all(texts)


# --------------------------------------------------------------------------- hedged translation
def _brain_with(replies: dict, monkeypatch):
    import time as _t
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from src.brain.online import client as cl

    monkeypatch.setattr(cl, "TRANSLATE_HEDGE_S", 0.05)
    calls: list[str] = []

    def create(model, **_kw):
        calls.append(model)
        delay, text = replies[model]
        _t.sleep(delay)
        if isinstance(text, Exception):
            raise text
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])

    oa = MagicMock()
    oa.chat.completions.create.side_effect = create
    brain = cl.CaimexClient(openai_client=oa, load_env=False)
    brain.translate_model, brain.translate_hedge_model = "fast", "hedge"
    return brain, calls


def test_slow_translation_is_hedged_with_a_second_model(monkeypatch) -> None:
    brain, calls = _brain_with({"fast": (1.0, "slow answer"), "hedge": (0.0, "Open my Gmail")}, monkeypatch)
    import time as _t
    s = _t.monotonic()
    assert brain.translate("Vhurai Gmail yangu", "sn", "en") == "Open my Gmail"
    assert _t.monotonic() - s < 0.6 and calls == ["fast", "hedge"]


def test_fast_translation_never_calls_the_hedge(monkeypatch) -> None:
    brain, calls = _brain_with({"fast": (0.0, "Open my Gmail"), "hedge": (0.0, "x")}, monkeypatch)
    assert brain.translate("Vhurai Gmail yangu", "sn", "en") == "Open my Gmail" and calls == ["fast"]


def test_translation_connection_error_means_offline(monkeypatch) -> None:
    class APIConnectionError(Exception):
        pass

    brain, calls = _brain_with({"fast": (0.0, APIConnectionError("down")), "hedge": (0.0, "x")}, monkeypatch)
    from src.core import netstate

    assert brain.translate("Vhurai Gmail yangu", "sn", "en") == "" and netstate.CAIMEX.is_down
