"""Tests for hud.py. Owner: Local Agent. Runs headless (Qt offscreen platform)."""

from __future__ import annotations

import os
import threading

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from src.core.contracts import (  # noqa: E402
    DISCLAIMER,
    ActionPlan,
    Display,
    HUDState,
    LanguageMode,
    ModelTier,
    RiskLevel,
)
from src.ui.hud import InzwiHUD  # noqa: E402


@pytest.fixture
def hud() -> InzwiHUD:
    h = InzwiHUD()
    h.show()
    yield h
    h.window.close()


def high_risk_plan() -> ActionPlan:
    return ActionPlan(action="click", element_id="3", text_input=None,
                      reply="This will submit the form.", new_language=None,
                      risk=RiskLevel.HIGH, model_tier=ModelTier.FAST, reason="submit")


def test_implements_display_protocol(hud: InzwiHUD) -> None:
    assert isinstance(hud, Display)
    assert hud.hwnd() != 0


def test_window_is_always_on_top_and_frameless(hud: InzwiHUD) -> None:
    flags = hud.window.windowFlags()
    assert flags & Qt.WindowStaysOnTopHint and flags & Qt.FramelessWindowHint


def test_initial_render(hud: InzwiHUD) -> None:
    assert "Ready" in hud.status_label.text()
    assert hud.model_badge.text() == "CAIMEx Fast"
    assert hud.language_buttons[LanguageMode.EN].isChecked()  # English is the default
    assert hud.safety_lock_bar.isHidden()
    assert hud.footer_label.text() == DISCLAIMER
    assert "Ctrl + Space" in hud.ptt_button.text()


def test_update_renders_state(hud: InzwiHUD) -> None:
    hud.update(HUDState(status="Thinking", transcript="summarize this page", reply="Here is a summary.",
                        language_mode=LanguageMode.SN, active_model_tier=ModelTier.REASONING,
                        error_message="CAIMEx timeout"))
    assert "Thinking" in hud.status_label.text()
    assert "summarize this page" in hud.transcript_label.text()
    assert "Here is a summary." in hud.reply_label.text()
    assert hud.model_badge.text() == "CAIMEx Deep"
    assert hud.language_buttons[LanguageMode.SN].isChecked()
    assert not hud.language_buttons[LanguageMode.EN].isChecked()
    assert "CAIMEx timeout" in hud.error_label.text()


def test_update_from_worker_thread_is_marshalled(hud: InzwiHUD) -> None:
    t = threading.Thread(target=lambda: hud.update(HUDState(status="Listening",
                                                            language_mode=LanguageMode.ND)))
    t.start()
    t.join()
    QCoreApplication.processEvents()
    assert "Listening" in hud.status_label.text()
    assert hud.language_buttons[LanguageMode.ND].isChecked()


def test_safety_lock_shown_by_pending_confirmation_and_hidden_after(hud: InzwiHUD) -> None:
    hud.update(HUDState(status="Safety Lock", pending_confirmation=high_risk_plan()))
    assert hud.safety_lock_bar.isVisible()
    assert "submit the form" in hud.safety_lock_label.text()
    hud.update(HUDState(status="Ready"))
    assert hud.safety_lock_bar.isHidden()


def test_explicit_show_hide_safety_lock(hud: InzwiHUD) -> None:
    hud.show_safety_lock(high_risk_plan())
    assert hud.safety_lock_bar.isVisible()
    hud.hide_safety_lock()
    assert hud.safety_lock_bar.isHidden()


def test_confirm_and_cancel_callbacks(hud: InzwiHUD) -> None:
    calls: list[str] = []
    hud.on_confirm(lambda: calls.append("confirm"))
    hud.on_cancel(lambda: calls.append("cancel"))
    hud.show_safety_lock(high_risk_plan())
    QTest.mouseClick(hud.confirm_button, Qt.LeftButton)
    QTest.mouseClick(hud.cancel_button, Qt.LeftButton)
    assert calls == ["confirm", "cancel"]


def test_text_submit_via_send_and_enter(hud: InzwiHUD) -> None:
    got: list[str] = []
    hud.on_text_submit(got.append)
    hud.text_input.setText("  click apply  ")
    QTest.mouseClick(hud.send_button, Qt.LeftButton)
    hud.text_input.setText("scroll down")
    QTest.keyClick(hud.text_input, Qt.Key_Return)
    hud.text_input.setText("   ")
    QTest.mouseClick(hud.send_button, Qt.LeftButton)  # blank is ignored
    assert got == ["click apply", "scroll down"]
    assert hud.text_input.text() == "   " or hud.text_input.text() == ""


