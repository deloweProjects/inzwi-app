"""appui: the bridge to Inzwi's C# window. The window process is faked (no .NET needed)."""

from __future__ import annotations

import json
import os
import queue

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication  # noqa: E402

from src.appui import AppUI, protocol  # noqa: E402
from src.core.contracts import ActionPlan, Display, HUDState, LanguageMode, ModelTier, RiskLevel  # noqa: E402


class FakeWindow:
    """Stands in for Inzwi.AppUI.exe: records what Python sends, lets the test send messages back."""

    def __init__(self, ready: bool = True) -> None:
        self.sent: list[dict] = []
        self.lines: queue.Queue[bytes] = queue.Queue()
        if ready:
            self.say({"type": "ready", "hwnd": 4242})
        self.args: list = []
        outer = self

        class In:
            def write(self, data: bytes) -> None:
                outer.sent.append(json.loads(data))

            def flush(self) -> None: ...

            def close(self) -> None:
                outer.lines.put(b"")

        class Out:
            def readline(self) -> bytes:
                return outer.lines.get()

        self.stdin, self.stdout = In(), Out()

    def say(self, msg: dict) -> None:
        self.lines.put(protocol.encode(msg))

    def __call__(self, args, **_kwargs):
        self.args = args
        return self

    def of(self, kind: str) -> list[dict]:
        return [m for m in self.sent if m["type"] == kind]


def pump(win: FakeWindow, *msgs: dict) -> None:
    for m in msgs:
        win.say(m)
    for _ in range(50):
        QCoreApplication.processEvents()
        if win.lines.empty():
            break
    QCoreApplication.processEvents()


@pytest.fixture
def ui():
    win = FakeWindow()
    hud = AppUI("Inzwi.AppUI.exe", popen=win, ready_timeout=2)
    yield hud, win
    hud.close()


def plan() -> ActionPlan:
    return ActionPlan(action="click", element_id="3", text_input=None, reply="This will send the email.",
                      new_language=None, risk=RiskLevel.HIGH, model_tier=ModelTier.FAST, reason="send")


def test_starts_the_window_with_the_bridge_flag_and_waits_for_ready(ui) -> None:
    hud, win = ui
    assert win.args == ["Inzwi.AppUI.exe", "--bridge"] and hud.hwnd() == 4242
    assert isinstance(hud, Display)
    assert win.of("config")[0]["disclaimer"]


def test_no_ready_means_no_window() -> None:
    with pytest.raises(RuntimeError):
        AppUI("Inzwi.AppUI.exe", popen=FakeWindow(ready=False), ready_timeout=0.2)


def test_state_is_sent_as_plain_data(ui) -> None:
    hud, win = ui
    hud.update(HUDState(status="Working · step 2/6", transcript="open gmail", reply="Opening Gmail.",
                        language_mode=LanguageMode.SN, active_model_tier=ModelTier.REASONING, error_message="slow"))
    s = win.of("state")[-1]
    assert s == {"type": "state", "status": "Working · step 2/6", "transcript": "open gmail", "reply": "Opening Gmail.",
                 "language": "sn", "tier": "deep", "tier_label": "CAIMEx Deep", "error": "slow", "lock": None}


def test_safety_lock_shows_and_hides(ui) -> None:
    hud, win = ui
    hud.update(HUDState(status="Safety Lock", pending_confirmation=plan()))
    assert win.of("state")[-1]["lock"] == {"text": "This will send the email."}
    hud.update(HUDState(status="Ready"))
    assert win.of("state")[-1]["lock"] is None
    hud.show_safety_lock(plan())
    assert win.of("state")[-1]["lock"]
    hud.hide_safety_lock()
    assert win.of("state")[-1]["lock"] is None


