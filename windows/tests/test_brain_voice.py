"""Tests for prompts.py, caimex_client.py, voice_io.py. Owner: Cloud Agent.

All CAIMEx calls are mocked; no network, mic or speakers needed.
"""

from __future__ import annotations

import io
import json
import wave
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.core import netstate, prompts
from src.brain.online.client import OFFLINE_REPLY, CaimexClient
from src.core.contracts import (
    REDACTED_PLACEHOLDER,
    ActionPlan,
    Brain,
    LanguageMode,
    ModelTier,
    RiskLevel,
    ScreenSnapshot,
    UIElement,
    Voice,
)
from src.speech.voice import EDGE_VOICE_EN, EDGE_VOICE_ZU, VoiceIO, edge_voice_for

# --------------------------------------------------------------------------- #
# Fixtures / helpers
# --------------------------------------------------------------------------- #


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for k in (
        "CAIMEX_API_KEY", "CAIMEX_FAST_MODEL", "CAIMEX_REASONING_MODEL",
        "CAIMEX_FAST_FALLBACK_MODELS", "CAIMEX_REASONING_FALLBACK_MODELS",
        "CAIMEX_FAST_ROUTING_POLICY", "CAIMEX_REASONING_ROUTING_POLICY",
    ):
        monkeypatch.delenv(k, raising=False)


def snapshot() -> ScreenSnapshot:
    return ScreenSnapshot(
        window_title="NUST e-Learning — Application Form",
        elements=[
            UIElement("0", "Apply", "ButtonControl", (0, 0, 10, 10)),
            UIElement("1", "Submit application", "ButtonControl", (0, 0, 10, 10)),
            UIElement("2", "Student number", "EditControl", (0, 0, 10, 10)),
            UIElement("3", REDACTED_PLACEHOLDER, "EditControl", (0, 0, 10, 10), is_sensitive=True),
            UIElement("4", "Pay fees", "HyperlinkControl", (0, 0, 10, 10)),
            UIElement("5", "Delete draft", "ButtonControl", (0, 0, 10, 10)),
        ],
        page_text="Applications close 31 January. " * 200,
    )


def completion(content: str) -> SimpleNamespace:
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def plan_json(**overrides) -> str:
    data = {
        "new_language": None, "mode_used": "fast", "action": "speak_only", "element_id": None,
        "text_to_type": None, "risk": "low", "risk_reason": None, "reply": "Okay.",
    }
    data.update(overrides)
    return json.dumps(data)


def make_client(*responses) -> tuple[CaimexClient, MagicMock]:
    """CaimexClient with a mocked openai client returning/raising `responses` in order."""
    mock = MagicMock()
    side = [completion(r) if isinstance(r, str) else r for r in responses]
    mock.chat.completions.create.side_effect = side
    return CaimexClient(openai_client=mock, load_env=False), mock


# --------------------------------------------------------------------------- #
# Contracts
# --------------------------------------------------------------------------- #


def test_implements_protocols():
    client, _ = make_client()
    assert isinstance(client, Brain)
    assert isinstance(VoiceIO(None, player=lambda *a: None), Voice)


# --------------------------------------------------------------------------- #
# prompts.py
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("mode", list(LanguageMode))
def test_system_prompt_has_rules_for_every_mode(mode):
    sp = prompts.build_system_prompt(mode)
    assert "Inzwi" in sp
    assert "JSON" in sp
    assert prompts.LANGUAGE_RULES[mode] in sp
    assert '"risk": "high"' in sp
    for kw in ("submit", "delete", "pay", "send", "confirm purchase"):
        assert kw in sp
    assert "NEVER invent elements" in sp


def test_system_prompt_tier_rules():
    assert '"mode_used": "deep"' in prompts.build_system_prompt(LanguageMode.EN, ModelTier.REASONING)
    assert '"mode_used": "fast"' in prompts.build_system_prompt(LanguageMode.EN, ModelTier.FAST)


