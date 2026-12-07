"""Integration tests for src/main.py wiring (no network, mic, speakers or real windows)."""

from __future__ import annotations

from typing import Any, Callable

import pytest

from src.core.contracts import (
    ACTIONS,
    SENSITIVE_KEYWORDS,
    ActionPlan,
    HUDState,
    LanguageMode,
    ModelTier,
    RiskLevel,
    ScreenSnapshot,
    UIElement,
)
from src.actions.executor import Executor
from src.main import InzwiApp, is_confirmation


@pytest.fixture(autouse=True)
def _private_profile(tmp_path, monkeypatch) -> None:
    """Never read or write the real Inzwi profile.json in APPDATA from tests."""
    monkeypatch.setenv("INZWI_PROFILE_PATH", str(tmp_path / "profile.json"))


# --------------------------------------------------------------------------- fakes
class FakeHUD:
    def __init__(self) -> None:
        self.states: list[HUDState] = []
        self.cb: dict[str, Any] = {}
        self.mic_provider: Callable | None = None

    def hwnd(self) -> int:
        return 4242

    def update(self, state: HUDState) -> None:
        self.states.append(state)

    @property
    def last(self) -> HUDState:
        return self.states[-1]

    def show_safety_lock(self, plan: ActionPlan) -> None: ...
    def hide_safety_lock(self) -> None: ...

    def on_text_submit(self, cb: Callable[[str], None]) -> None:
        self.cb["text"] = cb

    def on_push_to_talk(self, pressed: Callable[[], None], released: Callable[[], None]) -> None:
        self.cb["ptt"] = (pressed, released)

    def on_language_change(self, cb: Callable[[LanguageMode], None]) -> None:
        self.cb["lang"] = cb

    def on_confirm(self, cb: Callable[[], None]) -> None:
        self.cb["confirm"] = cb

    def on_cancel(self, cb: Callable[[], None]) -> None:
        self.cb["cancel"] = cb

    def on_mic_change(self, cb: Callable[[str | None], None]) -> None:
        self.cb["mic"] = cb

    def on_quick_launch(self, cb: Callable[[str], None]) -> None:
        self.cb["quick"] = cb

    def on_restart(self, cb: Callable[[], None]) -> None:
        self.cb["restart"] = cb

    def on_quit(self, cb: Callable[[], None]) -> None:
        self.cb["quit"] = cb

    def set_mic_provider(self, provider: Callable) -> None:
        self.mic_provider = provider


class FakeVoice:
    def __init__(self, transcript: str = "", devices: list[str] | None = None) -> None:
        self.transcript = transcript
        self.spoken: list[tuple[str, LanguageMode]] = []
        self.chimes: list[str] = []
        self.earcons: list[str] = []
        self.recording = False
        self.stops = 0
        self.devices = devices if devices is not None else ["Microphone Array", "USB Headset"]
        self.input_device: int | None = None
        self.input_device_name = "System default"

    def start_recording(self) -> None:
        self.recording = True

    def stop_recording(self) -> bytes:
        self.recording = False
        return b"RIFF-fake"

    def transcribe(self, wav: bytes, language_mode: LanguageMode | None = None) -> str:
        return self.transcript

    def speak(self, text: str, language_mode: LanguageMode) -> None:
        self.spoken.append((text, language_mode))

    def stop_speaking(self) -> None:
        self.stops += 1

    def play_chime(self, kind: str) -> None:
        self.chimes.append(kind)

    def earcon(self, kind: str) -> None:
        self.earcons.append(kind)

    def list_input_devices(self) -> list[dict]:
        return [{"index": i + 1, "name": n} for i, n in enumerate(self.devices)]

    def set_input_device(self, name: str | None) -> bool:
        if name is None:
            self.input_device, self.input_device_name = None, "System default"
            return True
        if name not in self.devices:
            return False
        self.input_device, self.input_device_name = self.devices.index(name) + 1, name
        return True


class FakeControl:
    def __init__(self) -> None:
        self.clicks = 0

    def Click(self, **_kw: Any) -> None:
        self.clicks += 1


