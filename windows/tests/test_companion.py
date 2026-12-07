"""Conversation memory, user profile, the English-brain language bridge, and their wiring in main."""

from __future__ import annotations

import json
from typing import Any

import pytest

from src.core import prompts
from src.brain.online.client import CaimexClient
from src.core.contracts import ActionPlan, LanguageMode, ModelTier, RiskLevel, ScreenSnapshot
from src.memory.conversation import ConversationMemory
from src.language.interpreter import Interpreter
from src.memory.user_profile import UserProfile
from tests.test_main import FakeSettingsStore, make_app, plan


@pytest.fixture(autouse=True)
def _private_profile(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("INZWI_PROFILE_PATH", str(tmp_path / "profile.json"))


def say(reply: str, **kw: Any) -> ActionPlan:
    p = plan(action="speak_only", element_id=None, reply=reply)
    for k, v in kw.items():
        setattr(p, k, v)
    return p


# --------------------------------------------------------------------------- memory
def test_memory_keeps_recent_turns_and_summarizes_older_ones() -> None:
    folded: list[str] = []

    def summarizer(prev: str, old: str) -> str:
        folded.append(old)
        return "SUMMARY: " + old[:30]

    mem = ConversationMemory(max_turns=3, summarizer=summarizer)
    for i in range(5):
        mem.add(f"question {i}", f"answer {i}", [f"{i}. click 'X' -> OK"])
    ctx = mem.context()
    assert [t["user"] for t in ctx["recent_turns"]] == ["question 2", "question 3", "question 4"]
    assert ctx["earlier_summary"].startswith("SUMMARY:")
    assert len(folded) == 2 and mem.last_reply == "answer 4"


def test_memory_survives_a_broken_summarizer() -> None:
    def boom(prev: str, old: str) -> str:
        raise RuntimeError("offline")

    mem = ConversationMemory(max_turns=1, summarizer=boom)
    mem.add("open gmail", "Gmail is open.")
    mem.add("read it", "You have 2 unread emails.")
    assert "open gmail" in mem.context()["earlier_summary"]


def test_empty_memory_gives_no_context() -> None:
    assert ConversationMemory().context() == {}


# --------------------------------------------------------------------------- profile
def test_profile_remember_forget_and_persist(tmp_path) -> None:
    path = tmp_path / "p.json"
    prof = UserProfile(path)
    assert prof.remember("The user's name is Tino.")
    assert not prof.remember("the user's name is tino")  # duplicate
    assert prof.remember("The user's mom's email is mai@example.com.")
    assert UserProfile(path).as_list() == prof.as_list()  # saved to disk
    assert prof.forget("mom email") == ["The user's mom's email is mai@example.com."]
    assert prof.forget("everything") == ["The user's name is Tino."]
    assert json.loads(path.read_text(encoding="utf-8")) == {"facts": []}


def test_profile_refuses_secrets(tmp_path) -> None:
    prof = UserProfile(tmp_path / "p.json")
    assert not prof.remember("The user's EcoCash PIN is 1234.")
    assert prof.as_list() == []


def test_corrupt_profile_starts_empty(tmp_path) -> None:
    path = tmp_path / "p.json"
    path.write_text("{not json", encoding="utf-8")
    assert UserProfile(path).as_list() == []


# --------------------------------------------------------------------------- bridge
class TranslatingBrain:
    def __init__(self, table: dict[str, str] | None = None) -> None:
        self.table = table or {}
        self.calls: list[tuple[str, str, str, str]] = []

    def translate(self, text: str, source: str, target: str, *, kind: str = "request") -> str:
        self.calls.append((text, source, target, kind))
        return self.table.get(text, "")


def test_bridge_skips_english_and_caches() -> None:
    brain = TranslatingBrain({"Vhura Gmail": "Open Gmail"})
    bridge = Interpreter(brain.translate)
    assert bridge.to_english("hello", LanguageMode.EN) == "hello"
    assert bridge.to_english("Vhura Gmail", LanguageMode.SN) == "Open Gmail"
    assert bridge.to_english("Vhura Gmail", LanguageMode.SN) == "Open Gmail"
    assert len(brain.calls) == 1


def test_bridge_returns_none_on_failure() -> None:
    assert Interpreter(TranslatingBrain().translate).from_english("Done.", LanguageMode.SN) is None
    assert Interpreter(None).to_english("Vhura", LanguageMode.SN) is None


def test_caimex_translate_uses_translate_model_and_strips_quotes() -> None:
    class Completions:
        def __init__(self) -> None:
            self.kwargs: dict = {}

        def create(self, **kw: Any) -> Any:
            self.kwargs = kw
            msg = type("M", (), {"content": '"Open Gmail"'})
            return type("R", (), {"choices": [type("C", (), {"message": msg})]})

    comp = Completions()
    client = type("O", (), {"chat": type("Ch", (), {"completions": comp})})()
    brain = CaimexClient(api_key="k", openai_client=client, load_env=False)
    assert brain.translate("Vhura Gmail", "sn", "en") == "Open Gmail"
    assert comp.kwargs["model"] == brain.translate_model
    assert "Shona" in comp.kwargs["messages"][0]["content"]


def test_plan_parses_remember_and_forget() -> None:
    brain = CaimexClient(api_key="", load_env=False)
    raw = json.dumps({"action": "speak_only", "reply": "Got it.", "remember": "The user likes jazz.",
                      "forget": None, "risk": "low"})
    p = brain._parse_strict(raw, ModelTier.FAST, ScreenSnapshot(window_title=""))
    assert p.remember == "The user likes jazz." and p.forget is None


def test_user_message_puts_profile_and_conversation_first() -> None:
    msg = prompts.build_user_message(
        "open it", ScreenSnapshot(window_title="Inbox"), LanguageMode.EN,
        context={"user_profile": ["The user's name is Tino."],
                 "conversation": {"recent_turns": [{"user": "find my report", "inzwi": "Found report.docx"}]}})
    data = json.loads(msg)
    assert list(data)[:3] == ["user_profile", "conversation", "user_request"]


def test_system_prompt_has_companion_persona() -> None:
    sp = prompts.build_system_prompt(LanguageMode.EN)
    assert "companion" in sp and '"remember"' in sp


# --------------------------------------------------------------------------- main wiring
def test_second_turn_sees_the_first_turn() -> None:
    app, hud, voice, reader, brain = make_app([say("Found report.docx in Documents."), say("Opening it now.")])
    app.handle_command("tell me about my electronics report")
    app.handle_command("open it")
    assert brain.contexts[0] is None
    turns = brain.contexts[1]["conversation"]["recent_turns"]
    assert turns[0]["user"] == "tell me about my electronics report"
    assert turns[0]["inzwi"] == "Found report.docx in Documents."


def test_brain_memory_request_updates_profile_and_next_context() -> None:
    app, hud, voice, reader, brain = make_app([
        say("Got it, Tino.", remember="The user's name is Tino."),
        say("Hi Tino!"),
    ])
    app.handle_command("my name is Tino, remember that")
    app.handle_command("hello")
    assert app.profile.as_list() == ["The user's name is Tino."]
    assert brain.contexts[1]["user_profile"] == ["The user's name is Tino."]


def test_shona_request_is_translated_for_the_brain_and_back_for_speech() -> None:
    app, hud, voice, reader, brain = make_app([say("It's 25 degrees in Harare.")],
                                              settings=FakeSettingsStore(language="sn"))
    app.english_voice_only = False  # native-language replies (INZWI_SPEAK_LANGUAGE=native)
    tb = TranslatingBrain({"Kunopisa here kuHarare?": "Is it hot in Harare?",
                           "It's 25 degrees in Harare.": "Kune madhigirii makumi maviri nemashanu muHarare."})
    brain.translate = tb.translate  # type: ignore[attr-defined]
    app.handle_command("Kunopisa here kuHarare?")
    assert brain.calls[0][:2] == ("Is it hot in Harare?", LanguageMode.EN)
    assert voice.spoken[-1] == ("Kune madhigirii makumi maviri nemashanu muHarare.", LanguageMode.SN)
    assert app.memory.context()["recent_turns"][0]["user"] == "Is it hot in Harare?"


def test_shona_falls_back_when_translation_is_unavailable() -> None:
    app, hud, voice, reader, brain = make_app([say("Zvaitwa.")], settings=FakeSettingsStore(language="sn"))
    app.english_voice_only = False  # native-language replies (INZWI_SPEAK_LANGUAGE=native)
    app.handle_command("Vhura peji")
    assert brain.calls[0][:2] == ("Vhura peji", LanguageMode.SN)  # pre-bridge behaviour
    assert voice.spoken[-1] == ("Zvaitwa.", LanguageMode.SN)


def test_reply_translation_failure_speaks_english_voice() -> None:
    app, hud, voice, reader, brain = make_app([say("Done.")], settings=FakeSettingsStore(language="sn"))
    tb = TranslatingBrain({"Ndiudze nyaya": "Tell me a story"})
    brain.translate = tb.translate  # type: ignore[attr-defined]
    app.handle_command("Ndiudze nyaya")
    assert voice.spoken[-1] == ("Done.", LanguageMode.EN)


def test_language_switch_in_shona_is_instant_without_translation() -> None:
    app, hud, voice, reader, brain = make_app([], settings=FakeSettingsStore(language="sn"))
    tb = TranslatingBrain()
    brain.translate = tb.translate  # type: ignore[attr-defined]
    app.handle_command("switch to English")
    assert app.language is LanguageMode.EN and tb.calls == [] and brain.calls == []


def test_safety_lock_description_translated_for_shona() -> None:
    lock = plan(action="click", element_id="1", risk=RiskLevel.HIGH, reply="This will submit your form.")
    app, hud, voice, reader, brain = make_app([lock], settings=FakeSettingsStore(language="sn"))
    app.english_voice_only = False  # native-language replies (INZWI_SPEAK_LANGUAGE=native)
    tb = TranslatingBrain({"Tumira fomu": "Submit the form",
                           "This will submit your form.": "Izvi zvichatumira fomu yako."})
    brain.translate = tb.translate  # type: ignore[attr-defined]
    app.handle_command("Tumira fomu")
    assert "Izvi zvichatumira fomu yako." in voice.spoken[-1][0]
    assert app.state.pending_confirmation is not None


def test_question_reply_opens_mic_for_an_answer() -> None:
    app, hud, voice, reader, brain = make_app([say("Want me to open it?"), say("Okay, opening it.")])
    app.follow_up_enabled, app._sleep = True, lambda s: None
    answers = [_wav(1.2)]
    voice.listen_once = lambda max_seconds=5.0: answers.pop(0) if answers else b""  # type: ignore[attr-defined]
    voice.transcript = "yes please"
    app.handle_command("tell me about my report")
    assert [c[0] for c in brain.calls] == ["tell me about my report", "yes please"]
    assert voice.spoken[-1][0] == "Okay, opening it."


def _wav(seconds: float) -> bytes:
    from src.speech.voice import pcm16_to_wav

    return pcm16_to_wav(bytes(2) * int(16000 * seconds))


def test_follow_up_is_on_by_default_and_can_be_turned_off() -> None:
    from src import main as main_mod

    assert main_mod.FOLLOW_UP_ENABLED  # Inzwi asks "what next?" after actions: answer without the key
    app, hud, voice, reader, brain = make_app([say("Want me to open it?")])
    app.follow_up_enabled = False  # INZWI_FOLLOW_UP=0
    calls = []
    voice.listen_once = lambda max_seconds=5.0: calls.append(1) or _wav(1.0)  # type: ignore[attr-defined]
    app.handle_command("tell me about my report")
    assert calls == [] and len(brain.calls) == 1


def test_follow_up_ignores_beep_sized_clips() -> None:
    app, hud, voice, reader, brain = make_app([say("Want me to open it?")])
    app.follow_up_enabled, app._sleep = True, lambda s: None
    voice.listen_once = lambda max_seconds=5.0: _wav(0.42)  # type: ignore[attr-defined]
    app.handle_command("tell me about my report")
    assert len(brain.calls) == 1 and app.state.status == "Ready"


def test_statement_reply_does_not_open_mic() -> None:
    app, hud, voice, reader, brain = make_app([say("Done.")])
    calls = []
    voice.listen_once = lambda max_seconds=5.0: calls.append(1) or b""  # type: ignore[attr-defined]
    app.handle_command("open notepad please now")
    assert calls == []


# --------------------------------------------------------------------------- web search
def test_web_search_answer_is_spoken() -> None:
    app, hud, voice, reader, brain = make_app([plan(action="web_search", element_id=None,
                                                    text="Zimbabwe news today", reply="Let me check.")])
    brain.web_search = lambda q, ctx="": f"Top story for {q}."  # type: ignore[attr-defined]
    app.handle_command("what's happening in Zimbabwe today")
    assert voice.spoken[-1][0] == "Top story for Zimbabwe news today."
    assert "web_search" in app.memory.context()["recent_turns"][0]["did"][0]


def test_failed_web_search_lets_the_brain_answer() -> None:
    app, hud, voice, reader, brain = make_app([
        plan(action="web_search", element_id=None, text="weather Bulawayo", reply="Let me check."),
        say("I couldn't check live, but December is usually hot and rainy."),
    ])
    brain.web_search = lambda q, ctx="": ""  # type: ignore[attr-defined]
    app.handle_command("weather in Bulawayo")
    assert "usually hot" in voice.spoken[-1][0]


def test_speakable_strips_markdown_and_links() -> None:
    from src.brain.online.client import speakable

    raw = "1. **Budget** news. ([dailynews.co.zw](https://dailynews.co.zw/x?utm=1))\n- See https://a.b/c now"
    assert speakable(raw) == "Budget news. See now"


def test_web_search_plan_defaults_query_to_request() -> None:
    brain = CaimexClient(api_key="", load_env=False)
    raw = json.dumps({"action": "web_search", "reply": "Let me check.", "risk": "low"})
    p = brain._parse_strict(raw, ModelTier.FAST, ScreenSnapshot(window_title=""), user_text="AI chip news")
    assert p.action == "web_search" and p.text_input == "AI chip news"


# --------------------------------------------------------------------------- safety lock in tasks
def test_intermediate_step_of_send_task_is_not_locked() -> None:
    from tests.test_brain_voice import make_client, plan_json, snapshot

    client, _ = make_client(plan_json(action="click", element_id="0", risk="low", done=False))
    p = client.plan("Send an email to Brandon saying good morning", snapshot(), LanguageMode.EN)
    assert p.risk is RiskLevel.LOW


def test_confirmed_mid_task_step_resumes_the_task() -> None:
    lock = plan(action="click", element_id="1", risk=RiskLevel.HIGH, reply="This will submit.", done=False)
    finish = say("Submitted. Your confirmation number is 42.")
    app, hud, voice, reader, brain = make_app([lock, finish])
    app.handle_command("fill in and submit the form")
    assert app.state.pending_confirmation is not None
    app.handle_command("yes")
    assert reader.controls["1"].clicks == 1
    assert len(brain.calls) == 2 and voice.spoken[-1][0].startswith("Submitted.")


def test_confirmed_final_step_just_says_done() -> None:
    lock = plan(action="click", element_id="1", risk=RiskLevel.HIGH, reply="This will submit.", done=True)
    app, hud, voice, reader, brain = make_app([lock])
    app.handle_command("submit the form")
    app.handle_command("yes")
    assert len(brain.calls) == 1 and reader.controls["1"].clicks == 1


# --------------------------------------------------------------------------- one voice (English only)
def test_shona_user_gets_english_reply_in_the_english_voice() -> None:
    app, hud, voice, reader, brain = make_app([say("It's 25 degrees in Harare.")],
                                              settings=FakeSettingsStore(language="sn"))
    tb = TranslatingBrain({"Kunopisa here kuHarare?": "Is it hot in Harare?"})
    brain.translate = tb.translate  # type: ignore[attr-defined]
    app.english_voice_only = True  # INZWI_SPEAK_LANGUAGE=en: replies always in English
    app.handle_command("Kunopisa here kuHarare?")
    assert brain.calls[0][:2] == ("Is it hot in Harare?", LanguageMode.EN)  # listened in Shona
    assert voice.spoken[-1] == ("It's 25 degrees in Harare.", LanguageMode.EN)  # answered in English
    assert tb.calls and all(t[1] == "sn" for t in tb.calls)  # only translated IN, never back out


def test_untranslated_shona_still_gets_an_english_answer() -> None:
    app, hud, voice, reader, brain = make_app([say("Done.")], settings=FakeSettingsStore(language="sn"))
    app.english_voice_only = True  # INZWI_SPEAK_LANGUAGE=en: replies always in English
    app.handle_command("Ndiudze nezve nhau dzanhasi")
    assert brain.calls[0][1] is LanguageMode.EN and voice.spoken[-1] == ("Done.", LanguageMode.EN)


def test_switch_to_shona_keeps_the_english_voice() -> None:
    app, hud, voice, reader, brain = make_app([], settings=FakeSettingsStore())
    app.english_voice_only = True  # INZWI_SPEAK_LANGUAGE=en: replies always in English
    app.handle_command("Switch to Shona")
    assert app.language is LanguageMode.SN
    text, lang = voice.spoken[-1]
    assert lang is LanguageMode.EN and "Shona" in text and "English" in text


def test_shona_user_hears_the_answer_in_shona_by_default() -> None:
    app, hud, voice, reader, brain = make_app([say("It's 25 degrees in Harare.")],
                                              settings=FakeSettingsStore(language="sn"))
    app.english_voice_only = False  # the default: answer in the language the user spoke
    tb = TranslatingBrain({"Kunopisa here kuHarare?": "Is it hot in Harare?",
                           "It's 25 degrees in Harare.": "Kunopisa madhigirii 25 muHarare."})
    brain.translate = tb.translate  # type: ignore[attr-defined]
    app.handle_command("Kunopisa here kuHarare?")
    assert brain.calls[0][:2] == ("Is it hot in Harare?", LanguageMode.EN)          # brain thinks in English
    assert voice.spoken[-1] == ("Kunopisa madhigirii 25 muHarare.", LanguageMode.SN)  # user hears Shona


def test_shona_picked_but_english_spoken_is_answered_in_english_with_no_translation() -> None:
    app, hud, voice, reader, brain = make_app([say("Because of Rayleigh scattering.")],
                                              settings=FakeSettingsStore(language="sn"))
    app.english_voice_only = False
    tb = TranslatingBrain({})
    brain.translate = tb.translate  # type: ignore[attr-defined]
    app.handle_command("why is the sky blue")
    assert brain.calls[0][:2] == ("why is the sky blue", LanguageMode.EN)
    assert voice.spoken[-1] == ("Because of Rayleigh scattering.", LanguageMode.EN)
    assert tb.calls == [] and app.language is LanguageMode.SN  # no translation; the pick is kept


def test_follow_up_ignores_a_stray_one_word_answer() -> None:
    # Live 2026-12-06: after a Shona reply the open mic heard "Iwe." and Inzwi answered at length.
    app, hud, voice, reader, brain = make_app([say("Want me to open it?"), say("A long answer.")])
    app.follow_up_enabled, app._sleep = True, lambda s: None
    answers = [_wav(1.0)]
    voice.listen_once = lambda max_seconds=5.0: answers.pop(0) if answers else b""  # type: ignore[attr-defined]
    voice.transcript = "Iwe."
    app.handle_command("tell me about my report")
    assert [c[0] for c in brain.calls] == ["tell me about my report"] and app.state.status == "Ready"


def test_follow_up_keeps_a_one_word_yes() -> None:
    app, hud, voice, reader, brain = make_app([say("Want me to open it?"), say("Okay, opening it.")])
    app.follow_up_enabled, app._sleep = True, lambda s: None
    answers = [_wav(1.0)]
    voice.listen_once = lambda max_seconds=5.0: answers.pop(0) if answers else b""  # type: ignore[attr-defined]
    voice.transcript = "Yes."
    app.handle_command("tell me about my report")
    assert [c[0] for c in brain.calls] == ["tell me about my report", "Yes"]