def test_user_message_serializes_snapshot_and_redacts():
    snap = snapshot()
    snap.elements[3].name = "hunter2"  # reader bug: sensitive name leaked — prompts must still redact
    msg = json.loads(prompts.build_user_message("Click Apply", snap, LanguageMode.EN))
    assert msg["user_request"] == "Click Apply"
    assert [e["id"] for e in msg["elements"]] == ["0", "1", "2", "3", "4", "5"]
    assert msg["elements"][3]["name"] == REDACTED_PLACEHOLDER
    assert "hunter2" not in json.dumps(msg)
    assert len(msg["page_text"]) <= 2500
    assert msg["language_mode"] == "en"
    assert "detected_language_hint" not in msg  # no auto-detection any more


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Switch to Ndebele", LanguageMode.ND),
        ("khuluma isiNdebele", LanguageMode.ND),
        ("reply in Zulu please", LanguageMode.ND),
        ("Taura chiShona", LanguageMode.SN),
        ("switch to Shona.", LanguageMode.SN),
        ("Speak English", LanguageMode.EN),
        ("go back to English", LanguageMode.EN),
        ("Auto detect", None),  # AUTO mode was removed: never a switch
        ("auto-detect language please", None),
        ("Click the English tab", None),
        ("Summarize this page", None),
        ("Submit the form", None),
    ],
)
def test_detect_language_switch(text, expected):
    assert prompts.detect_language_switch(text) is expected


def test_detect_language_heuristic():
    assert prompts.detect_language("Ndapota tinya bhatani reApply") is LanguageMode.SN
    assert prompts.detect_language("Ngicela ucofe inkinobho ye-Apply") is LanguageMode.ND
    assert prompts.detect_language("Please click the apply button") is LanguageMode.EN


# --------------------------------------------------------------------------- #
# Language switching EN -> ND -> SN -> EN
# --------------------------------------------------------------------------- #


def test_language_switch_sequence_via_llm():
    client, mock = make_client(
        plan_json(new_language="nd", reply="Sengizakhuluma isiNdebele."),
        plan_json(new_language="sn", reply="Zvino ndichataura chiShona."),
        plan_json(new_language="en", reply="Okay, I will speak English now."),
    )
    mode = LanguageMode.EN
    seen = []
    for utterance in ("Switch to Ndebele", "Taura chiShona", "Speak English"):
        plan = client.plan(utterance, snapshot(), mode)
        assert plan.action == "speak_only"
        assert plan.model_tier is ModelTier.FAST
        # The system prompt sent reflects the *current* mode before switching.
        sys_prompt = mock.chat.completions.create.call_args.kwargs["messages"][0]["content"]
        assert prompts.LANGUAGE_RULES[mode] in sys_prompt
        mode = plan.new_language
        seen.append((mode, plan.reply))
    assert [m for m, _ in seen] == [LanguageMode.ND, LanguageMode.SN, LanguageMode.EN]
    assert seen[0][1] == "Sengizakhuluma isiNdebele."


def test_language_switch_backstop_when_llm_misses_it():
    client, _ = make_client(plan_json(new_language=None, reply="Sure."))
    plan = client.plan("taura chiShona", snapshot(), LanguageMode.EN)
    assert plan.new_language is LanguageMode.SN
    assert plan.reply == prompts.SWITCH_CONFIRMATIONS[LanguageMode.SN]


def test_language_switch_works_offline():
    client, _ = make_client(ConnectionError("down"), ConnectionError("down"))
    for text, mode in (
        ("switch to Ndebele", LanguageMode.ND),
        ("taura chiShona", LanguageMode.SN),
        ("speak English", LanguageMode.EN),
    ):
        client._client.chat.completions.create.side_effect = ConnectionError("down")
        plan = client.plan(text, snapshot(), LanguageMode.EN)
        assert plan.new_language is mode
        assert plan.reply == prompts.SWITCH_CONFIRMATIONS[mode]


def test_invalid_new_language_ignored():
    client, _ = make_client()
    plan = client.parse_plan(plan_json(new_language="fr"), ModelTier.FAST, snapshot())
    assert plan.new_language is None


# --------------------------------------------------------------------------- #
# Dual-model routing
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "text,tier",
    [
        ("Click the Apply button", ModelTier.FAST),
        ("Find and click Apply", ModelTier.FAST),
        ("Scroll down", ModelTier.FAST),
        ("Type my student number", ModelTier.FAST),
        ("Switch to Ndebele", ModelTier.FAST),
        ("Tinya Apply", ModelTier.FAST),
        ("Summarize what this page is asking for", ModelTier.REASONING),
        ("Explain this form", ModelTier.REASONING),
        ("Read the main points", ModelTier.REASONING),
        ("Pfupikisa peji iri", ModelTier.REASONING),
        ("Fingqa leli khasi", ModelTier.REASONING),
        ("What is this page about and when is the closing date for applications this year?",
         ModelTier.REASONING),
    ],
)
def test_choose_tier(text, tier):
    client, _ = make_client()
    assert client.choose_tier(text) is tier


