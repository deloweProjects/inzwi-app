"""Deterministic offline command set (plan §5.2): matching in EN / SN / ND and running without a network."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.core import netstate
from src.brain.offline import commands as oc
from src.core.contracts import ExecutionResult, LanguageMode, ScreenSnapshot, UIElement

EN, SN, ND = LanguageMode.EN, LanguageMode.SN, LanguageMode.ND


@pytest.fixture(autouse=True)
def _fresh_state() -> None:
    oc.STATE.snapshot, oc.STATE.cursor, oc.STATE.files = None, -1, []
    netstate.CAIMEX.mark_down("test")  # the command set exists for offline use; online cases mark_up


def online() -> None:
    netstate.CAIMEX.mark_up()


def kind(text: str, lang: LanguageMode = EN) -> str | None:
    cmd = oc.match(text, lang)
    return cmd.kind if cmd else None


# --------------------------------------------------------------------------- matching
@pytest.mark.parametrize("text,expected", [
    ("stop", "stop"), ("Be quiet.", "stop"), ("repeat that", "repeat"), ("say it again please", "repeat"),
    ("help", "help"), ("what can you do?", "help"), ("What time is it?", "time"), ("what's the date", "date"),
    ("how much battery is left", "battery"), ("volume up", "volume_up"), ("quieter", "volume_down"),
    ("mute", "mute"), ("am I online", "wifi"), ("what's open", "whats_open"), ("read the title", "read_title"),
    ("where am I", "access"), ("which window am i in", "read_title"), ("what's focused", "focused"), ("Please read the screen.", "read_screen"),
    ("list the buttons", "list_buttons"), ("what links are there", "list_links"), ("next", "next"),
    ("previous item", "access"), ("previous", "previous"), ("scroll down", "scroll"), ("page up", "scroll"), ("press enter", "press_key"),
    ("open my documents", "open_folder"), ("open downloads folder", "open_folder"),
    ("find a file called budget", "find_file"), ("open the first one", "open_result"),
    ("open notepad", "open_app"), ("launch calculator", "open_app"), ("close notepad", "close_app"),
    ("close this window", "close_window"), ("switch to chrome", "switch_app"), ("type hello", "type"),
    ("click the Save button", "click"), ("click on Submit", "click"),
])
def test_english_commands(text: str, expected: str) -> None:
    assert kind(text) == expected


@pytest.mark.parametrize("text", [
    "what is the capital of France", "open the second email and reply", "tell me a story",
    "click save and then close the window", "open youtube",  # quick-launch site: intents.py owns it
    "switch to shona", "check my mail",  # intents.py
    "what's on the screen",  # online: the agent summarises better than raw text
])
def test_everything_else_falls_through(text: str) -> None:
    online()
    assert oc.match(text, EN) is None


def test_screen_understanding_is_the_agents_job_while_online() -> None:
    assert [kind(t) for t in ("what's on the screen", "read the screen", "click save", "type hi")] ==         ["read_screen", "read_screen", "click", "type"]
    assert kind("verenga peji", SN) == "read_screen"
    online()
    assert [kind(t) for t in ("what's on the screen", "read the screen", "click save", "type hi")] == [None] * 4
    assert kind("verenga peji", SN) is None
    assert kind("what time is it") == "time" and kind("open notepad") == "open_app"  # instant either way


def test_args() -> None:
    assert oc.match("open the Calculator app").args == {"app": "calculator"}
    assert oc.match("scroll up a bit").args == {"dir": "up"}
    assert oc.match("page down").args == {"dir": "down"}
    assert oc.match("press the escape key").args == {"key": "escape"}
    assert oc.match("open the second one").args == {"index": 1}
    assert oc.match("find report.docx").args == {"name": "report.docx"}
    assert oc.match("Type Hello World please.").args == {"text": "Hello World"}  # case kept
    assert oc.match("click the Sign in button").args == {"name": "sign in"}
    assert oc.match("click the Save button").needs_screen and not oc.match("what time is it").needs_screen


@pytest.mark.parametrize("text,expected", [
    ("mira", "stop"), ("nyarara", "stop"), ("dzokorora", "repeat"), ("batsira", "help"),
    ("inguva yei", "time"), ("inguva yei?", "time"), ("zuva ranhasi", "date"), ("bhatiri", "battery"),
    ("verenga skrini", "read_screen"), ("ndiverengere skrini", "read_screen"), ("verenga mabhatani", "list_buttons"),
    ("chinotevera", "next"), ("dzika", "scroll"), ("kwira", "scroll"), ("wedzera izwi", "volume_up"),
    ("vhura notepad", "open_app"), ("vhara notepad", "close_app"), ("dzvanya save", "click"),
    ("nyora mhoro", "type"), ("tsvaga faira budget", "find_file"), ("vhura documents", "open_folder"),
    ("verenga skirini", "read_screen"),  # Whisper spelling drift: fuzzy match
])
def test_shona_closed_vocabulary(text: str, expected: str) -> None:
    assert kind(text, SN) == expected


def test_shona_args_and_short_words_need_to_be_exact() -> None:
    assert oc.match("vhura notepad", SN).args == {"app": "notepad"}
    assert oc.match("dzvanya Save", SN).args == {"name": "save"}
    assert oc.match("dzika", SN).args == {"dir": "down"}
    assert oc.match("mura", SN) is None  # not "mira"
    assert oc.match("ndinoda kuziva nezve nhoroondo yeZimbabwe", SN) is None  # open question: agent
    assert oc.match("vhura peji", SN) is None  # not an app


def test_ndebele_and_english_still_work_for_shona_users() -> None:
    assert kind("yima", ND) == "stop" and kind("nceda", ND) == "help" and kind("vula notepad", ND) == "open_app"
    assert kind("what time is it", SN) == "time"  # bridge already translated it
    assert kind("mira", EN) is None  # raw Shona only matches when the user speaks Shona


# --------------------------------------------------------------------------- running
def ctx(**kw) -> oc.CommandContext:
    return oc.CommandContext(**kw)


def test_stop_repeat_help() -> None:
    stopped = []
    assert oc.run(oc.Command("stop"), ctx(stop=lambda: stopped.append(1))).reply == "" and stopped
    r = oc.run(oc.Command("repeat"), ctx(last_reply="It is sunny.", language=SN))
    assert r.reply == "It is sunny." and r.reply_language is SN
    r = oc.run(oc.Command("repeat"), ctx())
    assert r.reply == "I haven't said anything yet." and r.reply_language is None
    r = oc.run(oc.Command("help"), ctx(language=SN))
    assert r.reply.startswith("Ndinogona") and r.reply_language is SN and r.handled


def test_time_and_date_localized() -> None:
    assert oc.run(oc.Command("time"), ctx()).reply.startswith("It's ")
    r = oc.run(oc.Command("time"), ctx(language=SN))
    assert r.reply.startswith("Inguva ") and r.reply_language is SN
    r = oc.run(oc.Command("date"), ctx(language=SN))
    assert any(d in r.reply for d in oc.WEEKDAYS[SN]) and any(m in r.reply for m in oc.MONTHS[SN])


def test_battery(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(oc, "battery_status", lambda: (64, True))
    assert oc.run(oc.Command("battery"), ctx()).reply == "The battery is at 64 percent and charging."
    monkeypatch.setattr(oc, "battery_status", lambda: (None, True))
    assert "no battery" in oc.run(oc.Command("battery"), ctx()).reply


def test_real_battery_query_does_not_crash() -> None:
    pct, charging = oc.battery_status()
    assert pct is None or 0 <= pct <= 100


def test_volume_sends_media_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = []
    monkeypatch.setattr(oc, "send_volume_key", lambda k: sent.append(k))
    assert oc.run(oc.Command("volume_up"), ctx(language=SN)).reply == "Ndawedzera izwi." and sent == ["volume_up"]


def test_folders_and_find_files(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    opened = []
    monkeypatch.setattr(oc, "open_path", opened.append)
    monkeypatch.setattr(oc, "known_folder", lambda n: tmp_path / n)
    (tmp_path / "Documents" / "work").mkdir(parents=True)
    (tmp_path / "Documents" / "work" / "Budget 2026.xlsx").write_text("x")
    (tmp_path / "Documents" / "notes.txt").write_text("x")
    r = oc.run(oc.Command("open_folder", {"folder": "Downloads"}), ctx())
    assert opened == [tmp_path / "Downloads"] and r.reply.startswith("I've opened your Downloads folder.")
    r = oc.run(oc.match("find a file called budget"), ctx())
    assert "Budget 2026.xlsx" in r.reply and "found 1" in r.reply
    oc.run(oc.match("open the first one"), ctx())
    assert opened[-1].name == "Budget 2026.xlsx"
    assert "couldn't find" in oc.run(oc.match("find a file called zebra"), ctx()).reply


def snapshot() -> ScreenSnapshot:
    els = [UIElement("e1", "Save", "ButtonControl", (0, 0, 1, 1), False),
           UIElement("e2", "Cancel", "ButtonControl", (0, 0, 1, 1), False),
           UIElement("e3", "Help centre", "HyperlinkControl", (0, 0, 1, 1), False),
           UIElement("e4", "Password", "EditControl", (0, 0, 1, 1), True)]
    return ScreenSnapshot(window_title="Notepad", elements=els, page_text="Dear Sir, hello.")


def reader() -> MagicMock:
    r = MagicMock()
    r.capture.return_value = snapshot()
    r.last_hwnd = 42
    return r


def test_read_screen_and_lists() -> None:
    c = ctx(reader=reader())
    r = oc.run(oc.Command("read_screen"), c)
    assert r.reply == "Notepad. Dear Sir, hello." and r.reply_language is None  # English: bridge translates
    assert oc.run(oc.Command("list_buttons"), c).reply == "2 buttons: Save; Cancel."
    assert oc.run(oc.Command("list_links"), c).reply == "1 links: Help centre."
    assert oc.run(oc.Command("read_screen"), ctx()).reply == "I can't see a window to work with."


def test_next_previous_walk_the_elements() -> None:
    c = ctx(reader=reader())
    assert oc.run(oc.Command("next"), c).reply == "Save, button"
    assert oc.run(oc.Command("next"), c).reply == "Cancel, button"
    assert oc.run(oc.Command("previous"), c).reply == "Save, button"
    assert oc.run(oc.Command("previous"), c).reply == "That's the first item."


def test_click_by_fuzzy_name_goes_through_the_executor() -> None:
    ex = MagicMock()
    ex.execute.return_value = ExecutionResult(True, False, "Clicked Save.")
    r = oc.run(oc.match("click the sav button"), ctx(reader=reader(), executor=ex))
    plan = ex.execute.call_args[0][0]
    assert plan.action == "click" and plan.element_id == "e1" and r.reply == "Clicked Save." and r.pending is None


def test_click_held_by_safety_lock_returns_pending() -> None:
    ex = MagicMock()
    ex.execute.return_value = ExecutionResult(False, True, "This looks risky. Say confirm to go ahead.")
    r = oc.run(oc.match("click cancel"), ctx(reader=reader(), executor=ex))
    assert r.pending is not None and r.pending.element_id == "e2" and "confirm" in r.reply


def test_click_never_targets_sensitive_fields_and_unknown_names_fall_through_online() -> None:
    ex = MagicMock()
    cmd = oc.match("click password")
    r = oc.run(cmd, ctx(reader=reader(), executor=ex))
    ex.execute.assert_not_called()
    assert r.handled and "couldn't find" in r.reply
    online()  # went online between match and run: let the agent try
    assert oc.run(cmd, ctx(reader=reader(), executor=ex)).handled is False


def test_scroll_and_press_key() -> None:
    ex = MagicMock()
    ex.execute.return_value = ExecutionResult(True, False, "")
    r = oc.run(oc.Command("scroll", {"dir": "up"}), ctx(executor=ex, language=SN))
    assert ex.execute.call_args[0][0].action == "scroll_up" and r.reply == "Ndakwira."
    dk = MagicMock()
    dk.press_key.return_value = True
    r = oc.run(oc.match("press esc"), ctx(desktop=dk, reader=reader()))
    dk.press_key.assert_called_with("escape", hwnd=42)
    assert r.reply == "Pressed escape."


def test_apps(monkeypatch: pytest.MonkeyPatch) -> None:
    dk = MagicMock()
    dk.launch_or_focus.return_value = 7
    rd = reader()
    assert oc.run(oc.match("open notepad"), ctx(desktop=dk, reader=rd)).reply.startswith("I've opened Notepad.")
    rd.set_target.assert_called_with(7)
    dk.launch_or_focus.return_value = None
    r = oc.run(oc.match("vhura notepad", SN), ctx(desktop=dk, language=SN))
    assert r.reply == "Ndine urombo, handina kukwanisa kuvhura Notepad." and r.reply_language is SN
    closed = []
    monkeypatch.setattr(oc, "close_window", closed.append)
    dk.find_window.return_value = None
    assert oc.run(oc.match("close notepad"), ctx(desktop=dk)).reply == "Notepad isn't open."
    dk.find_window.return_value = 9
    assert oc.run(oc.match("close notepad"), ctx(desktop=dk)).reply == "Closed Notepad." and closed == [9]


def test_run_never_raises() -> None:
    r = oc.run(oc.Command("read_screen"), ctx(reader=SimpleNamespace(capture=lambda: 1 / 0)))
    assert r.handled and r.reply
    assert oc.run(oc.Command("no_such_thing"), ctx()).handled is False


def test_help_and_mode_announcements() -> None:
    assert "batsira" in oc.offline_help(SN) and "help" in oc.offline_help(EN)
    assert oc.mode_announcement("full", SN) == "Tadzokera painternet."
    assert "internet" in oc.mode_announcement("basic", EN)
    assert "Windows voice" in oc.mode_announcement("minimal", SN)


@pytest.mark.parametrize("text,name", [
    ("find my electronics practical report", "electronics practical report"),
    ("search for my computer architecture assignment", "computer architecture assignment"),
    ("look for my lecture notes", "lecture notes"),
])
def test_find_my_document_phrasing(text: str, name: str) -> None:
    cmd = oc.match(text)
    assert cmd is not None and cmd.kind == "find_file" and cmd.args["name"] == name


@pytest.mark.parametrize("text", [
    "find the apply button", "find out the weather in harare", "find my email from viola",
    "find my way to the library", "search for mikroc documentation",
])
def test_find_phrasing_that_is_not_a_file_goes_to_the_agent(text: str) -> None:
    cmd = oc.match(text)
    assert cmd is None or cmd.kind != "find_file"


def test_offline_folder_question_is_answered_by_yes(tmp_path, monkeypatch) -> None:
    """#1: the folder reply asks "Shall I read out what's in it?"; offline, "yes" must answer it."""
    (tmp_path / "notes.txt").write_text("x")
    (tmp_path / "Lectures").mkdir()
    monkeypatch.setattr(oc, "known_folder", lambda name: tmp_path)
    monkeypatch.setattr(oc, "open_path", lambda p: None)
    r = oc.run(oc.match("open my documents"), ctx())
    assert r.reply.endswith("Shall I read out what's in it?")
    yes = oc.match("yes")
    assert yes is not None and yes.kind == "answer_yes"
    r = oc.run(yes, ctx())
    assert r.reply.startswith("The first 2 things in it are: Lectures folder; notes.txt.")
    assert oc.match("yes") is None  # answered: "yes" goes back to the brain / Safety Lock


