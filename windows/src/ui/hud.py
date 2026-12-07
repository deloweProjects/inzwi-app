"""Always-on-top low-vision HUD (PySide6). Owner: Local Agent.

Implements contracts.Display, plus a sighted-helper Settings panel (⚙, top-right corner).

Palette (WCAG AAA, low vision): background #000000, text #FFFFFF, accents / active states
#FFD600, keyboard-focus borders #00E5FF. Every label is at least 18pt.

Threading: `update`, `show_safety_lock` and `hide_safety_lock` may be called from any thread
(marshalled through queued signals). Callbacks run on the GUI thread; the caller moves heavy
work to a worker.
"""

from __future__ import annotations

import logging
import sys
from typing import Any, Callable

from PySide6.QtCore import QObject, QPoint, Qt, QThread, Signal, Slot
from PySide6.QtGui import QGuiApplication, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from src.core.contracts import (
    DISCLAIMER,
    HUD_MODEL_LABELS,
    ActionPlan,
    HUDState,
    LanguageMode,
    ModelTier,
)

log = logging.getLogger("inzwi.hud")

BLACK = "#000000"
WHITE = "#FFFFFF"
YELLOW = "#FFD600"
CYAN = "#00E5FF"
MIN_PT = 18

HUD_WIDTH = 1180
BOTTOM_MARGIN = 24
SYSTEM_DEFAULT_MIC = "System default"

LANGUAGE_LABELS: dict[LanguageMode, str] = {
    LanguageMode.EN: "English",
    LanguageMode.SN: "Shona",
    LanguageMode.ND: "Ndebele",
}

# Push-to-talk look per status: (background, text, border) — palette colours only.
PTT_STYLES: dict[str, tuple[str, str, str]] = {
    "listening": (YELLOW, BLACK, WHITE),
    "thinking": (BLACK, YELLOW, YELLOW),
    "working": (BLACK, YELLOW, YELLOW),
    "speaking": (WHITE, BLACK, YELLOW),
    "safety lock": (YELLOW, BLACK, WHITE),
    "error": (BLACK, YELLOW, YELLOW),
}
PTT_DEFAULT = (BLACK, WHITE, YELLOW)

MODE_BADGES = {"full": "", "basic": "OFFLINE · basic", "minimal": "OFFLINE · minimal"}
MODE_ACCESSIBLE = {"full": "Online", "basic": "Offline, basic commands",
                   "minimal": "Offline, minimal mode with the Windows voice"}

QUICK_LAUNCH = (("gmail", "Gmail"), ("chrome", "Chrome"), ("settings", "Windows Settings"))

STYLESHEET = f"""
* {{ font-size: {MIN_PT}pt; color: {WHITE}; }}
QWidget#hudRoot, QDialog#settings {{ background: {BLACK}; border: 4px solid {YELLOW}; border-radius: 14px; }}
QLabel {{ background: transparent; }}
QLabel#status {{ font-weight: 800; }}
QLabel#reply {{ font-size: 22pt; font-weight: 700; }}
QLabel#error {{ color: {YELLOW}; font-weight: 800; }}
QLabel#modeBadge {{ color: {BLACK}; background: {YELLOW}; font-weight: 900; border-radius: 8px; padding: 4px 10px; }}
QLabel#sectionTitle {{ color: {YELLOW}; font-weight: 800; }}
QPushButton {{
    background: {BLACK}; color: {WHITE}; border: 3px solid {WHITE}; border-radius: 10px;
    padding: 8px 16px; font-weight: 800;
}}
QPushButton:hover {{ border-color: {YELLOW}; }}
QPushButton:focus, QLineEdit:focus, QComboBox:focus {{ border: 4px solid {CYAN}; }}
QPushButton.lang:checked, QPushButton#send, QPushButton.primary {{
    background: {YELLOW}; color: {BLACK}; border-color: {YELLOW};
}}
QPushButton.lang:checked:focus, QPushButton#send:focus, QPushButton.primary:focus {{ border-color: {CYAN}; }}
QPushButton#gear {{ font-size: 22pt; padding: 2px 10px; border: 2px solid {WHITE}; }}
QLineEdit, QComboBox {{
    background: {BLACK}; color: {WHITE}; border: 3px solid {WHITE}; border-radius: 10px; padding: 8px 10px;
}}
QScrollArea#settingsScroll, QWidget#settingsBody {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: {BLACK}; width: 18px; border: 2px solid {WHITE}; border-radius: 9px; }}
QScrollBar::handle:vertical {{ background: {YELLOW}; min-height: 40px; border-radius: 7px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QComboBox QAbstractItemView {{
    background: {BLACK}; color: {WHITE}; selection-background-color: {YELLOW}; selection-color: {BLACK};
    border: 3px solid {YELLOW};
}}
QFrame#safetyLock {{ background: {YELLOW}; border: 5px solid {WHITE}; border-radius: 12px; }}
QFrame#safetyLock QLabel {{ color: {BLACK}; }}
QLabel#lockTitle {{ font-size: 24pt; font-weight: 900; }}
QLabel#lockText {{ font-weight: 700; }}
QPushButton#confirm {{
    font-size: 24pt; font-weight: 900; padding: 12px 30px; color: {WHITE}; background: {BLACK};
    border: 4px solid {BLACK};
}}
QPushButton#cancel {{
    font-size: 24pt; font-weight: 900; padding: 12px 30px; color: {BLACK}; background: {WHITE};
    border: 4px solid {BLACK};
}}
QPushButton#confirm:focus, QPushButton#cancel:focus {{ border-color: {CYAN}; }}
"""