def test_plan_routes_models_and_policies(monkeypatch):
    monkeypatch.setenv("CAIMEX_FAST_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("CAIMEX_REASONING_MODEL", "caimex/auto")
    client, mock = make_client(
        plan_json(action="click", element_id=0, reply="Clicking Apply."),
        plan_json(mode_used="deep", action="summarize", reply="This is an application form."),
    )
    fast = client.plan("Click the Apply button", snapshot(), LanguageMode.EN)
    kw = mock.chat.completions.create.call_args.kwargs
    assert kw["model"] == "gpt-4o-mini"
    assert kw["response_format"] == {"type": "json_object"}
    assert "routing_policy" not in kw.get("extra_body", {})  # no routing policy for a concrete model
    assert fast.model_tier is ModelTier.FAST and fast.element_id == "0"

    deep = client.plan("Summarize this page", snapshot(), LanguageMode.EN)
    kw = mock.chat.completions.create.call_args.kwargs
    assert kw["model"] == "caimex/auto"
    assert kw["extra_body"]["routing_policy"] == "quality-first"
    assert kw["timeout"] > client.timeouts[ModelTier.FAST]
    assert deep.model_tier is ModelTier.REASONING and deep.action == "summarize"
    assert client.last_tier is ModelTier.REASONING


def test_fallback_to_next_model(monkeypatch):
    monkeypatch.setenv("CAIMEX_REASONING_MODEL", "big-model")
    monkeypatch.setenv("CAIMEX_REASONING_FALLBACK_MODELS", "backup-model")
    client, mock = make_client(
        TimeoutError("slow"),
        plan_json(mode_used="deep", action="summarize", reply="Summary."),
    )
    plan = client.plan("Summarize this page", snapshot(), LanguageMode.EN)
    models = [c.kwargs["model"] for c in mock.chat.completions.create.call_args_list]
    assert models == ["big-model", "backup-model"]
    assert plan.reply == "Summary." and plan.model_tier is ModelTier.REASONING
    assert client.last_model == "backup-model"


def test_fallback_cross_tier_reports_actual_tier(monkeypatch):
    monkeypatch.setenv("CAIMEX_FAST_MODEL", "fast-model")
    monkeypatch.setenv("CAIMEX_REASONING_MODEL", "deep-model")
    client, mock = make_client(RuntimeError("500"), plan_json(action="click", element_id="0"))
    plan = client.plan("Click Apply", snapshot(), LanguageMode.EN)
    assert [c.kwargs["model"] for c in mock.chat.completions.create.call_args_list] == [
        "fast-model", "deep-model"]
    assert plan.model_tier is ModelTier.REASONING


def test_all_models_fail_returns_offline_plan():
    client, _ = make_client(ConnectionError("x"), ConnectionError("y"))
    plan = client.plan("Click Apply", snapshot(), LanguageMode.EN)
    assert isinstance(plan, ActionPlan)
    assert plan.action == "speak_only" and plan.reply == OFFLINE_REPLY
    assert plan.risk is RiskLevel.LOW
    assert client.last_error


def test_offline_reply_localized():
    client, _ = make_client(ConnectionError("x"), ConnectionError("y"))
    plan = client.plan("Click Apply", snapshot(), LanguageMode.ND)
    assert plan.reply == prompts.OFFLINE_REPLIES[LanguageMode.ND]


def test_no_api_key_never_raises(monkeypatch):
    monkeypatch.delenv("CAIMEX_API_KEY", raising=False)  # independent of the machine's environment
    client = CaimexClient(load_env=False)
    assert client.openai is None
    plan = client.plan("Click Apply", snapshot(), LanguageMode.EN)
    assert plan.action == "speak_only"
    assert "No CAIMEx API key" in plan.reply  # not the misleading "check your connection"
    assert client.smoke_test() is False


def test_smoke_test_with_mock():
    client, _ = make_client('{"ok": true}')
    assert client.smoke_test() is True


# --------------------------------------------------------------------------- #
# Safety Lock: RiskLevel.HIGH
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "user_text,element_id",
    [
        ("Submit the form", "1"),
        ("Click pay fees", "4"),
        ("Delete my draft", "5"),
    ],
)
def test_high_risk_escalated_even_if_llm_says_low(user_text, element_id):
    client, _ = make_client(plan_json(action="click", element_id=element_id, risk="low"))
    plan = client.plan(user_text, snapshot(), LanguageMode.EN)
    assert plan.action == "click" and plan.element_id == element_id
    assert plan.risk is RiskLevel.HIGH
    assert plan.reason