def test_read_on_continues_what_sight_was_reading() -> None:
    from src.sight.sight import SightAnswer
    from src.sight.tasks import SightTask

    sight = SimpleNamespace(read_on=lambda: SightAnswer("The second part.", "offline", SightTask.READ_TEXT, "read"))
    for said in ("read on", "keep reading", "read more"):
        cmd = oc.match(said)
        assert cmd is not None and cmd.kind == "sight_more", said
        assert oc.run(cmd, oc.CommandContext(sight=sight)).reply == "The second part."


# ---------------------------------------------------------------- choosing AI models by voice

def _models(tmp_path, **env):
    from src.providers import Providers, load_profile

    env = {"CAIMEX_API_KEY": "sk-" + "x" * 32, **env}
    return Providers(load_profile(env, tmp_path / "p.json"), env, opener=lambda url, key: object(),
                     path=tmp_path / "p.json")


def _say(text, models):
    cmd = oc.match(text)
    assert cmd is not None and cmd.kind.startswith("models_"), text
    return oc.run(cmd, oc.CommandContext(models=models)).reply


def test_models_by_voice(tmp_path):
    from src.providers import Task

    pv = _models(tmp_path, OPENAI_API_KEY="sk-" + "y" * 32)
    assert _say("what models are you using", pv).startswith("Everything goes through CAIMEx")
    assert _say("use my models", pv).startswith("You haven't picked")
    reply = _say("use open ai for seeing", pv)
    assert reply.startswith("Done. I'm using OpenAI for seeing") and pv.provider(Task.VISION) == "openai"
    assert _say("use openai for deep thinking with gpt-4.1", pv) and pv.model(Task.CHAT_DEEP) == "gpt-4.1"
    assert "seeing uses OpenAI" in _say("which models are you using", pv)
    assert _say("let caimex choose", pv).startswith("Done. CAIMEx chooses") and pv.mode == "auto"
    assert _say("use my models again", pv).startswith("Done. I'm using your own") and pv.provider(Task.VISION) == "openai"
    assert _say("reset the models", pv).startswith("Done. Everything is back") and pv.provider(Task.VISION) == "caimex"