class FakeReader:
    def __init__(self, names: list[str]) -> None:
        self.elements = [UIElement(str(i), n, "ButtonControl", (0, 0, 10, 10)) for i, n in enumerate(names)]
        self.controls = {e.id: FakeControl() for e in self.elements}
        self.ignored: set[int] = set()
        self.captures = 0
        self.last_hwnd: int | None = None
        self.last_rows: list[str] = []

    def add_ignored_hwnd(self, hwnd: int) -> None:
        self.ignored.add(hwnd)

    def remember_foreground_window(self) -> None: ...

    def set_target(self, hwnd: int) -> None:
        self.last_hwnd = hwnd

    def capture(self) -> ScreenSnapshot:
        self.captures += 1
        return ScreenSnapshot("Test page", list(self.elements), "page text " * 30)

    def get_control(self, element_id: str) -> Any:
        return self.controls.get(element_id)

    def get_element(self, element_id: str) -> UIElement | None:
        return next((e for e in self.elements if e.id == element_id), None)

    def window_control(self) -> Any:
        return None


class FakeBrain:
    openai = object()

    def __init__(self, plans: list[ActionPlan]) -> None:
        self.plans = list(plans)
        self.calls: list[tuple[str, LanguageMode, int]] = []
        self.contexts: list[dict | None] = []

    def choose_tier(self, text: str) -> ModelTier:
        return ModelTier.REASONING if "summar" in text else ModelTier.FAST

    def plan(self, text: str, snapshot: ScreenSnapshot, language_mode: LanguageMode, *,
             history: list[str] | None = None, step: int = 1, final: bool = False,
             context: dict | None = None) -> ActionPlan:
        self.calls.append((text, language_mode, step))
        self.contexts.append(context)
        return self.plans.pop(0)

    def describe_image(self, png: bytes, question: str, language: LanguageMode) -> str:
        return ""

    def ask_text(self, instruction: str, content: str, language: LanguageMode, **_kw: Any) -> str:
        return ""


class FakeDesktop:
    def __init__(self, ok: bool = True) -> None:
        self.ok = ok
        self.opened: list[str] = []
        self.urls: list[str] = []

    def launch_or_focus(self, name: str) -> int | None:
        self.opened.append(name)
        return 777 if self.ok else None

    def open_url(self, url: str) -> int | None:
        self.urls.append(url)
        return 777 if self.ok else None

    def press_key(self, key: str, hwnd: int | None = None, control: Any = None) -> bool:
        return True

    def screenshot(self, hwnd: int | None) -> bytes:
        return b""


class FakeSettingsStore:
    def __init__(self, language: str = "en", mic: str | None = None) -> None:
        from src.core.settings import Settings

        self.settings = Settings(language=language, mic_name=mic, setup_done=True)  # a set-up user
        self.saves = 0

    def update(self, **changes: Any) -> None:
        for k, v in changes.items():
            setattr(self.settings, k, v)
        self.saves += 1


class NoHighlight:
    def show(self, rect: Any, ms: int) -> None: ...


def plan(action: str = "click", element_id: str | None = "0", risk: RiskLevel = RiskLevel.LOW,
         reply: str = "Clicking Apply.", new_language: LanguageMode | None = None,
         tier: ModelTier = ModelTier.FAST, text: str | None = None, done: bool = True) -> ActionPlan:
    return ActionPlan(action, element_id, text, reply, new_language, risk, tier, "r", done=done)


def make_app(plans: list[ActionPlan], names: list[str] | None = None, transcript: str = "",
             settings: FakeSettingsStore | None = None, voice: FakeVoice | None = None) -> tuple:
    hud, voice, reader = FakeHUD(), voice or FakeVoice(transcript), FakeReader(names or ["Apply", "Submit"])
    brain, desktop = FakeBrain(plans), FakeDesktop()
    ex = Executor(reader, highlight_ms=0, highlighter=NoHighlight(), desktop=desktop, sleep=lambda s: None)
    app = InzwiApp(hud=hud, brain=brain, voice=voice, reader=reader, executor=ex, desktop=desktop,
                   settings=settings or FakeSettingsStore(), run_sync=True)
    app.agent._sleep = lambda s: None
    return app, hud, voice, reader, brain


# --------------------------------------------------------------------------- basics
def test_hud_window_is_ignored_by_reader() -> None:
    _, _, _, reader, _ = make_app([])
    assert 4242 in reader.ignored