@pytest.mark.parametrize(
    "user_text", ["Send the message", "Confirm purchase", "Tumira fomu", "Thumela ifomu"]
)
def test_high_risk_from_user_intent(user_text):
    client, _ = make_client(plan_json(action="click", element_id="0", risk="low"))
    plan = client.plan(user_text, snapshot(), LanguageMode.EN)
    assert plan.risk is RiskLevel.HIGH


def test_llm_high_risk_is_never_downgraded():
    client, _ = make_client(
        plan_json(action="click", element_id="0", risk="high", risk_reason="Final step.")
    )
    plan = client.plan("Click Apply", snapshot(), LanguageMode.EN)
    assert plan.risk is RiskLevel.HIGH and plan.reason == "Final step."


def test_low_risk_navigation_stays_low():
    client, _ = make_client(plan_json(action="click", element_id="0", risk="low"))
    plan = client.plan("Click the Apply button", snapshot(), LanguageMode.EN)
    assert plan.risk is RiskLevel.LOW and plan.reason == ""


@pytest.mark.parametrize(
    "text,expected",
    [("Submit application", True), ("Payment details", True), ("Display settings", False),
     ("Apply", False), ("Log out", True), ("confirm purchase", True)],
)
def test_is_high_risk_text(text, expected):
    from src.safety.risk import is_high_risk_text

    assert is_high_risk_text(text) is expected


# --------------------------------------------------------------------------- #
# Malformed JSON recovery & validation
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "raw",
    [
        '```json\n{"action": "click", "element_id": 0, "reply": "Clicking Apply.", "risk": "low"}\n```',
        'Sure! Here is the JSON: {"action": "click", "element_id": "0", "reply": "Clicking Apply."} Hope it helps.',
        '{"action": "click", "element_id": 0, "reply": "Clicking Apply.",}',
        "{'action': 'click', 'element_id': 0, 'reply': 'Clicking Apply.', 'new_language': None}",
        '{"action": "click", "element_id": 0, "reply": "Clicking Apply {now}."',  # truncated
    ],
)
def test_malformed_json_recovered(raw):
    client, _ = make_client()
    plan = client.parse_plan(raw, ModelTier.FAST, snapshot())
    assert plan.action == "click"
    assert plan.element_id == "0"  # int normalized to str
    assert plan.reply.startswith("Clicking Apply")


def test_garbage_json_retries_next_model_then_recovers():
    client, mock = make_client(
        "I am sorry, I cannot do that.",
        plan_json(action="click", element_id="0", reply="Clicking Apply."),
    )
    plan = client.plan("Click Apply", snapshot(), LanguageMode.EN)
    assert mock.chat.completions.create.call_count == 2
    assert plan.action == "click" and plan.element_id == "0"


def test_garbage_everywhere_gives_safe_plan():
    client, _ = make_client("nope", "still nope")
    plan = client.plan("Click Apply", snapshot(), LanguageMode.EN)
    assert plan.action == "speak_only" and plan.reply == OFFLINE_REPLY
    direct = client.parse_plan("not json at all", ModelTier.FAST, snapshot())
    assert direct.action == "speak_only" and "Malformed" in direct.reason


def test_hallucinated_element_rejected():
    client, _ = make_client()
    plan = client.parse_plan(
        plan_json(action="click", element_id=42, reply="Clicking Login."), ModelTier.FAST, snapshot()
    )
    assert plan.action == "speak_only" and plan.element_id is None
    assert plan.reply == prompts.NOT_FOUND_REPLIES[LanguageMode.EN]