def test_model_voice_commands_explain_what_went_wrong(tmp_path):
    from src.providers import Task

    pv = _models(tmp_path)
    assert "OPENAI_API_KEY" in _say("use openai for seeing", pv) and pv.provider(Task.VISION) == "caimex"
    assert "can't do" in _say("use openrouter for speaking", pv)
    assert _say("use ollama for dancing", pv).startswith("I can pick models for")
    assert oc.run(oc.match("what models are you using"), oc.CommandContext()).reply.startswith("I can't change")


def test_offline_voice_and_local_chat_by_voice(tmp_path):
    from src.providers import Task

    pv = _models(tmp_path)
    assert "Windows voice" in _say("use the windows voice", pv) and pv.offline_engine(Task.TTS) == "sapi"
    assert _say("use the natural voice", pv) and pv.offline_engine(Task.TTS) == "kokoro"
    assert "Ollama" in _say("use a local model when offline", pv) and pv.offline_engine(Task.CHAT_FAST) == "ollama"
    assert _say("stop using the local model", pv) and pv.offline_engine(Task.CHAT_FAST) == "commands"
    assert oc.match("use the camera") is None or not oc.match("use the camera").kind.startswith("models_")


def test_key_combinations_by_voice_in_english_and_shona() -> None:
    """Live test: "tinya control n" was refused with "I can't press controln here." (in English)."""
    from src.actions.desktop import key_code

    assert key_code("control s") == "{Ctrl}s" and key_code("alt f4") == "{Alt}{F4}"
    assert key_code("control plus shift t") == "{Ctrl}{Shift}t" and key_code("page down") == "{PageDown}"
    assert key_code("a") is None  # bare letters are for "type"
    match = oc.match
    assert match("press control s", LanguageMode.EN).args == {"key": "control s"}
    assert match("tinya control n", LanguageMode.SN).args == {"key": "control n"}
    assert match("chengetedza", LanguageMode.SN).args["cmd"].args == {"name": "save"}
    assert match("tab itsva", LanguageMode.SN).args["cmd"].args == {"name": "new_tab"}


