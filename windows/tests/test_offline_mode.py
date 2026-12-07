"""Offline mode: the network circuit breaker and every place that honours it."""

from __future__ import annotations

import socket
from unittest.mock import MagicMock

import httpx2 as httpx
import openai
import pytest

from src.core import netstate
from src.brain.online.client import OFFLINE_REPLY
from src.core.contracts import LanguageMode
from src.core.netstate import Breaker, is_connection_error
from src.speech.voice import VoiceIO
from tests.test_brain_voice import completion, make_client, plan_json, snapshot

REQ = httpx.Request("POST", "https://api.caimex.ai/v1/chat/completions")


def conn_error() -> Exception:
    try:
        try:
            raise httpx.ConnectError("getaddrinfo failed")
        except httpx.ConnectError as inner:
            raise openai.APIConnectionError(request=REQ) from inner
    except openai.APIConnectionError as exc:
        return exc


# --------------------------------------------------------------------------- classification
@pytest.mark.parametrize("exc", [
    conn_error(), openai.APIConnectionError(request=REQ), socket.gaierror(11001, "getaddrinfo failed"),
    ConnectionRefusedError(), OSError(10051, "unreachable"),
])
def test_connection_errors_trip(exc: Exception) -> None:
    if isinstance(exc, OSError) and not isinstance(exc, ConnectionError) and exc.errno == 10051:
        exc.winerror = 10051  # type: ignore[attr-defined]
    assert is_connection_error(exc)


@pytest.mark.parametrize("exc", [
    openai.APITimeoutError(request=REQ), TimeoutError("slow"), ValueError("bad json"),
    openai.InternalServerError("boom", response=httpx.Response(500, request=REQ), body=None),
    RuntimeError("x"),
])
def test_timeouts_and_http_errors_do_not_trip(exc: Exception) -> None:
    assert not is_connection_error(exc)


# --------------------------------------------------------------------------- breaker
def test_breaker_cooldown_probe_and_recovery() -> None:
    now = [100.0]
    events: list[tuple[str, bool]] = []
    b = Breaker("svc", cooldown=20, clock=lambda: now[0])
    b.listeners.append(lambda name, up: events.append((name, up)))
    assert not b.is_down
    assert b.record_failure(conn_error()) and b.is_down and b.seconds_left == 20
    now[0] += 19.9
    assert b.is_down
    now[0] += 0.2
    assert not b.is_down  # cooldown over: next call is a probe
    b.record_failure(conn_error())  # probe failed -> re-armed, no second "down" event
    assert b.is_down and events == [("svc", False)]
    b.mark_up()
    assert not b.is_down and events == [("svc", False), ("svc", True)]
    assert not b.record_failure(TimeoutError()) and not b.is_down


# --------------------------------------------------------------------------- CAIMEx brain
def test_connection_error_stops_after_first_attempt_and_answers_offline() -> None:
    client, mock = make_client(conn_error(), plan_json(reply="never"), plan_json(reply="never"))
    p = client.plan("summarize this page", snapshot(), LanguageMode.EN)
    assert p.reply == OFFLINE_REPLY and mock.chat.completions.create.call_count == 1
    assert netstate.CAIMEX.is_down


def test_offline_mode_skips_caimex_entirely() -> None:
    netstate.CAIMEX.mark_down("test")
    client, mock = make_client(plan_json(reply="online"))
    p = client.plan("summarize", snapshot(), LanguageMode.SN)
    assert mock.chat.completions.create.call_count == 0 and p.action == "speak_only"
    assert "CAIMEx" in p.reply  # localized Shona offline reply
    assert client.ask_text("x", "y", LanguageMode.EN) == "" and client.describe_image(b"PNG", "q", LanguageMode.EN) == ""
    assert mock.chat.completions.create.call_count == 0


def test_language_switch_still_works_in_offline_mode() -> None:
    netstate.CAIMEX.mark_down("test")
    client, _ = make_client()
    p = client.plan("Switch to Shona", snapshot(), LanguageMode.EN)
    assert p.new_language is LanguageMode.SN