def test_default_language_is_english_and_auto_is_gone() -> None:
    _, hud, *_ = make_app([])
    assert hud.last.language_mode is LanguageMode.EN
    assert HUDState().language_mode is LanguageMode.EN
    assert {m.value for m in LanguageMode} == {"en", "sn", "nd"}


def test_saved_language_restored_and_legacy_auto_maps_to_english() -> None:
    _, hud, *_ = make_app([], settings=FakeSettingsStore(language="nd"))
    assert hud.last.language_mode is LanguageMode.ND
    _, hud2, *_ = make_app([], settings=FakeSettingsStore(language="auto"))
    assert hud2.last.language_mode is LanguageMode.EN


def test_text_input_runs_full_pipeline() -> None:
    app, hud, voice, reader, brain = make_app([plan()])
    hud.cb["text"]("click apply")
    assert reader.captures == 1 and brain.calls == [("click apply", LanguageMode.EN, 1)]
    assert reader.controls["0"].clicks == 1
    assert voice.spoken[-1][0] == "Clicking Apply."
    assert hud.last.status == "Ready" and hud.last.transcript == "click apply"
    assert "working" in voice.earcons and voice.earcons[-1] == "done"


def test_push_to_talk_runs_same_pipeline() -> None:
    app, hud, voice, reader, brain = make_app([plan()], transcript="click apply")
    pressed, released = hud.cb["ptt"]
    pressed()
    assert voice.recording and hud.last.status == "Listening" and voice.earcons == ["listening"]
    released()
    assert reader.controls["0"].clicks == 1
    assert brain.calls[0][0] == "click apply"


def test_empty_transcript_asks_again() -> None:
    app, hud, voice, reader, brain = make_app([], transcript="")
    pressed, released = hud.cb["ptt"]
    pressed(); released()
    assert brain.calls == [] and "didn't catch" in voice.spoken[-1][0]
    assert voice.earcons[-1] == "error"


def test_model_badge_follows_tier() -> None:
    app, hud, *_ = make_app([plan("summarize", None, tier=ModelTier.REASONING, reply="Summary.")])
    hud.cb["text"]("summarize this page")
    assert hud.last.active_model_tier is ModelTier.REASONING


# --------------------------------------------------------------------------- multi-step via main
def test_multi_step_request_runs_in_one_flow() -> None:
    plans = [
        plan("open_url", None, text="https://www.google.com", reply="Opening Google.", done=False),
        plan("type", "0", text="Bulawayo weather", reply="Searching.", done=False),
        plan("speak_only", None, reply="It is 27 degrees and sunny in Bulawayo."),
    ]
    app, hud, voice, reader, brain = make_app(plans, names=["Search"])
    hud.cb["text"]("Open Chrome, go to google.com, search for Bulawayo weather, and tell me what you see")
    assert [c[2] for c in brain.calls] == [1, 2, 3]
    assert app.desktop.urls == ["https://www.google.com"] and reader.last_hwnd == 777
    assert voice.spoken[-1][0] == "It is 27 degrees and sunny in Bulawayo."
    assert any(s.status.startswith("Working · step 2/") for s in hud.states)
    assert hud.last.status == "Ready"


# --------------------------------------------------------------------------- Safety Lock
def test_safety_lock_then_hud_confirm() -> None:
    app, hud, voice, reader, _ = make_app([plan(element_id="1", risk=RiskLevel.HIGH, reply="This will submit.")])
    hud.cb["text"]("submit the form")
    assert reader.controls["1"].clicks == 0
    assert hud.last.pending_confirmation is not None and hud.last.status == "Safety Lock"
    assert "Safety Lock" in voice.spoken[-1][0] and "warning" in voice.chimes
    hud.cb["confirm"]()
    assert reader.controls["1"].clicks == 1
    assert hud.last.pending_confirmation is None and hud.last.status == "Ready"


def test_safety_lock_then_hud_cancel() -> None:
    app, hud, voice, reader, _ = make_app([plan(element_id="1")])  # keyword gate: "Submit"
    hud.cb["text"]("press submit")
    hud.cb["cancel"]()
    assert reader.controls["1"].clicks == 0
    assert hud.last.pending_confirmation is None and "Cancelled" in voice.spoken[-1][0]