def test_language_pill_click_fires_callback(hud: InzwiHUD) -> None:
    got: list[LanguageMode] = []
    hud.on_language_change(got.append)
    QTest.mouseClick(hud.language_buttons[LanguageMode.ND], Qt.LeftButton)
    assert got == [LanguageMode.ND]
    assert [b.text() for b in hud.language_buttons.values()] == ["English", "Shona", "Ndebele"]


def test_language_update_does_not_fire_callback(hud: InzwiHUD) -> None:
    got: list[LanguageMode] = []
    hud.on_language_change(got.append)
    hud.update(HUDState(language_mode=LanguageMode.EN))
    assert got == []


def test_push_to_talk_button_and_ctrl_space(hud: InzwiHUD) -> None:
    events: list[str] = []
    hud.on_push_to_talk(lambda: events.append("down"), lambda: events.append("up"))
    QTest.mousePress(hud.ptt_button, Qt.LeftButton)
    QTest.mouseRelease(hud.ptt_button, Qt.LeftButton)
    QTest.keyPress(hud.window, Qt.Key_Space, Qt.ControlModifier)
    QTest.keyRelease(hud.window, Qt.Key_Space, Qt.ControlModifier)
    assert events == ["down", "up", "down", "up"]


def test_callback_errors_do_not_crash(hud: InzwiHUD) -> None:
    def bad() -> None:
        raise RuntimeError("boom")

    hud.on_confirm(bad)
    hud.show_safety_lock(high_risk_plan())
    QTest.mouseClick(hud.confirm_button, Qt.LeftButton)  # must not raise


# --------------------------------------------------------------------------- no AUTO / palette / settings
def test_no_auto_language_anywhere(hud: InzwiHUD) -> None:
    assert not hasattr(LanguageMode, "AUTO")
    assert set(hud.language_buttons) == {LanguageMode.EN, LanguageMode.SN, LanguageMode.ND}
    combo = hud.settings_dialog.language_combo
    assert [combo.itemText(i) for i in range(combo.count())] == ["English", "Shona", "Ndebele"]


def test_high_contrast_palette_and_min_font() -> None:
    from src.ui import hud as hud_mod

    sheet = hud_mod.STYLESHEET
    for colour in ("#000000", "#FFFFFF", "#FFD600", "#00E5FF"):
        assert colour in sheet
    assert hud_mod.MIN_PT >= 18 and f"font-size: {hud_mod.MIN_PT}pt" in sheet
    import re
    sizes = [int(x) for x in re.findall(r"font-size:\s*(\d+)pt", sheet)]
    assert sizes and min(sizes) >= 18
    assert "px" not in "".join(re.findall(r"font-size:[^;]+;", sheet))


def test_gear_opens_settings_with_live_mics(hud: InzwiHUD) -> None:
    hud.set_mic_provider(lambda: (["Microphone Array (AMD Audio Device)", "USB Headset"], "USB Headset"))
    QTest.mouseClick(hud.gear_button, Qt.LeftButton)
    dlg = hud.settings_dialog
    assert dlg.isVisible()
    items = [dlg.mic_combo.itemText(i) for i in range(dlg.mic_combo.count())]
    assert items == ["System default", "Microphone Array (AMD Audio Device)", "USB Headset"]
    assert dlg.mic_combo.currentText() == "USB Headset"
    dlg.hide()


def test_settings_mic_change_fires_immediately(hud: InzwiHUD) -> None:
    got: list = []
    hud.on_mic_change(got.append)
    hud.set_mic_provider(lambda: (["Mic A", "Mic B"], None))
    hud.open_settings()
    dlg = hud.settings_dialog
    dlg.mic_combo.setCurrentIndex(2)
    dlg.mic_combo.activated.emit(2)
    dlg.mic_combo.activated.emit(0)
    assert got == ["Mic B", None]  # None = system default


def test_settings_language_quick_launch_restart_quit(hud: InzwiHUD) -> None:
    langs, quick, misc = [], [], []
    hud.on_language_change(langs.append)
    hud.on_quick_launch(quick.append)
    hud.on_restart(lambda: misc.append("restart"))
    hud.on_quit(lambda: misc.append("quit"))
    hud.open_settings()
    dlg = hud.settings_dialog
    dlg.language_combo.activated.emit(1)
    for key in ("gmail", "chrome", "settings"):
        QTest.mouseClick(dlg.quick_buttons[key], Qt.LeftButton)
    QTest.mouseClick(dlg.restart_button, Qt.LeftButton)
    QTest.mouseClick(dlg.quit_button, Qt.LeftButton)
    assert langs == [LanguageMode.SN]
    assert quick == ["gmail", "chrome", "settings"]
    assert misc == ["restart", "quit"]