def test_timeout_does_not_enter_offline_mode_and_success_recovers() -> None:
    client, mock = make_client(openai.APITimeoutError(request=REQ), plan_json(reply="Second model."))
    assert client.plan("click apply", snapshot(), LanguageMode.EN).reply == "Second model."
    assert not netstate.CAIMEX.is_down
    now = [0.0]
    netstate.CAIMEX._clock = lambda: now[0]  # type: ignore[attr-defined]
    try:
        netstate.CAIMEX.mark_down("x")
        now[0] = 1000  # cooldown elapsed -> probe goes through and succeeds
        mock.chat.completions.create.side_effect = [completion(plan_json(reply="Back online."))]
        assert client.plan("click apply", snapshot(), LanguageMode.EN).reply == "Back online."
        assert not netstate.CAIMEX.is_down
    finally:
        import time

        netstate.CAIMEX._clock = time.monotonic  # type: ignore[attr-defined]


# --------------------------------------------------------------------------- voice
def offline_voice(log: list, pc_voice: bool = True) -> tuple[VoiceIO, MagicMock]:
    mock = MagicMock()
    mock.audio.speech.create.side_effect = conn_error()
    mock.audio.transcriptions.create.side_effect = conn_error()

    def edge(t, v):
        log.append("edge")
        raise conn_error()

    def offline(t, lang):
        log.append("offline")
        return b"RIFFWAV" if pc_voice else None

    def kokoro(t, lang):
        log.append("kokoro")
        return b"RIFFWAV" if pc_voice else None

    return VoiceIO(mock, player=lambda a, s: log.append(s), edge_tts_synth=edge, offline_tts_synth=offline,
                   kokoro_synth=kokoro), mock


def test_pc_voice_never_touches_the_network() -> None:
    log: list = []
    voice, mock = offline_voice(log)
    voice.speak("Hello", LanguageMode.EN)
    assert log == ["kokoro", ".wav"] and mock.audio.speech.create.call_count == 0


def test_second_reply_skips_dead_services() -> None:
    log: list = []
    voice, mock = offline_voice(log, pc_voice=False)  # PC voice models not installed
    voice.speak("Hello", LanguageMode.EN)
    assert log == ["kokoro", "edge", "offline"] and netstate.CAIMEX.is_down and netstate.EDGE_TTS.is_down
    log.clear()
    voice.speak("Hello again", LanguageMode.EN)
    assert log == ["kokoro", "offline"]  # no CAIMEx, no edge-tts attempts
    assert mock.audio.speech.create.call_count == 1


def test_stt_skipped_in_offline_mode() -> None:
    log: list = []
    voice, mock = offline_voice(log)
    assert voice.transcribe(b"RIFF") == "" and netstate.CAIMEX.is_down
    assert voice.transcribe(b"RIFF") == "" and mock.audio.transcriptions.create.call_count == 1


def test_edge_breaker_independent_of_caimex() -> None:
    netstate.EDGE_TTS.mark_down("x")
    mock = MagicMock()
    mock.audio.speech.create.return_value = MagicMock(read=lambda: b"CAIMEX")
    voice = VoiceIO(mock, player=lambda a, s: None)
    assert voice.synthesize("Hi", LanguageMode.EN) == (b"CAIMEX", ".mp3")


# --------------------------------------------------------------------------- app
def test_push_to_talk_while_offline_says_type_instead() -> None:
    from tests.test_main import make_app

    app, hud, voice, reader, brain = make_app([], transcript="")
    app.english_voice_only = False  # native-language replies (INZWI_SPEAK_LANGUAGE=native)
    netstate.CAIMEX.mark_down("x")
    app.on_language_change(LanguageMode.SN)
    pressed, released = hud.cb["ptt"]
    pressed(); released()
    assert "nyorai" in voice.spoken[-1][0] and voice.earcons[-1] == "error"