@pytest.mark.parametrize("answer,clicked", [("Confirm", 1), ("yes please", 1), ("hongu", 1), ("yebo", 1),
                                            ("no", 0), ("cancel", 0), ("what is this?", 0)])
def test_spoken_answer_to_safety_lock(answer: str, clicked: int) -> None:
    app, hud, voice, reader, brain = make_app([plan(element_id="1", risk=RiskLevel.HIGH)])
    hud.cb["text"]("submit")
    hud.cb["text"](answer)
    assert reader.controls["1"].clicks == clicked
    assert len(brain.calls) == 1  # the answer never goes to the LLM
    assert hud.last.pending_confirmation is None


@pytest.mark.parametrize("mode,ask_word,cancel_text", [
    (LanguageMode.SN, "Hongu", "Ndamisa"),
    (LanguageMode.ND, "Yebo", "Ngiyekile"),
])
def test_safety_lock_prompt_localized(mode: LanguageMode, ask_word: str, cancel_text: str) -> None:
    app, hud, voice, reader, _ = make_app([plan(element_id="1", risk=RiskLevel.HIGH, reply="<local description>")])
    app.english_voice_only = False  # native-language replies (INZWI_SPEAK_LANGUAGE=native)
    hud.cb["lang"](mode)
    hud.cb["text"]("submit")
    text, lang = voice.spoken[-1]
    assert text.startswith("Safety Lock: <local description>") and ask_word in text
    assert lang is mode
    hud.cb["text"]("kwete")
    assert cancel_text in voice.spoken[-1][0] and reader.controls["1"].clicks == 0


def test_english_lock_keeps_executor_message() -> None:
    app, hud, voice, *_ = make_app([plan(element_id="1", risk=RiskLevel.HIGH)])
    hud.cb["text"]("submit the form")
    assert voice.spoken[-1][0] == "Safety Lock: this will click on 'Submit'. Say Confirm to proceed, or Cancel to stop."


def test_high_risk_speak_only_is_not_locked() -> None:
    app, hud, voice, *_ = make_app([plan("speak_only", None, risk=RiskLevel.HIGH, reply="I won't.")])
    hud.cb["text"]("delete everything")
    assert hud.last.pending_confirmation is None and voice.spoken[-1][0] == "I won't."


# --------------------------------------------------------------------------- language lock
@pytest.mark.parametrize("utterance,mode,confirmation", [
    ("Switch to Shona", LanguageMode.SN, "Zvino ndichataura chiShona."),
    ("Switch to Ndebele", LanguageMode.ND, "Sengizakhuluma isiNdebele."),
    ("Switch to English", LanguageMode.EN, "Okay, I will speak English now."),
])
def test_voice_language_switch_is_instant_and_saved(utterance: str, mode: LanguageMode, confirmation: str) -> None:
    store = FakeSettingsStore(language="sn" if mode is LanguageMode.EN else "en")
    app, hud, voice, _, brain = make_app([], settings=store)
    app.english_voice_only = False  # native-language replies (INZWI_SPEAK_LANGUAGE=native)
    hud.cb["text"](utterance)
    assert brain.calls == []  # deterministic: no LLM round trip
    assert hud.last.language_mode is mode and store.settings.language == mode.value
    assert voice.spoken[-1] == (confirmation, mode)


def test_auto_detect_request_is_not_a_language_switch() -> None:
    app, hud, voice, _, brain = make_app([plan("speak_only", None, reply="ok")])
    hud.cb["text"]("auto detect my language")
    assert hud.last.language_mode is LanguageMode.EN and len(brain.calls) == 1


def test_language_pill_updates_brain_input_and_settings() -> None:
    store = FakeSettingsStore()
    app, hud, voice, _, brain = make_app([plan("speak_only", None, reply="Ndeipi")], settings=store)
    app.english_voice_only = False  # native-language replies (INZWI_SPEAK_LANGUAGE=native)
    hud.cb["lang"](LanguageMode.SN)
    assert hud.last.language_mode is LanguageMode.SN and store.settings.language == "sn"
    assert voice.spoken[-1][1] is LanguageMode.SN
    hud.cb["text"]("verenga peji")
    assert brain.calls[-1][1] is LanguageMode.SN