def test_hallucinated_element_reply_localized():
    client, _ = make_client(plan_json(action="click", element_id="99"))
    plan = client.plan("Tinya Login", snapshot(), LanguageMode.SN)
    assert plan.reply == prompts.NOT_FOUND_REPLIES[LanguageMode.SN]


def test_unknown_action_and_type_validation():
    client, _ = make_client()
    plan = client.parse_plan(plan_json(action="dance"), ModelTier.FAST, snapshot())
    assert plan.action == "speak_only"
    typed = client.parse_plan(
        plan_json(action="type", element_id="2", text_to_type="N0123456"), ModelTier.FAST, snapshot()
    )
    assert typed.action == "type" and typed.text_input == "N0123456"
    missing = client.parse_plan(plan_json(action="type", element_id="2"), ModelTier.FAST, snapshot())
    assert missing.action == "speak_only"
    click = client.parse_plan(
        plan_json(action="click", element_id="0", text_to_type="junk"), ModelTier.FAST, snapshot()
    )
    assert click.text_input is None


# --------------------------------------------------------------------------- #
# voice_io.py
# --------------------------------------------------------------------------- #


def test_transcribe_auto_detect_no_language_locked():
    mock = MagicMock()
    mock.audio.transcriptions.create.return_value = SimpleNamespace(text="  Taura chiShona ")
    voice = VoiceIO(mock, stt_model="stt-x", player=lambda *a: None)
    assert voice.transcribe(b"RIFF....") == "Taura chiShona"
    kwargs = mock.audio.transcriptions.create.call_args.kwargs
    assert kwargs["model"] == "stt-x"
    assert "language" not in kwargs
    assert kwargs["file"][0] == "speech.wav"


def test_transcribe_failure_returns_empty():
    mock = MagicMock()
    mock.audio.transcriptions.create.side_effect = ConnectionError("down")
    voice = VoiceIO(mock, player=lambda *a: None)
    assert voice.transcribe(b"RIFF") == ""
    assert voice.transcribe(b"") == ""
    assert VoiceIO(None, player=lambda *a: None).transcribe(b"RIFF") == ""


@pytest.mark.usefixtures("per_language_voice")
def test_speak_uses_caimex_tts():
    mock = MagicMock()
    mock.audio.speech.create.return_value = SimpleNamespace(read=lambda: b"MP3DATA")
    played, edge = [], MagicMock()
    voice = VoiceIO(mock, player=lambda a, s: played.append((a, s)), edge_tts_synth=edge)
    voice.speak("Ndiri kudzvanya Apply.", LanguageMode.SN)  # Shona: CAIMEx is the first voice
    assert played == [(b"MP3DATA", ".mp3")]
    assert voice.last_tts_source == "caimex"
    edge.assert_not_called()


@pytest.mark.usefixtures("per_language_voice")
@pytest.mark.parametrize(
    "mode,text,voice_name",
    [
        (LanguageMode.EN, "Clicking Apply.", EDGE_VOICE_EN),
        (LanguageMode.ND, "Sengizakhuluma isiNdebele.", EDGE_VOICE_ZU),
    ],
)
def test_speak_falls_back_to_edge_tts(mode, text, voice_name):
    mock = MagicMock()
    mock.audio.speech.create.side_effect = TimeoutError("tts slow")
    played, calls = [], []

    def edge(t, v):
        calls.append((t, v))
        return b"EDGE"

    voice = VoiceIO(mock, player=lambda a, s: played.append(a), edge_tts_synth=edge)
    voice.speak(text, mode)
    assert calls == [(text, voice_name)]
    assert played == [b"EDGE"] and voice.last_tts_source == "edge-tts"


def test_speak_never_raises_when_everything_fails():
    mock = MagicMock()
    mock.audio.speech.create.side_effect = RuntimeError("x")

    def boom(*_):
        raise RuntimeError("no edge")

    voice = VoiceIO(mock, player=boom, edge_tts_synth=boom)
    voice.speak("hello", LanguageMode.EN)  # must not raise
    assert voice.last_tts_source is None
    voice.play_chime("warning")  # player raises -> swallowed