def test_typing_sends_unicode_characters_not_layout_keys() -> None:
    """Live test: letter-by-letter typing garbled Shona text; one atomic SendInput of Unicode
    characters can't be interleaved, and works for any letter whatever the keyboard layout."""
    from src.actions.desktop import unicode_key_events

    assert unicode_key_events("ab") == [(0, 97, 4), (0, 97, 6), (0, 98, 4), (0, 98, 6)]
    assert unicode_key_events("x\r\ny")[2:4] == [(0x0D, 0, 0), (0x0D, 0, 2)]  # a new line is Enter
    assert len(unicode_key_events("\U0001F600")) == 4  # outside the BMP: two UTF-16 units


def test_paste_text_gives_the_clipboard_back_and_never_drops_a_picture(monkeypatch) -> None:
    from src.actions import desktop as dk

    class FakeAuto:
        def __init__(self, formats: dict, text: str) -> None:
            self.formats, self.text, self.keys = formats, text, []

        def GetClipboardFormats(self) -> dict:  # noqa: N802 (uiautomation API)
            return self.formats

        def GetClipboardText(self) -> str:  # noqa: N802
            return self.text

        def SetClipboardText(self, text: str) -> bool:  # noqa: N802
            self.text = text
            self.keys.append(("clip", text))
            return True

        def SendKeys(self, keys: str, waitTime: float = 0) -> None:  # noqa: N802, N803
            self.keys.append(("keys", keys, self.text))

    fake = FakeAuto({13: "CF_UNICODETEXT"}, "the user's own copy")
    monkeypatch.setattr(dk, "auto", fake)
    assert dk.paste_text("Nhasi ndaedza Inzwi.", settle_s=0)
    assert ("keys", "{Ctrl}v", "Nhasi ndaedza Inzwi.") in fake.keys and fake.text == "the user's own copy"
    picture = FakeAuto({2: "CF_BITMAP"}, "")
    monkeypatch.setattr(dk, "auto", picture)
    assert not dk.paste_text("hello there", settle_s=0) and picture.keys == []