def test_shona_words_in_english_mode_do_not_switch_language() -> None:
    app, hud, voice, _, brain = make_app([plan("speak_only", None, reply="Okay.")])
    hud.cb["text"]("ndapota verenga peji iri")
    assert hud.last.language_mode is LanguageMode.EN  # the pick stays English
    # ...but the turn is heard as Shona; with no translator the brain gets the Shona words as Shona.
    assert brain.calls[-1][1] is LanguageMode.SN


def test_llm_language_switch_updates_pill() -> None:
    app, hud, voice, _, brain = make_app([
        plan("speak_only", None, reply="Sengikhuluma isiNdebele.", new_language=LanguageMode.ND),
    ])
    hud.cb["text"]("ngicela ukhulume ngesindebele")  # not caught by the regex -> LLM decides
    assert hud.last.language_mode is LanguageMode.ND


# --------------------------------------------------------------------------- barge-in
def test_new_request_stops_speech_and_the_task_carries_on_in_the_background() -> None:
    """The user talks mid-task: speech stops at once, the task keeps going in the background and
    its result is spoken (named) when it's done. "Stop" ends it."""
    app, hud, voice, reader, brain = make_app([])
    seen: list[bool] = []

    class SlowAgent:
        screen_lock = None

        def run(self, goal: str, language: LanguageMode, on_step: Any = None,
                should_stop: Callable[[], bool] = lambda: False, **kw: Any) -> Any:
            hud.cb["ptt"][0]()  # user presses Ctrl+Space mid-task
            seen.append(should_stop())
            from src.brain.online.agent_loop import AgentOutcome
            return AgentOutcome(reply="The news is open.", steps=["1. open_url -> OK"], succeeded=True)

    app.agent = SlowAgent()
    before = voice.stops
    hud.cb["text"]("open the news")
    assert seen == [False] and voice.stops > before
    assert voice.spoken and voice.spoken[-1][0].startswith("About open the news") and "news is open" in voice.spoken[-1][0]
    assert hud.last.status == "Listening"  # the window stays on the new request


def test_stop_ends_background_tasks_too() -> None:
    app, hud, voice, reader, brain = make_app([])
    seen: list[bool] = []

    class SlowAgent:
        screen_lock = None

        def run(self, goal: str, language: LanguageMode, on_step: Any = None,
                should_stop: Callable[[], bool] = lambda: False, **kw: Any) -> Any:
            hud.cb["ptt"][0]()
            app.stop_everything()  # the user said "stop"
            seen.append(should_stop())
            from src.brain.online.agent_loop import AgentOutcome
            return AgentOutcome(cancelled=True)

    app.agent = SlowAgent()
    hud.cb["text"]("open the news")
    assert seen == [True] and voice.spoken == []


def test_stale_job_never_speaks() -> None:
    app, hud, voice, *_ = make_app([])
    gen = app._new_request()
    app._new_request()
    app._finish("old answer", gen)
    assert voice.spoken == []


# --------------------------------------------------------------------------- quick launch / mail
@pytest.mark.parametrize("utterance,kind,value", [
    ("Open Chrome", "app", "chrome"),
    ("open YouTube", "url", "https://www.youtube.com"),
    ("Open WhatsApp Web", "url", "https://web.whatsapp.com"),
])
def test_quick_launch_by_voice(utterance: str, kind: str, value: str) -> None:
    app, hud, voice, reader, brain = make_app([])
    hud.cb["text"](utterance)
    assert brain.calls == []
    got = app.desktop.opened if kind == "app" else app.desktop.urls
    assert got == [value] and reader.last_hwnd == 777
    assert voice.spoken[-1][0].startswith("I've opened") and voice.spoken[-1][0].endswith("?")


def test_quick_launch_from_settings_and_failure_message() -> None:
    app, hud, voice, *_ = make_app([])
    hud.cb["quick"]("chrome")
    assert app.desktop.opened == ["chrome"]
    app.desktop.ok = False
    hud.cb["quick"]("settings")
    assert "couldn't open" in voice.spoken[-1][0] and voice.earcons[-1] == "error"