def test_edge_voice_mapping():
    assert edge_voice_for(LanguageMode.EN) == "en-ZA-LeahNeural"
    assert edge_voice_for(LanguageMode.SN) == "zu-ZA-ThandoNeural"
    assert edge_voice_for(LanguageMode.ND) == "zu-ZA-ThandoNeural"


@pytest.mark.parametrize("kind", ["startup", "warning", "ok"])
def test_chimes_are_valid_wav(kind):
    played = []
    voice = VoiceIO(None, player=lambda a, s: played.append((a, s)))
    voice.play_chime(kind)
    audio, suffix = played[0]
    assert suffix == ".wav"
    with wave.open(io.BytesIO(audio)) as wf:
        assert wf.getnframes() > 0


class _FakeStream:
    def __init__(self, callback, **kw):
        self.callback, self.kw = callback, kw
        self.started = self.closed = False

    def start(self):
        self.started = True
        self.callback(b"\x00\x20" * 160, 160, None, None)  # a real (loud) signal, not silence

    def stop(self):
        pass

    def close(self):
        self.closed = True


def test_recording_produces_wav_with_fake_backend():
    streams = []
    backend = SimpleNamespace(
        InputStream=lambda **kw: streams.append(_FakeStream(**kw)) or streams[-1]
    )
    voice = VoiceIO(None, sample_rate=16000, recorder_backend=backend, player=lambda *a: None)
    voice.start_recording()
    wav_bytes = voice.stop_recording()
    assert streams[0].kw["samplerate"] == 16000 and streams[0].closed
    with wave.open(io.BytesIO(wav_bytes)) as wf:
        assert wf.getframerate() == 16000 and wf.getnframes() == 160
    assert voice.stop_recording() == b""


def test_recording_backend_failure_is_safe():
    def broken(**kw):
        raise OSError("no mic")

    voice = VoiceIO(None, recorder_backend=SimpleNamespace(InputStream=broken), player=lambda *a: None)
    voice.start_recording()
    assert voice.stop_recording() == b""


# ------------------------------------------------------------------ offline TTS fallback
def _voice_with(caimex_ok: bool, edge_ok: bool, offline_ok: bool, log: list, kokoro_ok: bool = False):
    mock = MagicMock()
    if caimex_ok:
        mock.audio.speech.create.return_value = MagicMock(read=lambda: b"CAIMEX")
    else:
        mock.audio.speech.create.side_effect = ConnectionError("offline")

    def edge(t, v):
        log.append(("edge", v))
        if not edge_ok:
            raise OSError("no internet")
        return b"EDGE"

    def offline(t, lang):
        log.append(("offline", lang))
        if not offline_ok:
            return None
        return b"RIFF....WAVE"

    def kokoro(t, lang):
        log.append(("kokoro", lang))
        return b"RIFFKOKORO" if kokoro_ok else None

    return VoiceIO(mock, player=lambda a, s: log.append(("play", a, s)), edge_tts_synth=edge,
                   offline_tts_synth=offline, kokoro_synth=kokoro)


@pytest.mark.usefixtures("per_language_voice")
@pytest.mark.parametrize("mode,lang", [(LanguageMode.EN, "en"), (LanguageMode.SN, "sn")])
def test_no_internet_uses_offline_tts_for_both_languages(mode, lang):
    log = []
    voice = _voice_with(caimex_ok=False, edge_ok=False, offline_ok=True, log=log)
    voice.speak("Hello / Mhoro", mode)
    assert ("offline", lang) in log
    assert log[-1] == ("play", b"RIFF....WAVE", ".wav") and voice.last_tts_source == "offline"


@pytest.mark.usefixtures("per_language_voice")
def test_shona_prefers_offline_shona_voice_over_edge_zulu_voice():
    log = []
    voice = _voice_with(caimex_ok=False, edge_ok=True, offline_ok=True, log=log)
    voice.speak("Mhoro", LanguageMode.SN)
    assert [e for e in log if e[0] != "play"] == [("offline", "sn")]
    assert voice.last_tts_source == "offline"


