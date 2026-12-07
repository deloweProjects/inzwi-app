"""Multi-step agent loop + new executor/brain actions (all mocked)."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from src.brain.online.agent_loop import AgentLoop, describe_step
from src.brain.online.client import CaimexClient, normalize_key, normalize_url
from src.core.contracts import (
    MAX_AGENT_STEPS,
    REDACTED_PLACEHOLDER,
    ActionPlan,
    LanguageMode,
    ModelTier,
    RiskLevel,
    ScreenSnapshot,
    UIElement,
)
from src.actions.executor import Executor


# --------------------------------------------------------------------------- fakes
class Ctl:
    def __init__(self) -> None:
        self.clicks = 0
        self.typed: list[str] = []
        self.keys: list[str] = []

    def Click(self, **_k: Any) -> None:
        self.clicks += 1

    def SetFocus(self) -> None: ...

    def GetValuePattern(self) -> Any:
        return SimpleNamespace(SetValue=self.typed.append)

    def SendKeys(self, keys: str, **_k: Any) -> None:
        self.keys.append(keys)


class ScriptedReader:
    """Returns a different observation per capture (simulates the page changing)."""

    def __init__(self, observations: list[ScreenSnapshot]) -> None:
        self.observations = observations
        self.i = -1
        self.controls: dict[str, Ctl] = {}
        self.current = observations[0]
        self.last_hwnd: int | None = None
        self.last_rows: list[str] = []

    def capture(self) -> ScreenSnapshot:
        self.i = min(self.i + 1, len(self.observations) - 1)
        obs = self.observations[self.i]
        self.current = ScreenSnapshot(obs.window_title, list(obs.elements), obs.page_text)
        self.controls = {e.id: self.controls.get(e.id) or Ctl() for e in obs.elements}
        return self.current

    def get_control(self, element_id: str) -> Any:
        return self.controls.get(element_id)

    def get_element(self, element_id: str) -> UIElement | None:
        return next((e for e in self.current.elements if e.id == element_id), None)

    def set_target(self, hwnd: int) -> None:
        self.last_hwnd = hwnd

    def window_control(self) -> Any:
        return None


class ScriptedBrain:
    def __init__(self, plans: list[ActionPlan], vision: str = "") -> None:
        self.plans = list(plans)
        self.calls: list[dict[str, Any]] = []
        self.vision = vision
        self.vision_calls = 0

    def plan(self, goal: str, snap: ScreenSnapshot, language: LanguageMode, *, history: Any = None,
             step: int = 1, final: bool = False) -> ActionPlan:
        self.calls.append({"step": step, "final": final, "history": list(history or []),
                           "page_text": snap.page_text, "title": snap.window_title})
        return self.plans.pop(0)

    def describe_image(self, png: bytes, question: str, language: LanguageMode) -> str:
        self.vision_calls += 1
        return self.vision


class FakeDesktop:
    def __init__(self) -> None:
        self.urls: list[str] = []
        self.apps: list[str] = []
        self.keys: list[str] = []
        self.shots = 0

    def open_url(self, url: str) -> int:
        self.urls.append(url)
        return 99

    def launch_or_focus(self, name: str) -> int:
        self.apps.append(name)
        return 98

    def press_key(self, key: str, hwnd: int | None = None, control: Any = None) -> bool:
        self.keys.append(key)
        return True

    def screenshot(self, hwnd: int | None) -> bytes:
        self.shots += 1
        return b"PNG"


class NoHighlight:
    def show(self, rect: Any, ms: int) -> None: ...


def p(action: str, element_id: str | None = None, text: str | None = None, *, done: bool = False,
      reply: str = "", risk: RiskLevel = RiskLevel.LOW, press_enter: bool = False) -> ActionPlan:
    return ActionPlan(action, element_id, text, reply, None, risk, ModelTier.FAST, "r",
                      done=done, press_enter=press_enter)


def obs(title: str, names: list[str] | None = None, text: str = "x" * 300) -> ScreenSnapshot:
    els = [UIElement(str(i), n, "ComboBoxControl" if n == "Search" else "ButtonControl", (0, 0, 9, 9))
           for i, n in enumerate(names or [])]
    return ScreenSnapshot(title, els, text)


def loop(brain: ScriptedBrain, reader: ScriptedReader, desktop: FakeDesktop | None = None) -> AgentLoop:
    desktop = desktop or FakeDesktop()
    ex = Executor(reader, highlight_ms=0, highlighter=NoHighlight(), desktop=desktop, sleep=lambda s: None)
    return AgentLoop(brain, reader, ex, desktop, sleep=lambda s: None)


# --------------------------------------------------------------------------- the golden flow
def test_chrome_google_search_flow_plan_act_observe_verify_speak() -> None:
    reader = ScriptedReader([
        obs("Inzwi demo - Notepad"),
        obs("Google - Google Chrome", ["Search", "Google Search", "I'm Feeling Lucky"]),
        obs("Bulawayo weather - Google Search - Google Chrome", ["Search"],
            "Weather Bulawayo 27°C Sunny Precipitation 0% Humidity 30% Wind 14 km/h"),
    ])
    brain = ScriptedBrain([
        p("open_url", text="https://www.google.com", reply="Opening Google."),
        p("type", "0", "Bulawayo weather", press_enter=True, reply="Searching."),
        p("speak_only", reply="Bulawayo is 27 degrees and sunny.", done=True),
    ])
    desktop = FakeDesktop()
    outcome = loop(brain, reader, desktop).run(
        "Open Chrome, go to google.com, search for Bulawayo weather, and tell me what you see", LanguageMode.EN)

    assert outcome.reply == "Bulawayo is 27 degrees and sunny." and not outcome.cancelled
    assert desktop.urls == ["https://www.google.com"] and reader.last_hwnd == 99
    search = reader.controls["0"]
    assert search.typed == ["Bulawayo weather"] and search.keys == ["{Enter}"]
    # Observe after every act, and the history the brain sees grows step by step (verify).
    assert [c["step"] for c in brain.calls] == [1, 2, 3]
    assert brain.calls[0]["history"] == []
    assert brain.calls[1]["history"][0].startswith("1. open_url https://www.google.com -> OK")
    assert "type 'Bulawayo weather' into 'Search' (id 0) + Enter -> OK" in brain.calls[2]["history"][1]
    assert "27°C" in brain.calls[2]["page_text"]
    assert len(outcome.steps) == 2


def test_single_step_command_is_one_llm_call() -> None:
    reader = ScriptedReader([obs("Form", ["Apply"])])
    brain = ScriptedBrain([p("click", "0", done=True, reply="Clicked Apply.")])
    outcome = loop(brain, reader).run("click apply", LanguageMode.EN)
    assert outcome.reply == "Clicked Apply." and len(brain.calls) == 1
    assert reader.controls["0"].clicks == 1


def test_step_cap_forces_final_answer() -> None:
    reader = ScriptedReader([obs(f"Page {i}", ["Next"]) for i in range(1, MAX_AGENT_STEPS + 1)])
    plans = [p("click", "0") for _ in range(MAX_AGENT_STEPS - 1)] + [p("speak_only", reply="Stopped.", done=True)]
    brain = ScriptedBrain(plans)
    outcome = loop(brain, reader).run("keep clicking next", LanguageMode.EN)
    assert len(brain.calls) == MAX_AGENT_STEPS == 12
    assert brain.calls[-1]["final"] is True and not any(c["final"] for c in brain.calls[:-1])
    assert outcome.reply == "Stopped."


def test_failed_step_is_reported_back_for_recovery() -> None:
    reader = ScriptedReader([obs("Page", ["Apply"])])
    brain = ScriptedBrain([
        p("click", "7"),  # hallucinated id -> executor fails
        p("click", "0", done=True, reply="Clicked."),
    ])
    outcome = loop(brain, reader).run("click apply", LanguageMode.EN)
    assert "FAILED" in brain.calls[1]["history"][0]
    assert outcome.reply == "Clicked."


def test_safety_lock_mid_flow_stops_and_holds() -> None:
    reader = ScriptedReader([obs("Page"), obs("Form", ["Submit application"])])
    brain = ScriptedBrain([
        p("open_url", text="https://forms.example.com"),
        p("click", "0", risk=RiskLevel.HIGH, reply="This will submit."),
    ])
    outcome = loop(brain, reader).run("open the form and submit it", LanguageMode.EN)
    assert outcome.pending is not None and outcome.pending.element_id == "0"
    assert reader.controls["0"].clicks == 0 and "Safety Lock" in outcome.pending_message


def test_language_switch_ends_loop() -> None:
    reader = ScriptedReader([obs("Page")])
    sw = ActionPlan("speak_only", None, None, "Zvino ndichataura chiShona.", LanguageMode.SN,
                    RiskLevel.LOW, ModelTier.FAST, "")
    outcome = loop(ScriptedBrain([sw]), reader).run("taura chiShona", LanguageMode.EN)
    assert outcome.new_language is LanguageMode.SN


def test_cancel_between_steps() -> None:
    reader = ScriptedReader([obs("Page", ["Next"])])
    brain = ScriptedBrain([p("click", "0"), p("click", "0")])
    calls = {"n": 0}

    def should_stop() -> bool:
        calls["n"] += 1
        return calls["n"] > 3  # stop after the first step ran

    outcome = loop(brain, reader).run("go", LanguageMode.EN, should_stop=should_stop)
    assert outcome.cancelled and len(brain.calls) == 1


def test_on_step_reports_progress() -> None:
    reader = ScriptedReader([obs("A"), obs("B")])
    brain = ScriptedBrain([p("open_url", text="https://a.com"), p("speak_only", reply="ok", done=True)])
    seen: list[tuple[int, str]] = []
    loop(brain, reader).run("x", LanguageMode.EN, on_step=lambda s, pl: seen.append((s, pl.action)))
    assert seen == [(1, "open_url"), (2, "speak_only")]


# --------------------------------------------------------------------------- vision fallback
def test_sparse_uia_falls_back_to_screenshot_and_vision() -> None:
    reader = ScriptedReader([obs("Canvas app", [], text="")])
    brain = ScriptedBrain([p("speak_only", reply="It shows a chart.", done=True)],
                          vision="A bar chart titled Sales 2026")
    desktop = FakeDesktop()
    loop(brain, reader, desktop).run("what do you see", LanguageMode.EN)
    assert desktop.shots == 1 and brain.vision_calls == 1
    assert brain.calls[0]["page_text"].startswith("[Screenshot description]\nA bar chart titled Sales 2026")


def test_rich_uia_does_not_call_vision() -> None:
    reader = ScriptedReader([obs("Page", ["A", "B", "C", "D", "E"])])
    brain = ScriptedBrain([p("speak_only", reply="ok", done=True)], vision="should not be used")
    desktop = FakeDesktop()
    loop(brain, reader, desktop).run("what do you see", LanguageMode.EN)
    assert desktop.shots == 0 and brain.vision_calls == 0


def test_explicit_look_action_feeds_next_observation() -> None:
    reader = ScriptedReader([obs("Page", ["A", "B", "C", "D", "E"])])
    brain = ScriptedBrain([p("look"), p("speak_only", reply="Red logo.", done=True)], vision="Red logo top left")
    loop(brain, reader).run("what colour is the logo", LanguageMode.EN)
    assert "Red logo top left" in brain.calls[1]["page_text"]
    assert brain.calls[1]["history"][0].startswith("1. look -> screenshot described")


def test_history_never_contains_sensitive_text() -> None:
    els = [UIElement("0", f"PIN field: {REDACTED_PLACEHOLDER}", "EditControl", (0, 0, 9, 9), True)]
    line = describe_step(p("type", "0", "4321"), ScreenSnapshot("Bank", els, ""))
    assert "4321" not in line and "[hidden text]" in line


# --------------------------------------------------------------------------- executor new actions
def test_executor_open_app_url_key_wait() -> None:
    reader = ScriptedReader([obs("Page", ["Field"])])
    reader.capture()
    desktop = FakeDesktop()
    slept: list[float] = []
    ex = Executor(reader, highlight_ms=0, highlighter=NoHighlight(), desktop=desktop, sleep=slept.append)
    assert ex.execute(p("open_app", text="Chrome")).executed and desktop.apps == ["Chrome"]
    assert reader.last_hwnd == 98
    assert ex.execute(p("open_url", text="youtube.com")).executed and desktop.urls == ["https://youtube.com"]
    assert not ex.execute(p("open_url", text="javascript:alert(1)")).executed
    assert ex.execute(p("press_key", text="enter")).executed and desktop.keys == ["enter"]
    assert ex.execute(p("wait")).executed and slept == [1.5]
    assert ex.execute(p("look")).executed  # handled by the loop; executor no-op


def test_executor_open_url_is_safety_locked_when_high_risk() -> None:
    reader = ScriptedReader([obs("Page")])
    reader.capture()
    desktop = FakeDesktop()
    ex = Executor(reader, highlight_ms=0, highlighter=NoHighlight(), desktop=desktop)
    assert ex.execute(p("open_url", text="https://pay.example.com", risk=RiskLevel.HIGH)).blocked_by_safety_lock
    assert desktop.urls == []


# --------------------------------------------------------------------------- brain parsing
def make_brain(*responses: str) -> tuple[CaimexClient, MagicMock]:
    mock = MagicMock()
    mock.chat.completions.create.side_effect = [
        SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=r))]) for r in responses
    ]
    return CaimexClient(api_key="k", openai_client=mock, load_env=False), mock


def js(**kw: Any) -> str:
    base = {"new_language": None, "mode_used": "fast", "action": "speak_only", "element_id": None,
            "text_to_type": None, "risk": "low", "risk_reason": None, "reply": "ok"}
    base.update(kw)
    return json.dumps(base)


SNAP = ScreenSnapshot("Google", [UIElement("0", "Search", "ComboBoxControl", (0, 0, 9, 9))], "Google")


@pytest.mark.parametrize("raw,expected", [
    (js(action="open_url", text_to_type="google.com", done=False), ("open_url", "https://google.com", False)),
    (js(action="open_url", text_to_type="ftp://x.com"), ("speak_only", None, True)),
    (js(action="press_key", text_to_type="Return"), ("press_key", "enter", True)),
    (js(action="press_key", text_to_type="rm -rf"), ("speak_only", None, True)),
    (js(action="wait", element_id="0", done=False), ("wait", None, False)),
    (js(action="look", done=False), ("look", None, False)),
    (js(action="speak_only", done=False), ("speak_only", None, True)),  # terminal is always done
])
def test_parse_new_actions(raw: str, expected: tuple) -> None:
    brain, _ = make_brain()
    plan = brain.parse_plan(raw, ModelTier.FAST, SNAP)
    assert (plan.action, plan.text_input, plan.done) == expected


def test_parse_type_with_press_enter() -> None:
    brain, _ = make_brain()
    plan = brain.parse_plan(js(action="type", element_id="0", text_to_type="weather", press_enter=True,
                               done=False), ModelTier.FAST, SNAP)
    assert plan.press_enter and not plan.done and plan.text_input == "weather"


def test_parse_auto_language_is_rejected() -> None:
    brain, _ = make_brain()
    assert brain.parse_plan(js(new_language="auto"), ModelTier.FAST, SNAP).new_language is None


def test_plan_sends_history_and_forces_final_answer() -> None:
    brain, mock = make_brain(js(action="click", element_id="0"))
    plan = brain.plan("search", SNAP, LanguageMode.EN, history=["1. open_url https://google.com -> OK"],
                      step=6, final=True)
    msg = json.loads(mock.chat.completions.create.call_args.kwargs["messages"][1]["content"])
    assert msg["history"] == ["1. open_url https://google.com -> OK"] and msg["step"] == "6 of 12"
    assert "LAST step" in msg["instruction"]
    assert plan.action == "speak_only" and plan.done  # final=True never acts


def test_system_prompt_teaches_agent_loop_without_auto() -> None:
    from src.core import prompts

    sp = prompts.build_system_prompt(LanguageMode.EN)
    assert "MULTI-STEP TASKS" in sp and "open_url" in sp and '"done"' in sp
    assert '"auto"' not in sp.split("There is no automatic language mode")[0]


def test_describe_image_sends_png_to_vision_model() -> None:
    brain, mock = make_brain("A Gmail inbox with 3 unread emails")
    out = brain.describe_image(b"\x89PNG", "any new mail?", LanguageMode.SN)
    assert out == "A Gmail inbox with 3 unread emails"
    content = mock.chat.completions.create.call_args.kwargs["messages"][0]["content"]
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_ask_text_and_vision_never_raise() -> None:
    brain, mock = make_brain()
    mock.chat.completions.create.side_effect = TimeoutError("slow")
    assert brain.describe_image(b"x", "q", LanguageMode.EN) == ""
    assert brain.ask_text("summarize", "rows", LanguageMode.EN) == ""


@pytest.mark.parametrize("raw,ok", [("google.com", "https://google.com"), ("https://a.b/c?d=1", "https://a.b/c?d=1"),
                                     ("not a url", None), ("file:///c:/x", None), ("localhost", None)])
def test_normalize_url(raw: str, ok: str | None) -> None:
    assert normalize_url(raw) == ok


def test_normalize_key() -> None:
    assert normalize_key("Page Down") == "pagedown" and normalize_key("{ENTER}") == "enter"
    assert normalize_key("ctrl+alt+del") is None


def test_same_click_on_unchanged_screen_is_not_repeated_forever() -> None:
    reader = ScriptedReader([obs("Inbox", ["Compose"])])
    plans = [p("click", "0") for _ in range(5)]
    brain = ScriptedBrain(plans)
    outcome = loop(brain, reader).run("send an email", LanguageMode.EN)
    assert reader.controls["0"].clicks == 2  # one retry, then skipped
    assert "SKIPPED" in brain.calls[3]["history"][-1]
    assert not outcome.succeeded and "same thing" in outcome.reply


def test_no_pre_look_in_native_tool_mode() -> None:
    # Live 2026-12-06: "why is the sky blue" waited 30 s on a screenshot it never needed.
    # In tool mode the agent has `see` and looks only when it wants to.
    reader = ScriptedReader([obs("Canvas app", [], text="")])
    brain = ScriptedBrain([p("speak_only", reply="Light scatters.", done=True)], vision="should not be used")
    brain.native_tools = True  # type: ignore[attr-defined]
    desktop = FakeDesktop()
    loop(brain, reader, desktop).run("why is the sky blue", LanguageMode.EN)
    assert desktop.shots == 0 and brain.vision_calls == 0


def test_pre_look_has_a_short_timeout() -> None:
    from src.brain.online.agent_loop import PRELOOK_TIMEOUT_S

    seen: dict = {}

    class TimedBrain(ScriptedBrain):
        def describe_image(self, png, question, language, title="", timeout=None):  # type: ignore[override]
            seen["timeout"] = timeout
            return "A chart"

    reader = ScriptedReader([obs("Canvas app", [], text="")])
    brain = TimedBrain([p("speak_only", reply="ok", done=True)])
    loop(brain, reader).run("what do you see", LanguageMode.EN)
    assert seen["timeout"] == PRELOOK_TIMEOUT_S and PRELOOK_TIMEOUT_S <= 8


def test_describe_image_passes_its_timeout_to_the_eyes() -> None:
    import src.sight.online as online

    got: dict = {}

    class FakeEyes:
        last_error = ""

        def __init__(self, client, model, breaker=None, timeout=0.0, max_tokens=0):
            got["timeout"] = timeout

        def see(self, *a, **k):
            return "ok"

    brain = CaimexClient(api_key="k", openai_client=object(), load_env=False)
    real = online.OnlineSight
    online.OnlineSight = FakeEyes  # type: ignore[misc]
    try:
        assert brain.describe_image(b"PNG", "q", LanguageMode.EN, timeout=7) == "ok"
    finally:
        online.OnlineSight = real  # type: ignore[misc]
    assert got["timeout"] == 7