def test_any_new_mail_reads_unread_rows() -> None:
    app, hud, voice, reader, brain = make_app([])
    reader.last_rows = ["unread, NUST Bursary, Bursary results are out, 10:02",
                        "unread, Tendai, Lunch tomorrow?, 09:15", "Old newsletter, 4 Dec"]
    hud.cb["text"]("Any new mail?")
    assert app.desktop.urls == ["https://mail.google.com/mail/u/0/#inbox"]
    assert brain.calls == []
    assert voice.spoken[-1][0] == "You have 2 unread emails."  # offline fallback summary


def test_gmail_settings_button_runs_mail_check() -> None:
    app, hud, voice, reader, _ = make_app([])
    reader.last_rows = ["Old newsletter, 4 Dec"]
    hud.cb["quick"]("gmail")
    assert app.desktop.urls and "don't see any unread" in voice.spoken[-1][0]


# --------------------------------------------------------------------------- microphone
def test_mic_provider_and_switch_saves_setting() -> None:
    store = FakeSettingsStore()
    app, hud, voice, *_ = make_app([], settings=store)
    names, selected = hud.mic_provider()
    assert names == ["Microphone Array", "USB Headset"] and selected is None
    hud.cb["mic"]("USB Headset")
    assert voice.input_device_name == "USB Headset" and store.settings.mic_name == "USB Headset"
    assert hud.mic_provider()[1] == "USB Headset"
    hud.cb["mic"]("Unplugged Mic")
    assert voice.input_device_name == "USB Headset" and "not available" in hud.last.error_message


def test_saved_mic_applied_at_startup() -> None:
    voice = FakeVoice()
    make_app([], settings=FakeSettingsStore(mic="USB Headset"), voice=voice)
    assert voice.input_device_name == "USB Headset"


# --------------------------------------------------------------------------- resilience / misc
def test_worker_errors_never_crash() -> None:
    class Boom(FakeBrain):
        def plan(self, *a: Any, **k: Any) -> ActionPlan:
            raise RuntimeError("network down")

    hud, voice, reader = FakeHUD(), FakeVoice(), FakeReader(["Apply"])
    app = InzwiApp(hud=hud, brain=Boom([]), voice=voice, reader=reader, desktop=FakeDesktop(),
                   executor=Executor(reader, highlight_ms=0, highlighter=NoHighlight(), desktop=FakeDesktop()),
                   settings=FakeSettingsStore(), run_sync=True)
    hud.cb["text"]("click apply")
    assert hud.last.status == "Ready" and voice.spoken and voice.earcons[-1] == "error"


def test_offline_mode_warning_when_no_api_key() -> None:
    class Offline(FakeBrain):
        openai = None

    hud = FakeHUD()
    InzwiApp(hud=hud, brain=Offline([]), voice=FakeVoice(), reader=FakeReader([]), desktop=FakeDesktop(),
             executor=Executor(FakeReader([]), highlight_ms=0, highlighter=NoHighlight(), desktop=FakeDesktop()),
             settings=FakeSettingsStore(), run_sync=True)
    # No key: say there's no AI credit and how to get it (the spoken setup, or App Settings).
    assert "AI credit" in (hud.last.error_message or "") and "set up Inzwi" in hud.last.error_message