def test_english_chain_is_kokoro_then_edge_then_mms_then_caimex():
    log = []
    voice = _voice_with(caimex_ok=True, edge_ok=True, offline_ok=True, kokoro_ok=True, log=log)
    voice.speak("Hello", LanguageMode.EN)
    assert [e[0] for e in log] == ["kokoro", "play"] and voice.last_tts_source == "kokoro"
    log.clear()
    voice = _voice_with(caimex_ok=True, edge_ok=True, offline_ok=True, log=log)
    voice.speak("Hello", LanguageMode.EN)
    assert [e[0] for e in log] == ["kokoro", "edge", "play"] and voice.last_tts_source == "edge-tts"
    log.clear()
    voice = _voice_with(caimex_ok=True, edge_ok=False, offline_ok=True, log=log)
    voice.speak("Hello", LanguageMode.EN)
    assert [e[0] for e in log] == ["kokoro", "edge", "offline", "play"] and voice.last_tts_source == "offline"
    log.clear()
    voice = _voice_with(caimex_ok=True, edge_ok=False, offline_ok=False, log=log)
    voice.speak("Hello", LanguageMode.EN)
    assert log[-1] == ("play", b"CAIMEX", ".mp3") and voice.last_tts_source == "caimex"


@pytest.mark.usefixtures("per_language_voice")
def test_shona_never_uses_the_edge_zulu_voice():
    log = []
    voice = _voice_with(caimex_ok=False, edge_ok=True, offline_ok=False, log=log)
    voice.speak("Mhoro", LanguageMode.SN)
    assert [e[0] for e in log] == ["offline"] and voice.last_tts_source is None


@pytest.mark.usefixtures("per_language_voice")
def test_ndebele_never_uses_offline_tts():
    log = []
    voice = _voice_with(caimex_ok=False, edge_ok=False, offline_ok=True, log=log)
    voice.speak("Salibonani", LanguageMode.ND)
    assert not any(e[0] == "offline" for e in log) and voice.last_tts_source is None


@pytest.mark.usefixtures("per_language_voice")
def test_shona_uses_caimex_online_and_the_pc_voice_offline():
    log = []
    voice = _voice_with(caimex_ok=True, edge_ok=True, offline_ok=True, log=log)
    voice.speak("Mhoro", LanguageMode.SN)
    assert log == [("play", b"CAIMEX", ".mp3")] and voice.last_tts_source == "caimex"
    log.clear()
    voice.speak("Salibonani", LanguageMode.ND)
    assert log == [("play", b"CAIMEX", ".mp3")] and voice.last_tts_source == "caimex"
    log.clear()
    netstate.CAIMEX.mark_down("test")
    voice.speak("Mhoro", LanguageMode.SN)
    assert log == [("offline", "sn"), ("play", b"RIFF....WAVE", ".wav")]


def test_offline_tts_exception_is_swallowed():
    def boom(t, lang):
        raise RuntimeError("torch missing")

    mock = MagicMock()
    mock.audio.speech.create.side_effect = ConnectionError("offline")
    voice = VoiceIO(mock, player=lambda a, s: None, edge_tts_synth=lambda t, v: b"", offline_tts_synth=boom)
    assert voice.synthesize("Mhoro", LanguageMode.SN) is None


def test_preload_only_for_default_engine():
    voice = VoiceIO(None, offline_tts_synth=lambda t, lang: None, offline_stt=lambda w, lang: None)
    assert voice.preload_offline_speech() is False and voice.preload_offline_tts() is False


# --------------------------------------------------------------------------- #
# Error reporting: SDK retries and rejected keys
# --------------------------------------------------------------------------- #


def test_sdk_does_not_retry_on_top_of_the_fallback_chain():
    """plan() walks its own fallback chain; SDK retries doubled every timeout (minutes of silence)."""
    client = CaimexClient(api_key="sk-test", base_url="http://127.0.0.1:9/v1", load_env=False)
    assert client.openai is not None and client.openai.max_retries == 0


def test_rejected_api_key_says_check_the_key_not_the_connection():
    class Unauthorized(Exception):
        status_code = 401

    client, mock = make_client(*[Unauthorized("invalid api key")] * 6)
    plan = client.plan("hi", snapshot(), LanguageMode.EN)
    assert plan.action == "speak_only"
    assert "API key" in plan.reply and "connection" not in plan.reply
    assert client.last_auth is True


def test_network_failure_still_says_check_connection():
    client, mock = make_client(*[RuntimeError("boom")] * 6)
    reply = client.plan("hi", snapshot(), LanguageMode.EN).reply
    assert "connection" in reply and client.last_auth is False