class _Signals(QObject):
    state = Signal(object)
    lock_show = Signal(object)
    lock_hide = Signal()
    ptt_pressed = Signal()
    ptt_released = Signal()
    mode = Signal(str)


class _HUDWindow(QWidget):
    """Frameless window: draggable, Ctrl+Space push-to-talk while focused."""

    def __init__(self, owner: "InzwiHUD") -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self._owner = owner
        self._drag_from: QPoint | None = None
        self.setObjectName("hudRoot")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setWindowTitle("Inzwi")

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key_Space and event.modifiers() & Qt.ControlModifier:
            if not event.isAutoRepeat():
                self._owner._ptt_press()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key_Space and not event.isAutoRepeat() and self._owner._ptt_active:
            self._owner._ptt_release()
            return
        super().keyReleaseEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._drag_from = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_from is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_from)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._drag_from = None
        super().mouseReleaseEvent(event)


class ModelsSection(QWidget):
    """Which AI model does each job: automatic (CAIMEx chooses) or the helper's own picks.

    Draws plain data from the app (``settings_state`` in src/providers) and hands back a plain
    change on Save; it never talks to providers itself (ui may only import core)."""

    def __init__(self, owner: "InzwiHUD") -> None:
        super().__init__()
        self._owner = owner
        self._rows: dict[str, tuple[QComboBox, QLineEdit, dict]] = {}
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 6, 0, 0)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(8)
        self.grid.setColumnStretch(1, 1)
        self.grid.setColumnStretch(2, 1)
        title = QLabel("AI models")
        title.setObjectName("sectionTitle")
        self.grid.addWidget(title, 0, 0, 1, 3)
        self.grid.addWidget(QLabel("Who chooses"), 1, 0)
        self.mode_combo = QComboBox()
        self.mode_combo.setAccessibleName("Who chooses the AI models")
        self.mode_combo.addItem("Automatic: CAIMEx chooses", "auto")
        self.mode_combo.addItem("My own choices (below)", "custom")
        self.grid.addWidget(self.mode_combo, 1, 1, 1, 2)
        self.voice_combo = QComboBox()
        self.voice_combo.setAccessibleName("Offline voice")
        self.chat_combo = QComboBox()
        self.chat_combo.setAccessibleName("Offline chat")
        self.chat_model = QLineEdit()
        self.chat_model.setAccessibleName("Local model name for offline chat")
        self.chat_model.setPlaceholderText("llama3.2")
        self.save_button = QPushButton("Save models")
        self.save_button.setProperty("class", "primary")
        self.save_button.clicked.connect(self.save)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setAccessibleName("Model settings status")

    def refresh(self, state: dict) -> None:
        idx = self.mode_combo.findData(state.get("mode", "auto"))
        self.mode_combo.setCurrentIndex(max(idx, 0))
        row = 2
        for task in state.get("tasks", []):
            if task["key"] not in self._rows:
                label = QLabel(task["label"])
                combo = QComboBox()
                combo.setAccessibleName(f"{task['label']} provider")
                model = QLineEdit()
                model.setAccessibleName(f"{task['label']} model")
                model.setMinimumWidth(320)
                combo.activated.connect(lambda _i, k=task["key"]: self._provider_chosen(k))
                self.grid.addWidget(label, row, 0)
                self.grid.addWidget(combo, row, 1)
                self.grid.addWidget(model, row, 2)
                self._rows[task["key"]] = (combo, model, task)
            combo, model, _old = self._rows[task["key"]]
            self._rows[task["key"]] = (combo, model, task)
            combo.clear()
            labels = task.get("provider_labels") or {}
            for name in task["providers"]:
                combo.addItem(labels.get(name, name), name)
            combo.setCurrentIndex(max(combo.findData(task["provider"]), 0))
            model.setText(task["model"])
            row += 1
        self._place_offline(row, state)
        problems = " ".join(state.get("problems") or [])
        self.status.setText((state.get("summary", "") + (" " + problems if problems else "")).strip())

    def _place_offline(self, row: int, state: dict) -> None:
        if self.voice_combo.parent() is None:
            self.grid.addWidget(QLabel("Offline voice"), row, 0)
            self.grid.addWidget(self.voice_combo, row, 1, 1, 2)
            self.grid.addWidget(QLabel("Offline chat"), row + 1, 0)
            self.grid.addWidget(self.chat_combo, row + 1, 1)
            self.grid.addWidget(self.chat_model, row + 1, 2)
            self.grid.addWidget(self.save_button, row + 2, 2)
            self.grid.addWidget(self.status, row + 3, 0, 1, 3)
        for combo, data in ((self.voice_combo, state.get("voice", {})), (self.chat_combo, state.get("chat", {}))):
            combo.clear()
            for value, label in data.get("choices", []):
                combo.addItem(label, value)
            combo.setCurrentIndex(max(combo.findData(data.get("value")), 0))
        self.chat_model.setText(state.get("chat", {}).get("model", ""))

    def _provider_chosen(self, key: str) -> None:
        combo, model, task = self._rows[key]
        provider = combo.currentData()
        # CAIMEx: its automatic model; another provider: blank means "its default model".
        model.setText(task["auto_model"] if provider == "caimex" else ("" if provider != task["provider"] else task["model"]))
        if provider != "caimex":
            self.mode_combo.setCurrentIndex(max(self.mode_combo.findData("custom"), 0))

    def collect(self) -> dict:
        return {
            "mode": self.mode_combo.currentData(),
            "tasks": {key: {"provider": combo.currentData(), "model": model.text().strip()}
                      for key, (combo, model, _task) in self._rows.items()},
            "voice": self.voice_combo.currentData(),
            "chat": {"engine": self.chat_combo.currentData(), "model": self.chat_model.text().strip()},
        }

    def save(self) -> None:
        message = ""
        for callback in list(self._owner._models_cbs):
            try:
                message = callback(self.collect()) or message
            except Exception as exc:
                log.warning("models callback failed: %s", exc)
                message = f"I couldn't save the model settings: {exc}"
        if self._owner._models_provider is not None:
            try:
                self.refresh(self._owner._models_provider())
            except Exception as exc:
                log.warning("models provider failed: %s", exc)
        if message:
            self.status.setText(message)


