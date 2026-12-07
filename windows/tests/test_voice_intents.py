"""Barge-in, earcons, microphone selection, settings persistence, intents, desktop helpers."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest

from src.core.contracts import LanguageMode
from src.actions.desktop import APPS, resolve_app
from src.brain.offline.intents import QUICK_TARGETS, check_mail, match_intent, unread_rows
from src.core.settings import SettingsStore
from src.speech.voice import EARCONS, VoiceIO


# --------------------------------------------------------------------------- barge-in
def test_stop_speaking_interrupts_playback_immediately() -> None:
    started = threading.Event()
    finished: dict[str, float] = {}

    def player(audio: bytes, suffix: str, stop_event: threading.Event) -> None:
        started.set()
        t0 = time.monotonic()
        while not stop_event.is_set() and time.monotonic() - t0 < 5:  # a "5 second" reply
            time.sleep(0.01)
        finished["elapsed"] = time.monotonic() - t0

    player.interruptible = True  # type: ignore[attr-defined]
    voice = VoiceIO(None, player=player, edge_tts_synth=lambda t, v: b"MP3")
    th = threading.Thread(target=voice.speak, args=("A long answer.", LanguageMode.EN))
    th.start()
    assert started.wait(2) and voice.speaking
    voice.stop_speaking()
    th.join(2)
    assert not th.is_alive() and finished["elapsed"] < 1.0 and not voice.speaking


def test_stop_before_playback_skips_audio() -> None:
    played: list[bytes] = []
    voice = VoiceIO(None, player=lambda a, s: played.append(a), edge_tts_synth=lambda t, v: b"MP3")

    def synth_then_barge(text: str, voice_name: str) -> bytes:
        voice.stop_speaking()  # user pressed Ctrl+Space while TTS was being generated
        return b"MP3"

    voice.edge_tts_synth = synth_then_barge
    voice.speak("hello", LanguageMode.EN)
    assert played == []


def test_new_speech_after_barge_in_plays() -> None:
    played: list[bytes] = []
    voice = VoiceIO(None, player=lambda a, s: played.append(a), edge_tts_synth=lambda t, v: b"MP3")
    voice.stop_speaking()
    voice.speak("next answer", LanguageMode.EN)
    assert played == [b"MP3"]


# --------------------------------------------------------------------------- earcons
def test_earcons_are_short_quiet_and_non_blocking() -> None:
    got: list[bytes] = []
    voice = VoiceIO(None, earcon_player=got.append)
    for kind in ("listening", "working", "done", "error"):
        voice.earcon(kind)
        assert sum(d for _f, d in EARCONS[kind]) <= 0.25  # subtle: a quarter second at most
    assert len(got) == 4 and all(w[:4] == b"RIFF" for w in got)
    voice.earcon_player = lambda w: (_ for _ in ()).throw(RuntimeError("no audio"))
    voice.earcon("done")  # never raises


# --------------------------------------------------------------------------- microphones
class FakeSD:
    def __init__(self) -> None:
        self.devices = [
            {"name": "Microsoft Sound Mapper - Input", "hostapi": 0, "max_input_channels": 2},
            {"name": "Microphone Array (AMD Audio Dev", "hostapi": 0, "max_input_channels": 2},
            {"name": "Headset (Galaxy Buds)", "hostapi": 0, "max_input_channels": 1},
            {"name": "Speakers (Realtek)", "hostapi": 0, "max_input_channels": 0},
            {"name": "Primary Sound Capture Driver", "hostapi": 1, "max_input_channels": 2},
            {"name": "Microphone Array (AMD Audio Device)", "hostapi": 1, "max_input_channels": 2},
        ]
        self.streams: list[dict] = []
        self.bad: set[int] = set()

    def query_devices(self, kind: str | None = None) -> Any:
        return {"hostapi": 0} if kind == "input" else self.devices

    def check_input_settings(self, device: int | None = None, **_k: Any) -> None:
        if device in self.bad:
            raise RuntimeError("Invalid device")

    def InputStream(self, **kw: Any) -> Any:
        self.streams.append(kw)
        return type("S", (), {"start": lambda s: None, "stop": lambda s: None, "close": lambda s: None})()


def test_list_input_devices_dedupes_and_uses_full_names() -> None:
    voice = VoiceIO(None, recorder_backend=FakeSD())
    assert voice.list_input_devices() == [
        {"index": 1, "name": "Microphone Array (AMD Audio Device)"},
        {"index": 2, "name": "Headset (Galaxy Buds)"},
    ]


def test_switch_mic_immediately_even_while_recording() -> None:
    sd = FakeSD()
    voice = VoiceIO(None, recorder_backend=sd)
    voice.start_recording()
    assert sd.streams[-1]["device"] is None
    assert voice.set_input_device("Headset")
    assert voice.input_device == 2 and voice.input_device_name == "Headset (Galaxy Buds)"
    assert sd.streams[-1]["device"] == 2  # stream restarted on the new mic, no app restart
    voice.stop_recording()
    assert voice.set_input_device(None) and voice.input_device is None


def test_unusable_or_missing_mic_keeps_previous_choice() -> None:
    sd = FakeSD()
    sd.bad = {2}
    voice = VoiceIO(None, recorder_backend=sd, input_device="Microphone Array (AMD Audio Device)")
    assert voice.input_device == 1
    assert not voice.set_input_device("Headset (Galaxy Buds)")
    assert not voice.set_input_device("Unplugged")
    assert voice.input_device == 1


def test_real_device_listing_does_not_crash() -> None:
    voice = VoiceIO(None)
    devices = voice.list_input_devices()  # real sounddevice if present; [] otherwise
    assert isinstance(devices, list)


# --------------------------------------------------------------------------- settings
def test_settings_persist_and_legacy_auto(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    store = SettingsStore(path)
    assert store.settings.language_mode is LanguageMode.EN and store.settings.mic_name is None
    store.update(language="nd", mic_name="USB Headset")
    again = SettingsStore(path)
    assert again.settings.language_mode is LanguageMode.ND and again.settings.mic_name == "USB Headset"
    path.write_text('{"language": "auto"}', encoding="utf-8")
    assert SettingsStore(path).settings.language_mode is LanguageMode.EN
    path.write_text("{not json", encoding="utf-8")
    assert SettingsStore(path).settings.language_mode is LanguageMode.EN


# --------------------------------------------------------------------------- intents
@pytest.mark.parametrize("text", [
    "Any new mail?", "any new emails", "Check my Gmail", "check my email please", "Do I have any mail?",
    "read my inbox", "Tarisa email yangu", "hlola i-email yami",
])
def test_mail_intent(text: str) -> None:
    intent = match_intent(text)
    assert intent is not None and intent.kind == "check_mail"


@pytest.mark.parametrize("text,key", [
    ("Open Chrome", "chrome"), ("open google chrome please", "chrome"), ("launch the browser", "chrome"),
    ("Open YouTube", "youtube"), ("open whatsapp web", "whatsapp"), ("Open WhatsApp", "whatsapp"),
    ("open gmail", "gmail"), ("vhura YouTube", "youtube"), ("vula i chrome", None),
])
def test_quick_launch_intent(text: str, key: str | None) -> None:
    intent = match_intent(text)
    if key is None:
        assert intent is None or intent.kind != "open" or intent.target.key == "chrome"
    else:
        assert intent is not None and intent.kind == "open" and intent.target.key == key


@pytest.mark.parametrize("text", [
    "Open Chrome, go to google.com, search for Bulawayo weather, and tell me what you see",
    "send an email to Tendai", "click the inbox link and open the first message", "summarize this page",
    "auto detect",
])
def test_compound_or_other_requests_go_to_agent(text: str) -> None:
    intent = match_intent(text)
    assert intent is None


def test_language_intents_have_no_auto() -> None:
    assert match_intent("Switch to Shona").language is LanguageMode.SN
    assert match_intent("switch to ndebele").language is LanguageMode.ND
    assert match_intent("switch to English").language is LanguageMode.EN


def test_unread_rows_filter() -> None:
    rows = ["unread, Bank, Statement ready", "Read one", "Unread , Tendai, Hi"]
    assert unread_rows(rows) == ["unread, Bank, Statement ready", "Unread , Tendai, Hi"]


class MailReader:
    def __init__(self, snaps: list[tuple[str, list[str], str]]) -> None:
        self.snaps = snaps
        self.last_rows: list[str] = []
        self.last_hwnd = None

    def set_target(self, hwnd: int) -> None:
        self.last_hwnd = hwnd

    def capture(self) -> Any:
        from src.core.contracts import ScreenSnapshot

        title, rows, text = self.snaps.pop(0) if len(self.snaps) > 1 else self.snaps[0]
        self.last_rows = rows
        return ScreenSnapshot(title, [], text)


class MailDesktop:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def open_url(self, url: str) -> int:
        self.urls.append(url)
        return 5

    def screenshot(self, hwnd: Any) -> bytes:
        return b"PNG"


class MailBrain:
    def __init__(self, summary: str = "", vision: str = "") -> None:
        self.summary, self.vision = summary, vision
        self.content = ""

    def ask_text(self, instruction: str, content: str, language: LanguageMode, **_k: Any) -> str:
        self.content = content
        return self.summary

    def describe_image(self, png: bytes, q: str, language: LanguageMode) -> str:
        return self.vision


def test_check_mail_waits_for_rows_then_summarises() -> None:
    reader = MailReader([("Gmail", [], ""), ("Inbox (2) - me@x - Gmail", [
        "unread, NUST, Exam timetable, 08:00", "unread, Tendai, Lunch?, 07:30", "Promo, 1 Dec"],
        "Inbox 2 unread")])
    brain = MailBrain(summary="You have 2 unread emails: NUST about the exam timetable, and Tendai.")
    out = check_mail(MailDesktop(), reader, brain, LanguageMode.EN, sleep=lambda s: None)
    assert out.startswith("You have 2 unread")
    assert "Inbox unread count: 2" in brain.content and "Promo" not in brain.content


def test_check_mail_vision_fallback_when_no_rows() -> None:
    reader = MailReader([("Inbox - Gmail", [], "")])
    brain = MailBrain(summary="One unread email from the bank.", vision="Bold row: Bank - Statement")
    out = check_mail(MailDesktop(), reader, brain, LanguageMode.EN, load_timeout=0.01, sleep=lambda s: None)
    assert out == "One unread email from the bank." and "Bold row: Bank" in brain.content


def test_check_mail_sign_in_page() -> None:
    reader = MailReader([("Gmail - Sign in - Google Accounts", [], "")])
    out = check_mail(MailDesktop(), reader, MailBrain(), LanguageMode.SN, sleep=lambda s: None)
    assert "Gmail" in out and "pinde" in out  # localized (Shona) sign-in message


def test_quick_targets_cover_required_shortcuts() -> None:
    assert QUICK_TARGETS["gmail"].url.startswith("https://mail.google.com")
    assert QUICK_TARGETS["youtube"].url == "https://www.youtube.com"
    assert QUICK_TARGETS["whatsapp"].url == "https://web.whatsapp.com"
    assert QUICK_TARGETS["chrome"].app == "chrome"


# --------------------------------------------------------------------------- desktop helpers
@pytest.mark.parametrize("name,key", [("Chrome", "chrome"), ("google chrome", "chrome"), ("calc", "calculator"),
                                      ("Notepad.exe", "notepad"), ("windows settings", "settings"),
                                      ("cmd", None), ("powershell", None)])
def test_resolve_app_allowlist(name: str, key: str | None) -> None:
    spec = resolve_app(name)
    assert (spec.key if spec else None) == key
    assert "cmd" not in APPS and "powershell" not in APPS


def test_warm_up_prerenders_earcons() -> None:
    got: list[bytes] = []
    voice = VoiceIO(None, earcon_player=got.append)
    voice.warm_up()
    assert set(voice._earcon_cache) == set(EARCONS) and got == []  # nothing played