def test_restart_and_quit(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.main as main_mod

    launched: list = []
    monkeypatch.setattr(main_mod.subprocess, "Popen", lambda *a, **k: launched.append(a[0]))
    app, hud, *_ = make_app([])
    quits: list = []
    hud.app = type("A", (), {"quit": lambda self: quits.append(1)})()
    hud.cb["restart"]()
    assert launched and launched[0][1:] == ["-m", "src.main"] and quits == [1]
    hud.cb["quit"]()
    assert quits == [1, 1]


def test_is_confirmation() -> None:
    assert is_confirmation("Confirm") and is_confirmation("Yes, do it")
    assert not is_confirmation("no") and not is_confirmation("cancel")


def test_contract_actions_and_keywords() -> None:
    assert {"open_app", "open_url", "press_key", "wait", "look"} <= set(ACTIONS)
    assert {"card", "cvc"} <= set(SENSITIVE_KEYWORDS)


@pytest.mark.parametrize("name,sensitive", [("Card", True), ("Card number", True), ("cardNumber", True),
                                            ("CVC", True), ("Cards", False), ("Discard", False)])
def test_card_keyword_is_whole_word(name: str, sensitive: bool) -> None:
    from src.screen.screen_reader import ScreenReader

    assert ScreenReader.is_sensitive(name, "", False) is sensitive


def test_ctrl_c_quits_the_app() -> None:
    """Qt's event loop swallowed Ctrl+C; run() now routes SIGINT/SIGTERM to quit()."""
    import signal

    app, hud, voice, reader, brain = make_app([])
    quits: list[int] = []
    app.quit = lambda: quits.append(1)  # type: ignore[method-assign]
    old = signal.getsignal(signal.SIGINT)
    try:
        app._quit_on_signals()
        signal.getsignal(signal.SIGINT)(signal.SIGINT, None)
        assert quits == [1]
    finally:
        signal.signal(signal.SIGINT, old)


def test_inzwi_appui_windows_are_recognised_as_inzwis_own(monkeypatch) -> None:
    import src.actions.desktop as desktop
    from src import main as main_mod

    monkeypatch.setattr(desktop, "window_exe", lambda h: "inzwi.appui.exe" if h == 7 else "chrome.exe")
    assert main_mod._is_inzwi_ui_window(7) and not main_mod._is_inzwi_ui_window(8)


# --------------------------------------------------------------------------- access modes
def test_let_me_use_the_computer_minimises_and_stops_ai_driving() -> None:
    from src.control.offline.access import PROFILE, SMART

    app, hud, voice, reader, brain = make_app([])
    calls: list[str] = []
    hud.minimise = lambda: calls.append("minimise")
    hud.restore = lambda: calls.append("restore")
    try:
        hud.cb["text"]("let me use the computer")
        assert calls == ["minimise"] and "computer is yours" in voice.spoken[-1][0]
        assert "access_mode" in (app._context() or {})
        hud.cb["text"]("you take over")
        assert calls == ["minimise", "restore"] and "smart mode" in voice.spoken[-1][0]
    finally:
        PROFILE.set(SMART)


def test_mouse_check_in_yes_switches_to_hybrid() -> None:
    from src.control.offline.access import HYBRID, PROFILE, SMART

    app, hud, voice, reader, brain = make_app([])
    hud.minimise = lambda: None
    try:
        app._check_in()
        assert "moving the mouse" in voice.spoken[-1][0]
        hud.cb["text"]("yes")
        assert PROFILE.name == HYBRID
    finally:
        PROFILE.set(SMART)


def test_out_of_credit_is_announced_once_with_what_still_works() -> None:
    from src.core import netstate, prompts

    app, hud, voice, reader, brain = make_app([])
    try:
        netstate.CAIMEX.mark_no_credit("test")
        app._on_mode_change("full", "basic")
        said = [t for t, _ in voice.spoken]
        assert said and said[-1] == prompts.BUDGET_REPLIES[LanguageMode.EN]
        app._on_mode_change("full", "basic")  # said already: not again
        assert [t for t, _ in voice.spoken] == said
    finally:
        netstate.reset_all()


# --------------------------------------------------------------------------- first-run setup (brain.account_desk)
def test_first_run_asks_the_setup_questions_instead_of_the_greeting(monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    from src.language import setup_phrases as words

    for name in ("CAIMEX_API_KEY", "CAIMEX_BASE_URL"):
        monkeypatch.setenv(name, os.environ.get(name, ""))
    monkeypatch.setenv("INZWI_ACCOUNT_URL", "http://srv")
    store = FakeSettingsStore()
    store.settings.setup_done = False
    app, hud, voice, *_ = make_app([], settings=store)
    app.startup()
    assert voice.spoken[-1][0] == words.say("setup_welcome", LanguageMode.EN)
    app.handle_command("Shona")
    assert app.language is LanguageMode.SN and voice.spoken[-1] == (
        words.say("setup_language_set", LanguageMode.SN) + " " + words.say("setup_credit", LanguageMode.SN), LanguageMode.SN)
    app.handle_command("later")
    assert store.settings.setup_done and not app.setup.active
    # "top up" with no account starts setup again, at the AI credit question
    app.handle_command("top up")
    assert app.setup.active and voice.spoken[-1][0] == words.say("setup_credit", app.reply_lang)
    app.handle_command("stop")
    assert not app.setup.active