class SettingsDialog(QDialog):
    """Sighted-helper panel: microphone, language, quick launch, restart / quit."""

    def __init__(self, owner: "InzwiHUD") -> None:
        super().__init__(owner.window, Qt.Dialog | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        self._owner = owner
        self.setObjectName("settings")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setWindowTitle("Inzwi Settings")
        self.setStyleSheet(STYLESHEET)
        self.setMinimumWidth(960)

        # Everything but the Close row scrolls, so Save and Close stay reachable on short screens.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 18)
        outer.setSpacing(14)
        self.body = QWidget()
        self.body.setObjectName("settingsBody")
        grid = QGridLayout(self.body)
        grid.setSizeConstraint(QGridLayout.SetMinimumSize)  # never narrower than the 18pt labels
        grid.setContentsMargins(0, 0, 8, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)

        title = QLabel("⚙︎  Inzwi Settings (for a sighted helper)")
        title.setObjectName("sectionTitle")
        grid.addWidget(title, 0, 0, 1, 3)

        grid.addWidget(QLabel("Microphone"), 1, 0)
        self.mic_combo = QComboBox()
        self.mic_combo.setAccessibleName("Microphone")
        self.mic_combo.activated.connect(self._mic_chosen)
        self.mic_combo.setMinimumWidth(560)
        grid.addWidget(self.mic_combo, 1, 1)
        self.mic_refresh = QPushButton("Refresh")
        self.mic_refresh.clicked.connect(self.refresh_mics)
        grid.addWidget(self.mic_refresh, 1, 2)

        grid.addWidget(QLabel("Language"), 2, 0)
        self.language_combo = QComboBox()
        self.language_combo.setAccessibleName("Language")
        for mode, label in LANGUAGE_LABELS.items():
            self.language_combo.addItem(label, mode)
        self.language_combo.activated.connect(self._language_chosen)
        grid.addWidget(self.language_combo, 2, 1, 1, 2)

        grid.addWidget(QLabel("Quick launch"), 3, 0)
        quick = QHBoxLayout()
        self.quick_buttons: dict[str, QPushButton] = {}
        for key, label in QUICK_LAUNCH:
            btn = QPushButton(label)
            btn.clicked.connect(lambda _c=False, k=key: owner._fire(owner._quick_cbs, k))
            self.quick_buttons[key] = btn
            quick.addWidget(btn)
        grid.addLayout(quick, 3, 1, 1, 2)

        self.models = ModelsSection(owner)
        grid.addWidget(self.models, 4, 0, 1, 3)

        actions = QHBoxLayout()
        self.restart_button = QPushButton("Restart Inzwi")
        self.restart_button.clicked.connect(lambda: owner._fire(owner._restart_cbs))
        self.quit_button = QPushButton("Quit App")
        self.quit_button.clicked.connect(lambda: owner._fire(owner._quit_cbs))
        self.close_button = QPushButton("Close")
        self.close_button.setProperty("class", "primary")
        self.close_button.clicked.connect(self.hide)
        actions.addWidget(self.restart_button)
        actions.addWidget(self.quit_button)
        actions.addStretch(1)
        actions.addWidget(self.close_button)
        self.mic_status = QLabel("")
        self.mic_status.setWordWrap(True)
        grid.addWidget(self.mic_status, 5, 0, 1, 3)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("settingsScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidget(self.body)
        outer.addWidget(self.scroll, 1)
        outer.addLayout(actions)

    def fit_to(self, max_height: int) -> None:
        """Size to the content, never taller than ``max_height`` (the rest scrolls)."""
        hint = self.body.sizeHint()
        bar = self.scroll.verticalScrollBar().sizeHint().width()
        margins = self.layout().contentsMargins()
        chrome_h = margins.top() + margins.bottom() + self.layout().spacing() + self.close_button.sizeHint().height()
        width = max(self.minimumWidth(), hint.width() + bar + margins.left() + margins.right() + 8)
        height = min(hint.height() + chrome_h + 4, max(300, max_height))
        self.resize(width, height)

    # ------------------------------------------------------------------ mic
    def refresh_mics(self) -> None:
        names, selected = [], None
        if self._owner._mic_provider is not None:
            try:
                names, selected = self._owner._mic_provider()
            except Exception as exc:
                log.warning("mic provider failed: %s", exc)
        self.mic_combo.clear()
        self.mic_combo.addItem(SYSTEM_DEFAULT_MIC)
        for name in names:
            self.mic_combo.addItem(name)
        idx = self.mic_combo.findText(selected) if selected else 0
        self.mic_combo.setCurrentIndex(max(idx, 0))
        self.mic_status.setText(f"{len(names)} microphones found.")

    def _mic_chosen(self, index: int) -> None:
        name = self.mic_combo.itemText(index)
        value = None if name == SYSTEM_DEFAULT_MIC else name
        self.mic_status.setText(f"Microphone: {name}")
        self._owner._fire(self._owner._mic_cbs, value)

    def _language_chosen(self, index: int) -> None:
        mode = self.language_combo.itemData(index)
        self._owner._fire(self._owner._language_cbs, LanguageMode(mode))

    def sync_language(self, mode: LanguageMode) -> None:
        idx = self.language_combo.findData(mode)
        if idx >= 0 and idx != self.language_combo.currentIndex():
            self.language_combo.setCurrentIndex(idx)


class InzwiHUD:
    """Bottom-center frameless bar: PTT button, status, model badge, language pill
    (English | Shona | Ndebele), ⚙ settings, Safety Lock bar, transcript/reply, text box + Send,
    footer DISCLAIMER."""

    def __init__(self) -> None:
        self.app: QApplication = QApplication.instance() or QApplication(sys.argv)  # type: ignore[assignment]
        self.state = HUDState()
        self.mode = "full"
        self._ptt_active = False
        self._hotkey_hooks: list[Any] = []
        self._mic_provider: Callable[[], tuple[list[str], str | None]] | None = None

        self._text_cbs: list[Callable[[str], None]] = []
        self._ptt_pressed_cbs: list[Callable[[], None]] = []
        self._ptt_released_cbs: list[Callable[[], None]] = []
        self._language_cbs: list[Callable[[LanguageMode], None]] = []
        self._confirm_cbs: list[Callable[[], None]] = []
        self._cancel_cbs: list[Callable[[], None]] = []
        self._mic_cbs: list[Callable[[str | None], None]] = []
        self._quick_cbs: list[Callable[[str], None]] = []
        self._restart_cbs: list[Callable[[], None]] = []
        self._quit_cbs: list[Callable[[], None]] = []
        self._models_cbs: list[Callable[[dict], str]] = []
        self._models_provider: Callable[[], dict] | None = None

        self._signals = _Signals()
        self._signals.state.connect(self._apply_state, Qt.QueuedConnection)
        self._signals.lock_show.connect(self._apply_show_lock, Qt.QueuedConnection)
        self._signals.lock_hide.connect(self._apply_hide_lock, Qt.QueuedConnection)
        self._signals.ptt_pressed.connect(self._ptt_press, Qt.QueuedConnection)
        self._signals.ptt_released.connect(self._ptt_release, Qt.QueuedConnection)
        self._signals.mode.connect(self._apply_mode, Qt.QueuedConnection)

        self.window = _HUDWindow(self)
        self.window.setStyleSheet(STYLESHEET)
        self._build()
        self.settings_dialog = SettingsDialog(self)
        self._apply_state(self.state)

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        root = QVBoxLayout(self.window)
        root.setContentsMargins(16, 10, 16, 10)
        root.setSpacing(8)

        # Row 1: push-to-talk | status | ⚙ (top-right corner)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.ptt_button = QPushButton("🎤  Hold to Speak  ·  Ctrl + Space")
        self.ptt_button.setObjectName("ptt")
        self.ptt_button.setMinimumHeight(68)
        self.ptt_button.setCursor(Qt.PointingHandCursor)
        self.ptt_button.setAccessibleName("Hold to speak, Control Space")
        self.ptt_button.pressed.connect(self._ptt_press)
        self.ptt_button.released.connect(self._ptt_release)
        top.addWidget(self.ptt_button)

        self.status_label = QLabel()
        self.status_label.setObjectName("status")
        top.addWidget(self.status_label, 1)

        self.gear_button = QPushButton("⚙︎")  # text-style glyph: renders white, not emoji
        self.gear_button.setObjectName("gear")
        self.gear_button.setToolTip("Settings (for a sighted helper)")
        self.gear_button.setAccessibleName("Settings")
        self.gear_button.setCursor(Qt.PointingHandCursor)
        self.gear_button.clicked.connect(self.open_settings)
        top.addWidget(self.gear_button, 0, Qt.AlignTop | Qt.AlignRight)
        root.addLayout(top)

        # Row 2: model badge | language pill
        second = QHBoxLayout()
        second.setSpacing(12)
        self.model_badge = QLabel()
        self.model_badge.setObjectName("modelBadge")
        self.model_badge.setAlignment(Qt.AlignCenter)
        second.addWidget(self.model_badge)
        self.mode_badge = QLabel()
        self.mode_badge.setObjectName("modeBadge")
        self.mode_badge.setAlignment(Qt.AlignCenter)
        self.mode_badge.setVisible(False)  # only shown when not fully online
        second.addWidget(self.mode_badge)
        second.addStretch(1)
        lang_title = QLabel("Language:")
        second.addWidget(lang_title)

        pill = QHBoxLayout()
        pill.setSpacing(4)
        self.language_group = QButtonGroup(self.window)
        self.language_group.setExclusive(True)
        self.language_buttons: dict[LanguageMode, QPushButton] = {}
        for mode, label in LANGUAGE_LABELS.items():
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setProperty("class", "lang")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setAccessibleName(f"Language {label}")
            btn.clicked.connect(lambda _checked=False, m=mode: self._language_clicked(m))
            self.language_group.addButton(btn)
            self.language_buttons[mode] = btn
            pill.addWidget(btn)
        second.addLayout(pill)
        root.addLayout(second)

        self.safety_lock_bar = QFrame()
        self.safety_lock_bar.setObjectName("safetyLock")
        lock = QHBoxLayout(self.safety_lock_bar)
        lock.setContentsMargins(14, 10, 14, 10)
        lock_text = QVBoxLayout()
        lock_title = QLabel("⚠  SAFETY LOCK — Are you sure?")
        lock_title.setObjectName("lockTitle")
        self.safety_lock_label = QLabel()
        self.safety_lock_label.setObjectName("lockText")
        self.safety_lock_label.setWordWrap(True)
        lock_text.addWidget(lock_title)
        lock_text.addWidget(self.safety_lock_label)
        lock.addLayout(lock_text, 1)
        self.confirm_button = QPushButton("✔  CONFIRM")
        self.confirm_button.setObjectName("confirm")
        self.confirm_button.setCursor(Qt.PointingHandCursor)
        self.confirm_button.clicked.connect(lambda: self._fire(self._confirm_cbs))
        self.cancel_button = QPushButton("✖  CANCEL")
        self.cancel_button.setObjectName("cancel")
        self.cancel_button.setCursor(Qt.PointingHandCursor)
        self.cancel_button.clicked.connect(lambda: self._fire(self._cancel_cbs))
        lock.addWidget(self.confirm_button)
        lock.addWidget(self.cancel_button)
        self.safety_lock_bar.setVisible(False)
        root.addWidget(self.safety_lock_bar)

        self.transcript_label = QLabel()
        self.transcript_label.setObjectName("transcript")
        self.transcript_label.setWordWrap(True)
        self.reply_label = QLabel()
        self.reply_label.setObjectName("reply")
        self.reply_label.setWordWrap(True)
        self.error_label = QLabel()
        self.error_label.setObjectName("error")
        self.error_label.setWordWrap(True)
        root.addWidget(self.transcript_label)
        root.addWidget(self.reply_label)
        root.addWidget(self.error_label)

        row = QHBoxLayout()
        self.text_input = QLineEdit()
        self.text_input.setObjectName("textInput")
        self.text_input.setPlaceholderText("Type a command and press Enter…")
        self.text_input.setAccessibleName("Type a command")
        self.text_input.returnPressed.connect(self._submit_text)
        self.send_button = QPushButton("Send")
        self.send_button.setObjectName("send")
        self.send_button.setCursor(Qt.PointingHandCursor)
        self.send_button.clicked.connect(self._submit_text)
        row.addWidget(self.text_input, 1)
        row.addWidget(self.send_button)
        root.addLayout(row)

        self.footer_label = QLabel(DISCLAIMER)
        self.footer_label.setObjectName("footer")
        self.footer_label.setAlignment(Qt.AlignCenter)
        root.addWidget(self.footer_label)

        self.window.setFixedWidth(HUD_WIDTH)

    # ------------------------------------------------------------------ window
    def hwnd(self) -> int:
        """Native window handle (so ScreenReader can ignore it)."""
        return int(self.window.winId())

    def show(self) -> None:
        self.window.adjustSize()
        self._reposition()
        self.window.show()
        self.window.raise_()

    def _reposition(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        size = self.window.sizeHint()
        x = geo.x() + max(0, (geo.width() - HUD_WIDTH) // 2)
        y = geo.y() + geo.height() - size.height() - BOTTOM_MARGIN
        self.window.move(x, y)

    def open_settings(self) -> None:
        self.settings_dialog.refresh_mics()
        if self._models_provider is not None:
            try:
                self.settings_dialog.models.refresh(self._models_provider())
            except Exception as exc:
                log.warning("models provider failed: %s", exc)
        self.settings_dialog.sync_language(self.state.language_mode)
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen is not None else None
        self.settings_dialog.fit_to(avail.height() - 20 if avail is not None else 900)
        g = self.window.frameGeometry()
        top = (avail.top() + 10) if avail is not None else 0
        self.settings_dialog.move(
            max(0, g.right() - self.settings_dialog.width()), max(top, g.top() - self.settings_dialog.height() - 10)
        )
        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()

    def _on_gui_thread(self) -> bool:
        return QThread.currentThread() == self.app.thread()

    # ------------------------------------------------------------------ Display API
    def update(self, state: HUDState) -> None:
        """Re-render from state. Must be safe to call from non-GUI threads."""
        if self._on_gui_thread():
            self._apply_state(state)
        else:
            self._signals.state.emit(state)

    def set_mode(self, mode: str) -> None:
        """Connection mode badge: 'full' (hidden), 'basic' or 'minimal'. Safe from any thread."""
        if self._on_gui_thread():
            self._apply_mode(mode)
        else:
            self._signals.mode.emit(mode)

    def _apply_mode(self, mode: str) -> None:
        self.mode = mode
        text = MODE_BADGES.get(mode, "")
        self.mode_badge.setText(text)
        self.mode_badge.setAccessibleName(MODE_ACCESSIBLE.get(mode, ""))
        self.mode_badge.setVisible(bool(text))

    def show_safety_lock(self, plan: ActionPlan) -> None:
        if self._on_gui_thread():
            self._apply_show_lock(plan)
        else:
            self._signals.lock_show.emit(plan)

    def hide_safety_lock(self) -> None:
        if self._on_gui_thread():
            self._apply_hide_lock()
        else:
            self._signals.lock_hide.emit()

    def on_text_submit(self, callback: Callable[[str], None]) -> None:
        self._text_cbs.append(callback)

    def on_push_to_talk(self, pressed: Callable[[], None], released: Callable[[], None]) -> None:
        self._ptt_pressed_cbs.append(pressed)
        self._ptt_released_cbs.append(released)

    def on_language_change(self, callback: Callable[[LanguageMode], None]) -> None:
        self._language_cbs.append(callback)

    def on_confirm(self, callback: Callable[[], None]) -> None:
        self._confirm_cbs.append(callback)

    def on_cancel(self, callback: Callable[[], None]) -> None:
        self._cancel_cbs.append(callback)

    # Settings panel hooks
    def set_models_provider(self, provider: Callable[[], dict]) -> None:
        """``provider()`` returns the model settings to show (plain data; see src/providers/settings_view.py)."""
        self._models_provider = provider

    def on_models_change(self, callback: Callable[[dict], str]) -> None:
        """``callback(change)`` applies what the helper saved and returns a message to show."""
        self._models_cbs.append(callback)

    def set_mic_provider(self, provider: Callable[[], tuple[list[str], str | None]]) -> None:
        """provider() -> (live microphone names, currently selected name or None)."""
        self._mic_provider = provider

    def on_mic_change(self, callback: Callable[[str | None], None]) -> None:
        self._mic_cbs.append(callback)

    def on_quick_launch(self, callback: Callable[[str], None]) -> None:
        self._quick_cbs.append(callback)

    def on_restart(self, callback: Callable[[], None]) -> None:
        self._restart_cbs.append(callback)

    def on_quit(self, callback: Callable[[], None]) -> None:
        self._quit_cbs.append(callback)

    # ------------------------------------------------------------------ global hotkey
    def enable_global_hotkey(self) -> bool:
        """System-wide hold-Ctrl+Space push-to-talk via the `keyboard` package.
        Returns False (HUD-focused Ctrl+Space and the button still work) if unavailable."""
        try:
            import keyboard  # type: ignore

            def _down(_e: Any) -> None:
                if not self._ptt_active and keyboard.is_pressed("ctrl"):
                    self._signals.ptt_pressed.emit()

            def _up(_e: Any) -> None:
                self._signals.ptt_released.emit()

            self._hotkey_hooks = [
                keyboard.on_press_key("space", _down),
                keyboard.on_release_key("space", _up),
            ]
            return True
        except Exception as exc:
            log.warning("global Ctrl+Space hotkey unavailable: %s", exc)
            return False

    def disable_global_hotkey(self) -> None:
        try:
            import keyboard  # type: ignore

            for hook in self._hotkey_hooks:
                keyboard.unhook(hook)
        except Exception:
            pass
        self._hotkey_hooks = []

    # ------------------------------------------------------------------ rendering (GUI thread)
    @Slot(object)
    def _apply_state(self, state: HUDState) -> None:
        self.state = state
        status = state.status or "Ready"
        self.status_label.setText(f"● {status}")
        key = status.strip().lower().split(" ")[0] if status else ""
        key = "safety lock" if status.strip().lower().startswith("safety") else key
        bg, fg, border = PTT_STYLES.get(key, PTT_DEFAULT)
        self.ptt_button.setStyleSheet(
            f"QPushButton#ptt {{ font-size: 20pt; font-weight: 900; padding: 10px 18px;"
            f" color: {fg}; background: {bg}; border: 4px solid {border}; border-radius: 12px; }}"
            f" QPushButton#ptt:focus {{ border-color: {CYAN}; }}"
        )
        self.status_label.setStyleSheet(f"color: {YELLOW if key != 'ready' else WHITE};")

        tier = state.active_model_tier
        self.model_badge.setText(HUD_MODEL_LABELS.get(tier, str(tier)))
        deep = tier == ModelTier.REASONING
        self.model_badge.setStyleSheet(
            f"font-weight: 900; padding: 6px 14px; border-radius: 14px; border: 3px solid "
            f"{YELLOW if deep else WHITE}; color: {BLACK if deep else WHITE}; "
            f"background: {YELLOW if deep else BLACK};"
        )

        btn = self.language_buttons.get(state.language_mode)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        if hasattr(self, "settings_dialog"):
            self.settings_dialog.sync_language(state.language_mode)

        self.transcript_label.setText(f"You: {state.transcript}" if state.transcript else "")
        self.transcript_label.setVisible(bool(state.transcript))
        self.reply_label.setText(f"Inzwi: {state.reply}" if state.reply else "")
        self.reply_label.setVisible(bool(state.reply))
        self.error_label.setText(f"⚠ {state.error_message}" if state.error_message else "")
        self.error_label.setVisible(bool(state.error_message))

        if state.pending_confirmation is not None:
            self._apply_show_lock(state.pending_confirmation)
        else:
            self._apply_hide_lock()

    @Slot(object)
    def _apply_show_lock(self, plan: ActionPlan) -> None:
        detail = plan.reply or plan.reason or f"This will {plan.action}."
        self.safety_lock_label.setText(f"{detail}\nPress CONFIRM (or say “Confirm”) to proceed, CANCEL to stop.")
        self.safety_lock_bar.setVisible(True)
        self.window.adjustSize()
        if self.window.isVisible():
            self._reposition()

    @Slot()
    def _apply_hide_lock(self) -> None:
        if self.safety_lock_bar.isVisible() or not self.safety_lock_bar.isHidden():
            self.safety_lock_bar.setVisible(False)
            self.window.adjustSize()
            if self.window.isVisible():
                self._reposition()

    # ------------------------------------------------------------------ input handlers
    def _fire(self, callbacks: list[Callable[..., None]], *args: Any) -> None:
        for cb in list(callbacks):
            try:
                cb(*args)
            except Exception:
                log.exception("HUD callback failed")

    @Slot()
    def _ptt_press(self) -> None:
        if self._ptt_active:
            return
        self._ptt_active = True
        self._fire(self._ptt_pressed_cbs)

    @Slot()
    def _ptt_release(self) -> None:
        if not self._ptt_active:
            return
        self._ptt_active = False
        self._fire(self._ptt_released_cbs)

    def _submit_text(self) -> None:
        text = self.text_input.text().strip()
        if not text:
            return
        self.text_input.clear()
        self._fire(self._text_cbs, text)

    def _language_clicked(self, mode: LanguageMode) -> None:
        self._fire(self._language_cbs, mode)


def _demo() -> int:  # pragma: no cover - manual preview: python -m src.ui.hud
    hud = InzwiHUD()
    hud.on_text_submit(lambda t: hud.update(HUDState(status="Working · step 1/6", transcript=t,
                                                     active_model_tier=ModelTier.REASONING)))
    hud.on_push_to_talk(lambda: hud.update(HUDState(status="Listening")),
                        lambda: hud.update(HUDState(status="Ready")))
    hud.on_language_change(lambda m: hud.update(HUDState(language_mode=m, reply=f"Language: {m.value}")))
    hud.set_mic_provider(lambda: (["Microphone Array (AMD Audio Device)"], None))
    hud.on_quit(hud.app.quit)
    hud.show()
    return hud.app.exec()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_demo())