def test_user_actions_reach_the_callbacks(ui) -> None:
    hud, win = ui
    got: list = []
    hud.on_text_submit(lambda t: got.append(("text", t)))
    hud.on_push_to_talk(lambda: got.append("down"), lambda: got.append("up"))
    hud.on_language_change(lambda m: got.append(m))
    hud.on_confirm(lambda: got.append("confirm"))
    hud.on_cancel(lambda: got.append("cancel"))
    hud.on_mic_change(lambda n: got.append(("mic", n)))
    hud.on_quick_launch(lambda k: got.append(("quick", k)))
    hud.on_restart(lambda: got.append("restart"))
    hud.on_quit(lambda: got.append("quit"))
    pump(win, {"type": "text", "text": "  open chrome "}, {"type": "text", "text": "  "},
         {"type": "ptt", "down": True}, {"type": "ptt", "down": True}, {"type": "ptt", "down": False},
         {"type": "language", "value": "nd"}, {"type": "language", "value": "xx"},
         {"type": "confirm"}, {"type": "cancel"}, {"type": "mic", "name": None}, {"type": "mic", "name": "USB"},
         {"type": "quick", "key": "gmail"}, {"type": "restart"}, {"type": "quit"}, {"type": "nonsense"})
    assert got == [("text", "open chrome"), "down", "up", LanguageMode.ND, "confirm", "cancel",
                   ("mic", None), ("mic", "USB"), ("quick", "gmail"), "restart", "quit"]


def test_settings_carry_mics_and_models_and_saving_answers(ui) -> None:
    hud, win = ui
    saved: list = []
    hud.set_mic_provider(lambda: (["Mic A", "USB"], "USB"))
    hud.set_models_provider(lambda: {"mode": "auto", "tasks": []})
    hud.on_models_change(lambda change: saved.append(change) or "Saved. Custom models: seeing uses OpenAI.")
    pump(win, {"type": "open_settings"})
    s = win.of("settings")[-1]
    assert s["mics"] == ["Mic A", "USB"] and s["mic"] == "USB" and s["models"]["mode"] == "auto"
    pump(win, {"type": "models_save", "change": {"mode": "custom"}})
    assert saved == [{"mode": "custom"}]
    assert win.of("models_saved")[-1]["message"].startswith("Saved.")
    assert len(win.of("settings")) == 2  # redrawn after saving


def test_callback_errors_never_crash_the_bridge(ui) -> None:
    hud, win = ui
    hud.on_confirm(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    pump(win, {"type": "confirm"})  # must not raise


def test_mode_is_sent(ui) -> None:
    hud, win = ui
    hud.set_mode("basic")
    assert win.of("mode")[-1] == {"type": "mode", "mode": "basic"}


def test_start_without_a_built_window_returns_none(monkeypatch) -> None:
    monkeypatch.setattr("src.appui.bridge.find_exe", lambda: None)
    assert AppUI.start() is None


def test_parse_ignores_junk() -> None:
    assert protocol.parse(b"not json") is None and protocol.parse(b"[1]") is None and protocol.parse("{}") is None
    assert protocol.parse(b'{"type": "ready"}') == {"type": "ready"}


def test_python_can_minimise_and_restore_the_window(ui) -> None:
    hud, win = ui
    hud.minimise()
    hud.restore()
    assert [m["type"] for m in win.sent if m["type"] in ("minimise", "restore")] == ["minimise", "restore"]
    assert protocol.view_message(True) == {"type": "minimise"} and protocol.view_message(False) == {"type": "restore"}


def test_the_window_reports_its_view(ui) -> None:
    hud, win = ui
    got: list = []
    hud.on_view_change(got.append)
    assert hud.is_minimised() is False
    pump(win, {"type": "view", "view": "mini"}, {"type": "view", "view": "mini"}, {"type": "view", "view": "full"},
         {"type": "view", "view": "mini"})
    assert got == [True, False, True]  # repeats are ignored
    assert hud.is_minimised() is True


def test_a_restarted_window_starts_quietly_and_stays_minimised(ui) -> None:
    hud, win = ui
    pump(win, {"type": "view", "view": "mini"})
    win.sent.clear()
    hud._exited()  # the window crashed
    assert win.args == ["Inzwi.AppUI.exe", "--bridge", "--quiet-start"]
    pump(win, {"type": "ready", "hwnd": 4243})
    assert win.of("minimise"), "a restarted window should go back to the corner"