def test_settings_language_follows_state(hud: InzwiHUD) -> None:
    hud.update(HUDState(language_mode=LanguageMode.ND))
    assert hud.settings_dialog.language_combo.currentData() == LanguageMode.ND


def test_working_status_styles_ptt(hud: InzwiHUD) -> None:
    hud.update(HUDState(status="Working · step 2/6"))
    assert "#FFD600" in hud.ptt_button.styleSheet()
    assert "step 2/6" in hud.status_label.text()


def test_no_button_text_is_clipped(hud: InzwiHUD) -> None:
    """At the 18pt minimum every button must be wide enough for its own label."""
    from PySide6.QtWidgets import QPushButton

    hud.open_settings()
    QCoreApplication.processEvents()
    widgets = hud.window.findChildren(QPushButton) + hud.settings_dialog.findChildren(QPushButton)
    for btn in widgets:
        if not btn.isVisible() or not btn.text():
            continue
        text_w = btn.fontMetrics().horizontalAdvance(btn.text().split("\n")[0])
        assert btn.width() >= text_w, f"{btn.text()!r}: {btn.width()} < {text_w}"


# ---------------------------------------------------------------- AI models section (settings)

def _models_state(mode="auto", vision="caimex"):
    tasks = [{"key": "vision", "label": "Seeing (vision)", "provider": vision,
              "model": "caimex/auto" if vision == "caimex" else "gpt-4.1-mini", "auto_model": "caimex/auto",
              "providers": ["caimex", "openai", "ollama"]},
             {"key": "stt", "label": "Listening (speech to text)", "provider": "caimex", "model": "whisper-1",
              "auto_model": "whisper-1", "providers": ["caimex", "openai"]}]
    return {"mode": mode, "tasks": tasks,
            "voice": {"value": "kokoro", "choices": [["kokoro", "Natural (Kokoro)"], ["sapi", "Windows voice"]]},
            "chat": {"value": "commands", "model": "", "choices": [["commands", "Instant commands only"],
                                                                   ["ollama", "Instant commands + local model"]]},
            "summary": "Everything goes through CAIMEx, the default.", "problems": []}


def test_models_section_shows_and_saves_choices(hud):
    saved = []
    state = {"now": _models_state()}
    hud.set_models_provider(lambda: state["now"])
    hud.on_models_change(lambda change: saved.append(change) or "Saved. Custom models: seeing uses openai.")
    hud.open_settings()
    section = hud.settings_dialog.models
    combo, model, _task = section._rows["vision"]
    assert combo.accessibleName() == "Seeing (vision) provider" and model.text() == "caimex/auto"
    combo.setCurrentIndex(combo.findData("openai"))
    section._provider_chosen("vision")
    assert model.text() == "" and section.mode_combo.currentData() == "custom"  # blank = provider's default
    section.voice_combo.setCurrentIndex(section.voice_combo.findData("sapi"))
    state["now"] = _models_state("custom", "openai")
    section.save_button.click()
    change = saved[-1]
    assert change["mode"] == "custom" and change["tasks"]["vision"] == {"provider": "openai", "model": ""}
    assert change["voice"] == "sapi" and change["tasks"]["stt"]["provider"] == "caimex"
    assert section.status.text() == "Saved. Custom models: seeing uses openai."
    assert section._rows["vision"][1].text() == "gpt-4.1-mini"  # redrawn from the saved state
    hud.settings_dialog.hide()


def test_models_section_shows_provider_names(hud):
    state = _models_state()
    state["tasks"][0]["provider_labels"] = {"caimex": "CAIMEx", "openai": "OpenAI", "ollama": "Ollama"}
    hud.set_models_provider(lambda: state)
    hud.open_settings()
    combo = hud.settings_dialog.models._rows["vision"][0]
    assert combo.currentText() == "CAIMEx" and combo.itemData(1) == "openai" and combo.itemText(1) == "OpenAI"
    hud.settings_dialog.hide()


def test_settings_fit_a_short_screen_and_close_stays_reachable(hud):
    """On a short screen the settings scroll; Close stays outside the scroll area, always visible."""
    hud.set_models_provider(lambda: _models_state())
    hud.open_settings()
    dialog = hud.settings_dialog
    dialog.fit_to(500)
    assert dialog.height() <= 500
    assert not dialog.body.isAncestorOf(dialog.close_button)       # not inside the scrolling part
    assert dialog.body.isAncestorOf(dialog.models.save_button)     # Save scrolls with the models
    dialog.hide()
