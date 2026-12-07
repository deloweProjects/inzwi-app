"""Inzwi entrypoint: HUD <-> VoiceIO <-> intents / AgentLoop <-> ScreenReader + Executor + Desktop.

Run: python -m src.main

Threading model
- Qt GUI thread: the HUD + Settings panel, the 250 ms foreground-window tracker, mic start/stop,
  barge-in (instant).
- One background worker thread (serial queue): STT, screen capture, CAIMEx, OS actions, TTS.
- Barge-in: every new request (PTT press, Send, quick launch) bumps a generation counter and
  stops speech at once; a running job sees it is stale at its next checkpoint and exits quietly.
- `self.state` (HUDState) is owned here, mutated under a lock, and pushed to the HUD as a copy.
"""

from __future__ import annotations

import copy
import dataclasses
import logging
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

from src.core import config  # noqa: F401  # first: loads .env before other modules read their settings
from src.core import netstate, prompts
from src.brain.online.agent_loop import AgentLoop, AgentOutcome
from src.core.contracts import MAX_AGENT_STEPS, ActionPlan, HUDState, LanguageMode
from src.brain import notepad as notes
from src.brain.notepad import SessionNotepad, Task, match_note_command, split_tasks
from src.brain.talker import Talker
from src.brain.account_desk import AccountDesk, SetupGuide, apply_saved_key
from src.language.setup_phrases import is_stop_word
from src.brain.offline.intents import QUICK_TARGETS, Intent, check_mail, match_intent, open_target, opened_reply, phrase, OPEN_FAILED
from src.memory.conversation import ConversationMemory
from src.conversation.hands_free import (  # noqa: F401  (re-exported for scripts/tests)
    ECHO_SIMILARITY, FOLLOW_UP_ENABLED, FOLLOW_UP_LIMIT, FOLLOW_UP_SECONDS, FOLLOW_UP_SETTLE_S, MIN_ANSWER_SECONDS,
    HandsFree, is_echo, wav_seconds)
from src.conversation.replies import is_confirmation, is_decline  # noqa: F401
from src.conversation.turns import TurnTimer, task_verified
from src.control.offline.access import PROFILE as ACCESS_MODE
from src.control.offline.access import FocusFollower, MouseWatcher, ScreenWatcher, describe_window
from src.language.access_phrases import render as render_phrase
from src.language.interpreter import Interpreter, detect
from src.language.waiting import STILL_WORKING

try:  # deterministic commands that also work offline (speech/modes session); optional until committed
    from src.brain.offline import commands as offline_commands
except Exception:  # pragma: no cover - module not there yet
    offline_commands = None  # type: ignore[assignment]

log = logging.getLogger("inzwi.main")

PROJECT_ROOT = Path(__file__).resolve().parent.parent

READY_GREETING: dict[LanguageMode, str] = {
    LanguageMode.EN: "Inzwi is ready. Hold Control-Space to talk.",
    LanguageMode.SN: "Inzwi yagadzirira. Bata Control-Space kuti utaure.",
    LanguageMode.ND: "I-Inzwi isilungile. Bamba u-Control-Space ukuze ukhulume.",
}
ERROR_REPLY: dict[LanguageMode, str] = {
    LanguageMode.EN: "Something went wrong, but I'm still here. Please try again.",
    LanguageMode.SN: "Pane chakanganisika, asi ndiri pano. Ndapota edzai zvakare.",
    LanguageMode.ND: "Kukhona okungahambanga kahle, kodwa ngilapha. Ngicela uzame futhi.",
}

# Turn flow (yes/no, hands-free answers, echo, task checks, latency) lives in src/conversation.
# Hands-free answers are ON: Inzwi ends almost every action with "what would you like to do next?",
# and a blind user shouldn't have to find the key to answer. The beep settle time and the minimum
# answer length guard against the mic hearing Inzwi itself; on laptop speakers / in a noisy hall,
# INZWI_FOLLOW_UP=0 turns it off.
# One voice: Inzwi always answers in English with the same (Kokoro) voice. Shona / Ndebele are for
# Inzwi answers in the language the user spoke this turn (src/language/interpreter.py).
# INZWI_SPEAK_LANGUAGE=en makes every reply English (Shona / Ndebele are then for listening only).
ENGLISH_VOICE_ONLY = os.getenv("INZWI_SPEAK_LANGUAGE", "native").strip().lower() == "en"
LANGUAGE_NAMES = {LanguageMode.EN: "English", LanguageMode.SN: "Shona", LanguageMode.ND: "Ndebele"}

# Speak up when a window or dialog appears on its own (access.ScreenWatcher). INZWI_ANNOUNCE_WINDOWS=0: off.
# A task the agent is doing carries on in the background when the user asks something new (until
# they say stop). INZWI_BACKGROUND_TASKS=0: a new request cancels it, as before.
# After a mode change, the mouse check-in waits this long before it may ask again.
MODE_CHANGE_QUIET_S = float(os.getenv("INZWI_MODE_CHANGE_QUIET_S", "60"))
BACKGROUND_TASKS = os.getenv("INZWI_BACKGROUND_TASKS", "1").strip().lower() not in ("0", "false", "no", "off")
ANNOUNCE_WINDOWS = os.getenv("INZWI_ANNOUNCE_WINDOWS", "1").strip().lower() not in ("0", "false", "no", "off")


APPUI_EXE = "inzwi.appui.exe"  # window_exe() gives the lower-case file name


def _window_class(hwnd: int) -> str:
    from src.actions.desktop import window_class

    return window_class(hwnd)


def _screen_reader_running() -> bool:
    """A real screen reader (NVDA, Narrator, JAWS) already reads the focus: Inzwi then doesn't."""
    try:
        from src.speech import screen_readers

        return bool(screen_readers.running())
    except Exception:
        return False


def _is_inzwi_ui_window(hwnd: int) -> bool:
    """Windows of Inzwi's own C# window process (HUD, App Settings): never announced."""
    from src.actions.desktop import window_exe

    try:
        return window_exe(hwnd) == APPUI_EXE
    except Exception:
        return False


class InzwiApp:
    """Owns HUDState and wires every module. All collaborators are injectable for tests;
    `run_sync=True` runs worker jobs inline."""

    def __init__(
        self,
        *,
        hud: Any | None = None,
        brain: Any | None = None,
        voice: Any | None = None,
        reader: Any | None = None,
        executor: Any | None = None,
        desktop: Any | None = None,
        settings: Any | None = None,
        agent: Any | None = None,
        memory: Any | None = None,
        profile: Any | None = None,
        bridge: Any | None = None,
        run_sync: bool = False,
        mcp: Any | None = None,
        notepad_store: Any | None = None,
        sight: Any | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._run_sync = run_sync
        # Three workers: a task can keep running in the background while the user's next request
        # (a question, a command) is answered at once.
        self._pool = None if run_sync else ThreadPoolExecutor(max_workers=3, thread_name_prefix="inzwi-worker")
        self._agent_gens: set[int] = set()  # agent tasks running now
        self._detached: set[int] = set()    # ...of which these carry on in the background
        self._gen = 0
        self.target_hwnd: int | None = None
        self.target_title = ""
        self._tracker_timer: Any | None = None

        if settings is None:
            from src.core.settings import SettingsStore

            settings = SettingsStore()
        self.settings = settings
        self.state = HUDState(language_mode=settings.settings.language_mode)

        if hud is None:  # HUD first: it creates the QApplication the highlight overlay needs.
            # The C# window (src/appui) when it's built; the classic Qt HUD (src/ui) otherwise, or
            # with INZWI_UI=classic.
            if os.getenv("INZWI_UI", "").strip().lower() != "classic":
                from src.appui import AppUI

                hud = AppUI.start()
            if hud is None:
                from src.ui.hud import InzwiHUD

                hud = InzwiHUD()
        self.hud = hud
        apply_saved_key(settings.settings)  # an Inzwi account or pasted key wins over .env
        if brain is None:
            from src.brain.online.client import CaimexClient

            brain = CaimexClient()
        self.brain = brain
        if voice is None:
            from src.speech.voice import VoiceIO

            voice = VoiceIO(**self._voice_connections(brain))
        self.voice = voice
        # The brain's talking part (narrates while the acting part works) and the session notepad.
        self.talker = Talker(voice, lambda: self.reply_lang, sync=run_sync)
        if notepad_store is None:
            from src.memory.reminders import ReminderStore

            notepad_store = ReminderStore()
        self.notepad = SessionNotepad(store=notepad_store)  # reminders from last time come back
        self.watcher = ScreenWatcher(self._announce_window, busy=lambda: self.state.status != "Ready",
                                     current=lambda: getattr(self.reader, "last_hwnd", None),
                                     window_class=_window_class, is_own=_is_inzwi_ui_window,
                                     enabled=ANNOUNCE_WINDOWS and not run_sync)
        # Access modes (control/offline/access/profiles.py): what Inzwi does without being asked.
        self.focus = FocusFollower(self._echo_focus, focused=lambda: self.reader.focused_element(),
                                   enabled=lambda: ACCESS_MODE.current.echo_focus and self.state.status == "Ready",
                                   speaking=lambda: bool(getattr(self.voice, "speaking", False)),
                                   other_reader=_screen_reader_running)
        self.mouse = MouseWatcher(self._check_in, enabled=lambda: ACCESS_MODE.current.check_ins,
                                  busy=lambda: self.state.status != "Ready" or bool(getattr(self.voice, "speaking", False)),
                                  on_own_window=lambda p: bool(getattr(self.reader, "is_inzwi_at", lambda *_: False)(*p)))
        ACCESS_MODE.listeners.append(self._on_access_mode)
        self._task: Task | None = None  # the notepad task being worked on
        self._task_lang = LanguageMode.EN  # language the brain answers that task in
        self._run_queue: list[Task] = []  # the rest of a "do X, then Y" request, run in order
        self._offered_task: Task | None = None  # "Shall I do X now?" waiting for a yes / no
        self._offered_ids: set[int] = set()  # never offer the same task twice
        self._last_ok = True
        if reader is None:
            from src.screen.screen_reader import ScreenReader

            reader = ScreenReader()
        self.reader = reader
        if desktop is None:
            from src.actions.desktop import Desktop

            desktop = Desktop()
        self.desktop = desktop
        if executor is None:
            from src.actions.executor import Executor

            executor = Executor(reader, desktop=desktop)
        self.executor = executor
        summarizer = getattr(brain, "summarize_conversation", None)
        self.memory = memory or ConversationMemory(summarizer=summarizer if callable(summarizer) else None)
        if profile is None:
            from src.memory.user_profile import UserProfile

            profile = UserProfile()
        self.profile = profile
        # The interpreter: English brain, the user's own language at the edges (src/language).
        self.bridge = bridge or Interpreter(lambda *a, **k: self.brain.translate(*a, **k))
        self._spoken: LanguageMode | None = None  # the language the user actually used last turn
        if agent is None:
            from src.skills.gmail import EmailSkill

            agent = AgentLoop(brain, reader, executor, desktop, email=EmailSkill(desktop, reader, self.profile))
        self.agent = agent
        if hasattr(agent, "screen_lock"):
            agent.screen_lock = threading.Lock()  # background and new tasks take turns on the screen
        self.mcp = mcp if mcp is not None else self._start_mcp()
        if self.mcp is not None:
            if hasattr(self.executor, "mcp"):
                self.executor.mcp = self.mcp
            if hasattr(self.brain, "tools_catalog"):
                self.brain.tools_catalog = self.mcp.catalog  # JSON mode: tools listed in the prompt
            if hasattr(self.brain, "mcp"):
                self.brain.mcp = self.mcp  # tool mode: MCP tools as native function tools
        self.sight = sight if sight is not None else self._make_sight()
        if self.sight is not None and hasattr(self.brain, "openai"):
            self.brain.sight = self.sight  # the agent's "see" tool
        if hasattr(getattr(self.brain, "providers", None), "on_change"):
            self.brain.providers.on_change(self._apply_models)  # live model switching
        # AI credit: the Inzwi account, top-ups by voice, and the spoken first-run setup.
        self.account = AccountDesk(settings, getattr(self.brain, "providers", None), self._say_line,
                                   background=self._submit)
        self.setup = SetupGuide(self.account, self._say_line, on_language=self._apply_language,
                                yes=is_confirmation, no=is_decline)
        self.last_spoken = ""  # what Inzwi last said (for "repeat that")
        self.follow_up_enabled = FOLLOW_UP_ENABLED
        self._sleep = __import__("time").sleep

        saved_mic = settings.settings.mic_name
        if saved_mic and hasattr(self.voice, "set_input_device"):
            if not self.voice.set_input_device(saved_mic):
                log.warning("saved microphone %r not available; using system default", saved_mic)

        try:
            self.reader.add_ignored_hwnd(self.hud.hwnd())
        except Exception as exc:
            log.warning("could not register HUD hwnd: %s", exc)

        self.hud.on_text_submit(self.on_text_submit)
        self.hud.on_push_to_talk(self.on_ptt_pressed, self.on_ptt_released)
        self.hud.on_language_change(self.on_language_change)
        self.hud.on_confirm(self.on_confirm)
        self.hud.on_cancel(self.on_cancel)
        for hook, cb in (("on_mic_change", self.on_mic_change), ("on_quick_launch", self.on_quick_launch),
                         ("on_restart", self.restart), ("on_quit", self.quit)):
            if hasattr(self.hud, hook):
                getattr(self.hud, hook)(cb)
        if hasattr(self.hud, "set_mic_provider"):
            self.hud.set_mic_provider(self.mic_choices)
        providers = getattr(self.brain, "providers", None)
        if hasattr(self.hud, "on_account_action"):
            self.hud.on_account_action(self.on_account_action)
        if providers is not None and hasattr(self.hud, "set_models_provider"):
            from src.providers import apply_settings, settings_state

            self.hud.set_models_provider(lambda: settings_state(providers))
            self.hud.on_models_change(lambda change: apply_settings(providers, change))

        if getattr(self.brain, "openai", "present") is None and settings.settings.setup_done:
            self.state.error_message = "No AI credit yet: say 'set up Inzwi', or open App Settings, AI credit."
        self._push()

    # ------------------------------------------------------------------ state plumbing
    @property
    def language(self) -> LanguageMode:
        """The language the user SPEAKS (speech recognition, translation in)."""
        return self.state.language_mode

    @property
    def reply_lang(self) -> LanguageMode:
        """The language Inzwi SPEAKS: the one the user just spoke (the picked one before their first
        turn), or always English with INZWI_SPEAK_LANGUAGE=en."""
        if getattr(self, "english_voice_only", ENGLISH_VOICE_ONLY):
            return LanguageMode.EN
        return getattr(self, "_spoken", None) or self.language

    def _set(self, **changes: Any) -> None:
        with self._lock:
            for key, value in changes.items():
                setattr(self.state, key, value)
        self._push()

    def _push(self) -> None:
        with self._lock:
            snapshot = dataclasses.replace(self.state)
        try:
            self.hud.update(snapshot)
        except Exception as exc:
            log.warning("HUD update failed: %s", exc)

    def _new_request(self) -> int:
        """Barge-in: silence speech immediately and start a new request. A task the agent is still
        doing carries on in the background (its result is spoken when it's done) unless the user
        says stop; everything else that was running is dropped."""
        with self._lock:
            if BACKGROUND_TASKS:
                self._detached |= self._agent_gens
            self._gen += 1
            gen = self._gen
        talker = getattr(self, "talker", None)
        if talker is not None:
            talker.cancel()  # drop queued narration and stop the heartbeat
        try:
            self.voice.stop_speaking()
        except Exception:
            pass
        return gen

    def _stale(self, gen: int) -> bool:
        return gen != self._gen and gen not in self._detached

    def _foreground(self, gen: int | None) -> bool:
        """The request the user is waiting on now (not a task carrying on in the background)."""
        return gen is None or gen == self._gen

    def stop_everything(self) -> None:
        """"Stop": end the current request and every background task, and stop talking."""
        with self._lock:
            self._detached.clear()
            self._gen += 1
        self.account.cancel()
        self.setup.cancel()
        try:
            self.talker.cancel()
            self.voice.stop_speaking()
        except Exception:
            pass

    def _submit(self, job: Callable[..., None], *args: Any) -> None:
        def guarded() -> None:
            try:
                job(*args)
            except Exception as exc:  # the demo must never crash
                log.exception("worker job failed")
                self._earcon("error")
                reply = prompts.localized(ERROR_REPLY, self.reply_lang)
                self._set(status="Error", error_message=str(exc), reply=reply)
                self._speak(reply)
                self._set(status="Ready")

        if self._pool is None:
            guarded()
        else:
            self._pool.submit(guarded)

    def _speak(self, text: str, language: LanguageMode | None = None, gen: int | None = None) -> None:
        if not text or (gen is not None and self._stale(gen)):
            return
        try:
            lang = self.reply_lang if self.reply_lang is LanguageMode.EN else (language or self.language)
            self.talker.speak(text, lang)  # waits for narration still playing: one voice at a time
        except Exception as exc:
            log.warning("speak failed: %s", exc)

    def _earcon(self, kind: str) -> None:
        try:
            if hasattr(self.voice, "earcon"):
                self.voice.earcon(kind)
        except Exception:
            pass

    def _finish(self, reply: str, gen: int | None = None, earcon: str = "done",
                language: LanguageMode | None = None) -> None:
        if gen is not None and self._stale(gen):
            return
        foreground = self._foreground(gen)
        self._last_ok = earcon != "error"
        if foreground:
            self.talker.working(False)
        self.watcher.mark_activity()  # windows appearing now came from what Inzwi just did
        self._earcon(earcon)
        self.last_spoken = reply or self.last_spoken
        if not foreground:  # a background task finished: say it, leave the current request's status
            self._set(reply=reply)
            self._speak(reply, language, gen=gen)
            return
        self._set(status="Speaking", reply=reply)
        if self._timer.t0 is not None:
            self._mark("brain")
        if self._run_queue and earcon != "error":
            log.info("[notepad] quiet (more tasks queued): %s", reply)  # only the final result is spoken
        else:
            self._speak(reply, language, gen=gen)
        self._log_latency()
        if gen is None or not self._stale(gen):
            self._set(status="Ready")

    # ------------------------------------------------------------------ access modes
    def _on_access_mode(self, old: Any, new: Any) -> None:
        """The user switched mode (by voice, or by saying yes to the mouse check-in): apply it."""
        self.watcher.enabled = ANNOUNCE_WINDOWS and new.announce_windows and self._pool is not None
        self.mouse.snooze(MODE_CHANGE_QUIET_S)  # they just told us what they want: not right away
        hud = self.hud
        try:
            if new.hands_on and not old.hands_on and callable(getattr(hud, "minimise", None)):
                hud.minimise()  # the user drives: the window shrinks to the corner dot
            elif old.hands_on and not new.hands_on and callable(getattr(hud, "restore", None)):
                hud.restore()
        except Exception as exc:
            log.debug("window change for access mode failed: %s", exc)

    def _echo_focus(self, line: str) -> None:
        """FocusFollower: the user moved the keyboard focus (reader / hybrid modes): say where."""
        try:
            self.voice.stop_speaking()  # the previous element's name is out of date already
            self.talker.say(line, LanguageMode.EN)
        except Exception as exc:
            log.debug("focus echo failed: %s", exc)

    def _check_in(self) -> None:
        """MouseWatcher: the user started moving the mouse while Inzwi was idle. Ask, don't assume."""
        if offline_commands is None or not hasattr(offline_commands, "ask_hands_on"):
            return
        gen = self._gen

        def job() -> None:
            if self._stale(gen) or self.state.status != "Ready":
                return
            text, lang = offline_commands.ask_hands_on(self.reply_lang)
            self._finish(text, gen, earcon="done", language=lang or LanguageMode.EN)
            self._maybe_listen_for_answer(text, gen)  # "yes" switches to hybrid mode

        self._submit(job)

    def _announce_window(self, hwnd: int, dialog: bool) -> None:
        """ScreenWatcher (any thread): a window or dialog came up on its own. Read it and say what
        it is and what the choices are, on the worker, unless the user has started something."""
        gen = self._gen

        def job() -> None:
            if self._stale(gen) or self.state.status != "Ready":
                return
            snap = self.reader.capture()
            if self._stale(gen) or getattr(self.reader, "last_hwnd", None) != hwnd:
                return
            english = describe_window(snap, dialog)
            text, voice_lang = self._localize(english, LanguageMode.EN)
            self.last_spoken = text
            self._set(reply=text)
            self._speak(text, voice_lang, gen=gen)

        self._submit(job)

    def _localize(self, english: str, brain_language: LanguageMode) -> tuple[str, LanguageMode]:
        """English brain reply -> (text to speak, voice language). If the brain already answered in
        the user's language (bridge fallback) it is spoken as is; if translation fails, the English
        text is spoken with the English voice rather than mispronounced or dropped."""
        lang = self.reply_lang
        if lang is LanguageMode.EN or brain_language is not LanguageMode.EN or not english:
            return english, lang
        local = render_phrase(english, lang)  # access / sight replies: Shona and Ndebele tables, offline
        if local:
            return local, lang
        translated = self.bridge.from_english(english, lang)
        return (translated, lang) if translated else (english, LanguageMode.EN)

    def _context(self) -> dict | None:
        ctx: dict = {}
        try:
            conv = self.memory.context()
            if conv:
                ctx["conversation"] = conv
            facts = self.profile.as_list()
            if facts:
                ctx["user_profile"] = facts
            tasks = self.notepad.as_context(exclude=self._task)
            if tasks:
                ctx["session_tasks"] = tasks
            if not ACCESS_MODE.current.ai_drives:
                ctx["access_mode"] = (f"{ACCESS_MODE.name} mode: the user is driving the computer themselves. "
                                      "Answer and explain; only click or type if they clearly ask you to.")
        except Exception as exc:
            log.debug("context build failed: %s", exc)
        return ctx or None

    def _apply_memory_ops(self, remember: list[str], forget: list[str]) -> None:
        for fact in remember or []:
            try:
                self.profile.remember(fact)
            except Exception as exc:
                log.warning("remember failed: %s", exc)
        for query in forget or []:
            try:
                self.profile.forget(query)
            except Exception as exc:
                log.warning("forget failed: %s", exc)

    def _remember_turn(self, user: str, reply: str, actions: list[str] | None = None) -> None:
        try:
            self.memory.add(user, reply, actions, self.target_title)
        except Exception as exc:
            log.debug("memory add failed: %s", exc)

    # ------------------------------------------------------------------ foreground tracking
    def track_foreground(self) -> None:
        """Called every ~250 ms on the GUI thread: cache the last non-Inzwi window."""
        try:
            self.reader.remember_foreground_window()
            hwnd = getattr(self.reader, "last_hwnd", None)
            if hwnd and hwnd != self.target_hwnd:
                from src.actions.desktop import window_title

                self.target_hwnd = hwnd
                self.target_title = window_title(hwnd)
                log.debug("target window: %s (%s)", self.target_title, hwnd)
                self.watcher.on_foreground(hwnd)  # a new window in front: announce it if it came on its own
        except Exception as exc:
            log.debug("foreground tracking failed: %s", exc)

    def start_foreground_tracker(self, interval_ms: int = 250) -> None:
        from PySide6.QtCore import QTimer

        self.track_foreground()
        self._tracker_timer = QTimer()
        self._tracker_timer.setInterval(interval_ms)
        self._tracker_timer.timeout.connect(self.track_foreground)
        self._tracker_timer.start()

    # ------------------------------------------------------------------ HUD callbacks (GUI thread)
    def on_text_submit(self, text: str) -> None:
        """Backup text input: same pipeline as voice, minus STT."""
        gen = self._new_request()
        self._submit(self.handle_command, text, gen)

    def on_ptt_pressed(self) -> None:
        gen = self._new_request()  # barge-in: speech stops the instant the user wants to talk
        self._ptt_gen = gen
        self.track_foreground()
        self._earcon("listening")
        try:
            self.voice.start_recording()
        except Exception as exc:
            log.warning("start_recording failed: %s", exc)
        self._set(status="Listening", error_message=None)

    def on_ptt_released(self) -> None:
        """stop_recording waits for the speech tail and trims silence, so it runs on the worker."""
        gen = getattr(self, "_ptt_gen", self._gen)
        self._set(status="Thinking")
        self._submit(self._finish_recording, gen)

    def _stop_rec_safe(self) -> bytes:
        try:
            return self.voice.stop_recording() or b""
        except Exception as exc:
            log.warning("stop_recording failed: %s", exc)
            return b""

    def _finish_recording(self, gen: int) -> None:
        self.handle_audio(self._stop_rec_safe(), gen)

    def on_language_change(self, mode: LanguageMode) -> None:
        """Pill / Settings -> state + saved setting; confirmation spoken in the new language."""
        gen = self._new_request()
        self._apply_language(LanguageMode(mode))
        self._submit(self._announce_language, LanguageMode(mode), gen)

    def on_confirm(self) -> None:
        gen = self._new_request()
        self._submit(self.confirm_pending, gen)

    def on_cancel(self) -> None:
        gen = self._new_request()
        self._submit(self.cancel_pending, gen)

    def on_quick_launch(self, key: str) -> None:
        gen = self._new_request()
        intent = Intent("check_mail") if key == "gmail" else Intent("open", target=QUICK_TARGETS.get(key))
        if intent.kind == "open" and intent.target is None:
            return
        self._submit(self.run_intent, intent, gen)

    def mic_choices(self) -> tuple[list[str], str | None]:
        try:
            names = [d["name"] for d in self.voice.list_input_devices()]
        except Exception:
            names = []
        current = getattr(self.voice, "input_device", None)
        return names, (getattr(self.voice, "input_device_name", None) if current is not None else None)

    def on_mic_change(self, name: str | None) -> None:
        ok = self.voice.set_input_device(name) if hasattr(self.voice, "set_input_device") else False
        if ok:
            self.settings.update(mic_name=name)
            self._set(error_message=None, reply=f"Microphone: {name or 'System default'}")
        else:
            self._set(error_message=f"Microphone '{name}' is not available.")

    # ------------------------------------------------------------------ pipeline (worker thread)
    # ------------------------------------------------------------------ latency log
    @property
    def _timer(self) -> TurnTimer:
        timer = self.__dict__.get("_turn_timer")
        if timer is None:
            timer = self.__dict__["_turn_timer"] = TurnTimer()
        return timer

    def _turn_start(self) -> None:
        self._timer.start()

    def _mark(self, stage: str) -> None:
        """Time since the previous mark, e.g. 'stt 0.92s' (one line per turn, see _log_latency)."""
        self._timer.mark(stage)

    def _log_latency(self) -> None:
        first = getattr(self.voice, "last_first_audio_s", None)
        line = self._timer.line(first if isinstance(first, (int, float)) else None)
        if line:
            log.info("[latency] %s", line)

    def _acknowledge(self) -> None:
        """Short cached "one moment" (non-blocking), at most once per turn."""
        if getattr(self, "_acked", False) or not hasattr(self.voice, "acknowledge"):
            return
        self._acked = True
        try:
            self.voice.acknowledge(self.reply_lang)
        except Exception:
            pass

    def handle_audio(self, wav: bytes, gen: int | None = None) -> None:
        gen = self._gen if gen is None else gen
        if self._stale(gen):
            return
        self._turn_start()
        text = ""
        if wav:
            try:
                text = self.voice.transcribe(wav, self.language)  # EN/SN run on the PC
            except Exception as exc:
                log.warning("transcribe failed: %s", exc)
        self._mark(f"stt[{getattr(self.voice, 'last_stt_source', None) or '-'}]")
        if self._stale(gen):
            return
        follow_up, self._follow_up_turn = getattr(self, "_follow_up_turn", False), False
        why = self._hands_free.ended(text, self.last_spoken, self._is_known_command) if follow_up else None
        if why:
            # Hands-free listening heard nothing real, or Inzwi's own voice: stop quietly.
            log.info("[follow-up] ended (%s)", why)
            self._set(status="Ready")
            return
        if not text.strip():
            can_local = getattr(self.voice, "can_transcribe_offline", lambda _m: False)(self.language)
            offline = netstate.CAIMEX.is_down and not can_local
            table = prompts.VOICE_OFFLINE_REPLIES if offline else prompts.NOT_HEARD_REPLIES
            self._finish(prompts.localized(table, self.reply_lang), gen, earcon="error")
            return
        self.handle_command(text, gen)

    def handle_command(self, user_text: str, gen: int | None = None) -> None:
        """Safety Lock answer -> instant commands (raw, then English) -> agent (English brain) -> speak.

        Shona/Ndebele: the user's words are translated to English for the brain, and the English reply
        is translated back before it is spoken (src.speech.online.translate). Fixed phrases come from SN/ND tables."""
        gen = self._gen if gen is None else gen
        text = (user_text or "").strip()
        if not text or self._stale(gen):
            return
        self.talker.begin_turn()
        self.watcher.mark_activity()
        self.mouse.mark_activity()  # the pointer may move now because of what Inzwi does

        # A pending Safety Lock turns the next utterance into its answer (multilingual yes/no regex).
        if self.state.pending_confirmation is not None:
            self._set(transcript=text)
            if is_confirmation(text):
                self.confirm_pending(gen)
            else:
                self.cancel_pending(gen)
            return

        self._earcon("working")
        self._set(transcript=text, reply="", error_message=None)
        # The picked language is a hint: detect what was really said (English set to Shona and
        # spoken in English skips translation entirely). Replies follow it (reply_lang).
        lang = self._spoken = detect(text, self.language)
        self._acked = False
        if self._timer.t0 is None:
            self._turn_start()  # typed request: the turn starts here

        # 0a. First-run setup, an open top-up question, and "top up" / "my balance" / "set up Inzwi".
        if self._try_account(text, lang, gen):
            return
        # 0. Inzwi offered a task from the notepad ("Shall I do X now?"): yes runs it, no keeps it.
        if self._answer_offer(text, gen):
            return
        # 0b. The notepad itself: "what's on my list", "remind me to ...", "carry on", "clear my list".
        if self._try_note(text, gen):
            return

        # 1. Instant, deterministic commands on what the user actually said (works offline, any
        # language). A "do X, then Y" request skips this: its parts are tried one by one below.
        compound = len(split_tasks(text)) > 1
        if not compound and self._try_instant(text, lang, text, gen):
            return

        # 2. Bridge in: the brain thinks in English.
        # brain_lang = the language the brain answers in (English when Inzwi speaks English only).
        english, brain_lang = text, self.reply_lang if self.reply_lang is LanguageMode.EN else lang
        if self.bridge.needed(lang):
            if not netstate.CAIMEX.is_down:
                self._acknowledge()  # the user hears "one moment" during translation, not after it
            translated = self.bridge.to_english(text, lang)
            self._mark("translate")
            if self._stale(gen):
                return
            if translated:
                english, brain_lang = translated, LanguageMode.EN
                if self._try_note(english, gen):
                    return
                compound = len(split_tasks(english)) > 1
                if not compound and self._try_instant(english, LanguageMode.EN, english, gen):
                    return

        # 3. Write the request down: one notepad task per step of a "do X, then Y" request. The
        # first runs now, the rest in order as each one is verified done.
        parts = split_tasks(english) or [english]
        tasks = self.notepad.add_many(parts, kind="step" if len(parts) > 1 else "request")
        self._run_queue = tasks[1:]
        if len(tasks) > 1:
            log.info("[notepad] %d tasks: %s", len(tasks), " | ".join(t.text for t in tasks))
        self._run_task(tasks[0], brain_lang, gen, instant=len(tasks) > 1)

    # ------------------------------------------------------------------ tasks (notepad)
    def _on_step(self, gen: int) -> Callable[[int, ActionPlan], None]:
        def on_step(step: int, plan: ActionPlan) -> None:
            if self._stale(gen):
                return
            if not self._foreground(gen):
                return  # a background task: the window shows the request the user is on now
            if step > 1:
                self._earcon("working")
            if getattr(plan, "tasks", None):  # the brain's own checklist -> parts on the notepad
                self.notepad.sync_checklist(self._task, plan.tasks)
            self._set(status=f"Working · step {step}/{MAX_AGENT_STEPS}", active_model_tier=plan.model_tier,
                      reply=plan.reply if plan.action not in ("speak_only", "summarize") else self.state.reply)
        return on_step

    def _run_task(self, task: Task, brain_lang: LanguageMode, gen: int, instant: bool = True) -> None:
        """Do one notepad task: instant command if one matches, else the agent. Bookkeeping (done /
        failed / waiting) happens when it finishes, then the next queued task runs (_after_task)."""
        if self._stale(gen):
            return
        self._task, self._task_lang = task, brain_lang
        self.notepad.start(task)
        if instant and self._try_instant(task.text, LanguageMode.EN, task.text, gen):
            (self.notepad.done if self._last_ok else self.notepad.failed)(task, "" if self._last_ok else self.last_spoken)
            self._after_task(gen, self.last_spoken)
            return

        # Offline and nothing matched: say what still works instead of failing.
        if netstate.CAIMEX.is_down and offline_commands is not None and hasattr(offline_commands, "offline_help"):
            try:
                help_text = offline_commands.offline_help(self.reply_lang)
            except Exception:
                help_text = ""
            if help_text:
                self.notepad.failed(task, "offline")
                self._run_queue = []
                self._finish(help_text, gen, earcon="error")
                self._remember_turn(task.text, help_text)
                return

        # The agent (conversation + computer control), with memory, the user profile and the notepad.
        tier = self.brain.choose_tier(task.text)
        self._set(status="Thinking", active_model_tier=tier)
        self._acknowledge()
        self.talker.working(True, task.text)  # heartbeat if the acting part goes quiet for long
        self._run_agent(task.text, brain_lang, gen, self._on_step(gen))

    def _settle_task(self, status: str, note: str = "", task: Task | None = None) -> None:
        task = task or self._task
        if task is None:
            return
        {notes.DONE: self.notepad.done, notes.FAILED: self.notepad.failed,
         notes.WAITING: self.notepad.waiting}.get(status, self.notepad.done)(task, note)
        if status in (notes.DONE, notes.FAILED):
            self.notepad.settle_children(task, status == notes.DONE)
        log.info("[notepad] %s", task.line())

    def _after_task(self, gen: int, spoken: str = "") -> bool:
        """After a task is settled: run the next queued one if it worked, otherwise (or when the
        queue is empty) offer an open task from earlier. True if something more was said or run."""
        if self._stale(gen):
            return True
        task = self._task
        ok = task is None or task.status == notes.DONE
        if self._run_queue and ok:
            nxt = self._run_queue.pop(0)
            self.talker.begin_turn()
            self._acked = False
            self._run_task(nxt, self._task_lang, gen)
            return True
        if self._run_queue:  # a step failed: stop rather than act on a screen we didn't expect
            offer, self._run_queue = self._run_queue[0], []
            english = (f"Because that didn't work, I've stopped there. Next on the list was {offer.text}. "
                       "Shall I try it anyway?")
        else:
            if (spoken or "").rstrip().endswith("?"):
                return False  # Inzwi just asked something: let the user answer that first
            offer = next((t for t in self.notepad.open_tasks()
                          if t is not task and t.status in (notes.PENDING, notes.FAILED)
                          and t.id not in self._offered_ids), None)
            if offer is None:
                return False
            english = (f"By the way, {offer.text} didn't work earlier. Shall I try it again?"
                       if offer.status == notes.FAILED else
                       f"By the way, {offer.text} is still on your list. Shall I do it now?")
        self._offered_task = offer
        self._offered_ids.add(offer.id)
        text, voice_lang = self._localize(english, LanguageMode.EN)
        self.last_spoken = text
        self._set(reply=text)
        self._speak(text, voice_lang, gen=gen)
        self._set(status="Ready")
        self._maybe_listen_for_answer(text, gen)
        return True

    def _answer_offer(self, text: str, gen: int) -> bool:
        offer, self._offered_task = self._offered_task, None
        if offer is None or not offer.is_open:
            return False
        if is_confirmation(text):
            self._run_queue = []
            self._run_task(offer, LanguageMode.EN, gen)  # task text is what the brain was given
            return True
        if is_decline(text):
            reply, voice_lang = self._localize("Okay, I'll keep it on your list for later.", LanguageMode.EN)
            self._finish(reply, gen, language=voice_lang)
            return True
        return False  # something else: handle it as a new request

    def _recall_reminders(self) -> None:
        """At start-up: bring up reminders saved last time ("remind me to ..." survives a restart)."""
        restored = [t for t in getattr(self.notepad, "restored", []) if t.is_open]
        if not restored:
            return
        names = [t.text for t in restored[:3]]
        listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        more = f" and {len(restored) - 3} more" if len(restored) > 3 else ""
        english = (f"From last time, you asked me to remind you to {listed}{more}. "
                   f"Shall I do {restored[0].text} now?")
        text, voice_lang = self._localize(english, LanguageMode.EN)
        self._offered_task = restored[0]
        self.last_spoken = text
        self._set(reply=text)
        self._speak(text, voice_lang)

    def _try_note(self, text: str, gen: int) -> bool:
        """Notepad voice commands. True if handled."""
        cmd = match_note_command(text)
        if cmd is None:
            return False
        offer: Task | None = None
        if cmd.kind == "list":
            english = self.notepad.spoken_summary()
            offer = next(iter(self.notepad.open_tasks()), None)
        elif cmd.kind == "add":
            offer = self.notepad.add(cmd.text, kind="reminder")
            english = f"Okay, I've written that down: {offer.text}. Shall I do it now?"
        elif cmd.kind == "clear":
            english = ("Done, your list is clear." if self.notepad.clear() else "Your list was already empty.")
            self._run_queue = []
        else:  # "next"
            nxt = self.notepad.next_pending() or next(
                (t for t in self.notepad.open_tasks() if t.status == notes.FAILED), None)
            if nxt is not None:
                self._run_task(nxt, LanguageMode.EN, gen)
                return True
            english = "There's nothing left on your list. What would you like to do next?"
        reply, voice_lang = self._localize(english, LanguageMode.EN)
        self._finish(reply, gen, language=voice_lang)
        self._remember_turn(text, reply)
        if offer is not None:
            self._offered_task = offer  # not marked as offered: it may be brought up again later
        return True

    def _run_agent(self, english: str, brain_lang: LanguageMode, gen: int,
                   on_step: Callable[[int, ActionPlan], None] | None = None,
                   history: list[str] | None = None) -> None:
        """Run (or resume) the agent for ``english`` and speak / lock / switch on its outcome."""
        context = self._context()
        kwargs: dict[str, Any] = {"context": context} if context else {}
        if history:
            kwargs["history"] = history
        task = self._task  # this run's task: a newer request may replace self._task meanwhile
        agent = self.agent
        with self._lock:
            if self._agent_gens and hasattr(agent, "screen_lock"):
                agent = copy.copy(agent)  # another task runs in the background: its own step state
            self._agent_gens.add(gen)
        try:
            outcome: AgentOutcome = agent.run(english, brain_lang, on_step=on_step,
                                              should_stop=lambda: self._stale(gen), **kwargs)
        finally:
            background = not self._foreground(gen)
            with self._lock:
                self._agent_gens.discard(gen)
                self._detached.discard(gen)
            if not background:
                self.talker.working(False)
        if outcome.cancelled or (self._stale(gen) and not background):
            if task is not None and task.is_open:
                self.notepad.reopen(task, "interrupted")  # stays on the list
            if not background:
                self._run_queue = []
            return
        if background:
            self._finish_background(english, brain_lang, gen, outcome, task)
            return
        self._set(active_model_tier=outcome.model_tier)
        self._apply_memory_ops(getattr(outcome, "remember", []), getattr(outcome, "forget", []))
        if outcome.new_language is not None:
            self._settle_task(notes.DONE)
            self._apply_language(outcome.new_language)  # voice switch -> pill + saved setting
            self._remember_turn(english, outcome.reply, outcome.steps)
            self._finish(self._switch_confirmation(outcome.new_language), gen,
                         language=outcome.new_language)
            return
        if outcome.pending is not None:
            self._settle_task(notes.WAITING, "Safety Lock")
            # Remember the task so a confirmed intermediate step (done=false) carries on afterwards.
            self._pending_task = (english, brain_lang, list(outcome.steps))
            self._pending_offer = getattr(outcome, "offer_remember", None)
            self._remember_turn(english, f"(asked to confirm) {outcome.pending.reply}", outcome.steps)
            self._enter_safety_lock(outcome.pending, outcome.pending_message, gen,
                                    english=brain_lang is LanguageMode.EN)
            return
        self._remember_turn(english, outcome.reply, outcome.steps)
        # Verified: the agent checked each step against the new screen; succeeded=False means it
        # gave up (loop guard, step limit, missing email skill...), so the task stays open.
        ok = task_verified(outcome)
        if ok and not outcome.steps and self._task is not None and self._task.kind == "request":
            self.notepad.remove(self._task)  # just conversation (nothing was done): not a task
        else:
            self._settle_task(notes.DONE if ok else notes.FAILED, "" if ok else outcome.reply)
        spoken, voice_lang = self._localize(outcome.reply, brain_lang)
        if self._stale(gen):
            return
        self._finish(spoken, gen, earcon="done" if outcome.succeeded else "error", language=voice_lang)
        if self._after_task(gen, spoken):
            return
        self._maybe_listen_for_answer(spoken, gen)

    @property
    def _hands_free(self) -> HandsFree:
        hf = self.__dict__.get("_hands_free_state")
        if hf is None:
            hf = self.__dict__["_hands_free_state"] = HandsFree()
        return hf

    def _is_known_command(self, text: str) -> bool:
        """A one-word hands-free answer is kept only if it's a command Inzwi knows ("stop", "help")."""
        if self.setup.active or self.account.waiting.value != "none":
            return True  # "Shona", "yes", "two": answers to the question Inzwi just asked
        try:
            if offline_commands is not None and offline_commands.match(text, self.language) is not None:
                return True
            return match_intent(text) is not None
        except Exception:
            return False

    def _maybe_listen_for_answer(self, spoken: str, gen: int) -> None:
        """Inzwi asked a question: keep the mic open a few seconds so the user can just answer
        (no key press). The rules are in conversation.hands_free."""
        listen = getattr(self.voice, "listen_once", None)
        enabled = getattr(self, "follow_up_enabled", FOLLOW_UP_ENABLED)
        if self._stale(gen) or not self._hands_free.should_listen(spoken, enabled, callable(listen)):
            return
        self._earcon("listening")
        self._set(status="Listening")
        self._sleep(FOLLOW_UP_SETTLE_S)  # let the beep pass, or the mic hears it as speech
        if self._stale(gen):
            return
        try:
            wav = listen(max_seconds=FOLLOW_UP_SECONDS)
        except Exception as exc:
            log.warning("listen_once failed: %s", exc)
            wav = b""
        if self._stale(gen):
            return
        if not self._hands_free.is_answer(wav):
            self._set(status="Ready")
            return
        self._set(status="Thinking")
        self._follow_up_turn = True
        self.handle_audio(wav, gen)

    # ------------------------------------------------------------------ AI credit (brain.account_desk)
    def _say_line(self, text: str, language: LanguageMode) -> None:
        """Setup and top-up lines, spoken in their own language (Shona text never goes to an English
        voice); a question keeps the mic open for the answer."""
        if not text:
            return
        gen = self._gen
        self.last_spoken = text
        self._set(status="Speaking", reply=text)
        try:
            self.talker.speak(text, language)
        except Exception as exc:
            log.warning("speak failed: %s", exc)
        self._set(status="Ready")
        self._push_account()
        self._maybe_listen_for_answer(text, gen)

    def _try_account(self, text: str, lang: LanguageMode, gen: int) -> bool:
        if self.setup.active:
            if is_stop_word(text):
                self.setup.cancel()
                return False  # "stop" carries on to the usual stop
            self.setup.answer(text)
            return True
        if self.account.answer(text, lang, is_confirmation, is_decline):
            return True
        cmd = self.account.command(text)
        if cmd is None:
            return False
        if self.account.on_command(cmd, text, lang) == "setup":
            self.setup.start(lang, from_language=False)
        return True

    def account_state(self, message: str = "", busy: bool = False) -> dict:
        state = self.account.state()
        state.update(balance=self.account.balance_line(LanguageMode.EN) if self.account.has_account else "",
                     message=message, busy=busy)
        return state

    def _push_account(self, message: str = "", busy: bool = False) -> None:
        send = getattr(self.hud, "send_account", None)
        if callable(send):
            try:
                send(self.account_state(message, busy))
            except Exception as exc:
                log.debug("account page not updated: %s", exc)

    def on_account_action(self, action: str, value: str) -> None:
        """The AI credit page in App Settings (a sighted helper)."""
        from src.providers import account as acc

        def job() -> None:
            lang = self.reply_lang
            if action == "create":
                msisdn = acc.normalize_zw(value)
                if msisdn is None:
                    self._push_account("That isn't a Zimbabwe mobile number. Type it like 0771234567.")
                    return
                ok = self.account.create_account(msisdn, lang)
                self._push_account("The account is ready. Choose an amount to top up." if ok
                                   else "Couldn't make the account. Check the internet and try again.")
            elif action == "topup":
                try:
                    usd = float(value)
                except ValueError:
                    return
                self._push_account(f"Sent. The phone ending {self.account.s.phone[-4:]} will ask for the PIN.", busy=True)
                ok = self.account.top_up(usd, lang)
                self._push_account("Paid: the credit is in." if ok else "Not paid yet. Nothing was taken unless the PIN was entered.")
            elif action == "key":
                ok = self.account.save_own_key(value)
                self._push_account("The key works and is saved." if ok else "That key didn't work. Nothing was changed.")
            elif action == "setup":
                self.setup.start(lang, from_language=True)
            else:
                self._push_account()

        self._submit(job)

    def _try_instant(self, text: str, language: LanguageMode, memory_text: str, gen: int) -> bool:
        """Deterministic commands first (offline_commands, then the quick intents). True if handled."""
        if offline_commands is not None:
            try:
                cmd = offline_commands.match(text, language)
            except Exception as exc:
                log.warning("offline command match failed: %s", exc)
                cmd = None
            if cmd is not None:
                return self._run_offline_command(cmd, memory_text, gen)
        intent = match_intent(text)
        if intent is not None:
            self.run_intent(intent, gen)
            self._remember_turn(memory_text, self.last_spoken)
            return True
        return False

    def _run_offline_command(self, cmd: Any, memory_text: str, gen: int) -> bool:
        ctx = offline_commands.CommandContext(
            reader=self.reader, executor=self.executor, desktop=self.desktop, voice=self.voice,
            hud=self.hud, language=self.reply_lang, last_reply=self.last_spoken,
            stop=self.stop_everything, sight=getattr(self, "sight", None),
            models=getattr(self.brain, "providers", None),
        )
        try:
            result = offline_commands.run(cmd, ctx)
        except Exception as exc:
            log.warning("offline command failed: %s", exc)
            return False
        if not getattr(result, "handled", True):
            return False
        if self._stale(gen):
            return True
        if result.new_language is not None:
            self._apply_language(result.new_language)
        if result.pending is not None:
            self._enter_safety_lock(result.pending, result.reply, gen, english=True)
            return True
        reply = result.reply or ""
        reply_lang = getattr(result, "reply_language", None)
        if reply and reply_lang is None:  # English text: translate for SN/ND users when possible
            reply, voice_lang = self._localize(reply, LanguageMode.EN)
        else:
            voice_lang = reply_lang or self.reply_lang
        self._remember_turn(memory_text, reply)
        if reply:
            self._finish(reply, gen, language=voice_lang)
        else:
            self._set(status="Ready")
        return True

    def run_intent(self, intent: Intent, gen: int) -> None:
        if intent.kind == "language" and intent.language is not None:
            self._apply_language(intent.language)
            self._announce_language(intent.language, gen)
            return
        if intent.kind == "check_mail":
            self._set(status="Working · Gmail")
            reply = check_mail(self.desktop, self.reader, self.brain, self.reply_lang,
                               should_stop=lambda: self._stale(gen))
            if reply:
                self._finish(reply, gen)
            return
        if intent.kind == "open" and intent.target is not None:
            self._set(status=f"Working · opening {intent.target.label}")
            hwnd = open_target(intent.target, self.desktop, self.reader)
            ok = bool(hwnd)
            reply = (opened_reply(intent.target, self.reply_lang) if ok
                     else phrase(OPEN_FAILED, self.reply_lang, label=intent.target.label))
            self._finish(reply, gen, earcon="done" if ok else "error")
            if ok:
                self._maybe_listen_for_answer(reply, gen)  # it asked "what would you like to do?"

    def _apply_language(self, mode: LanguageMode) -> None:
        self._set(language_mode=mode)
        self._spoken = None  # a new pick: answer in it until the user speaks
        try:
            self.settings.update(language=mode.value)
        except Exception:
            pass

    def _switch_confirmation(self, mode: LanguageMode) -> str:
        if getattr(self, "english_voice_only", ENGLISH_VOICE_ONLY):
            if mode is LanguageMode.EN:
                return "Okay, you can speak English to me now."
            return f"Okay, you can speak {LANGUAGE_NAMES[mode]} to me now. I'll keep answering in English."
        return prompts.localized(prompts.SWITCH_CONFIRMATIONS, mode)

    def _announce_language(self, mode: LanguageMode, gen: int | None = None) -> None:
        text = self._switch_confirmation(mode)
        if gen is not None and self._stale(gen):
            return
        self._earcon("done")
        self._set(reply=text, status="Speaking")
        self._speak(text, mode, gen)
        self._set(status="Ready")

    def _enter_safety_lock(self, plan: ActionPlan, message: str, gen: int | None = None,
                           english: bool = False) -> None:
        """``english``: plan.reply came from the English brain and must be translated for SN/ND."""
        lang = self.reply_lang
        if lang is LanguageMode.EN and message:
            spoken = message  # executor's message names the exact element
        else:
            if english and lang is not LanguageMode.EN and plan.reply:
                plan = dataclasses.replace(plan, reply=self.bridge.from_english(plan.reply, lang) or "")
            element = None
            try:
                element = self.reader.get_element(plan.element_id) if plan.element_id is not None else None
            except Exception:
                pass
            target = element.name if element is not None else (plan.text_input or plan.action)
            spoken = prompts.safety_lock_prompt(lang, plan.reply, target)
        self._set(status="Safety Lock", pending_confirmation=plan, reply=spoken)
        try:
            self.voice.play_chime("warning")
        except Exception:
            pass
        self._speak(spoken, lang, gen)
        self._set(status="Safety Lock")

    def confirm_pending(self, gen: int | None = None) -> None:
        if self.state.pending_confirmation is None and getattr(self.executor, "pending", None) is None:
            return
        plan = self.state.pending_confirmation or getattr(self.executor, "pending", None)
        task, self._pending_task = getattr(self, "_pending_task", None), None
        offer, self._pending_offer = getattr(self, "_pending_offer", None), None
        result = self.executor.confirm_pending()
        self._set(pending_confirmation=None)
        if result.executed and task is not None and plan is not None and not plan.done:
            # Mid-task step (e.g. a click on the way to sending an email): keep going.
            english, brain_lang, steps = task
            from src.brain.online.agent_loop import describe_step

            line = f"{len(steps) + 1}. {describe_step(plan, None)} -> OK (confirmed by the user)"
            if plan.action == "mcp_call":
                line += f" RESULT: {result.message}"
            self._earcon("working")
            self._set(status="Thinking")
            self._run_agent(english, brain_lang, gen if gen is not None else self._gen, history=steps + [line])
            return
        if result.executed:
            self._settle_task(notes.DONE)
        elif not result.executed:
            self._settle_task(notes.FAILED, result.message)
        if result.executed and offer is not None:
            # Sent to an address that isn't saved yet: offer to remember it (the user's "yes" goes to
            # the brain, which sees this question in the conversation and sets "remember").
            name = offer.name or "this person"
            english_reply = f"Sent. Would you like me to remember {name}'s email, {offer.email}?"
            self._remember_turn("(confirmed sending the email)", english_reply)
            spoken, voice_lang = self._localize(english_reply, LanguageMode.EN)
            self._finish(spoken, gen, language=voice_lang)
            return
        if result.executed:
            reply = prompts.localized(prompts.CONFIRMED_REPLIES, self.reply_lang)
        else:
            reply = result.message or prompts.localized(prompts.UNCLEAR_REPLIES, self.reply_lang)
        self._finish(reply, gen, earcon="done" if result.executed else "error")
        self._after_task(gen if gen is not None else self._gen, reply)

    def cancel_pending(self, gen: int | None = None) -> None:
        self._pending_task = self._pending_offer = None
        self.executor.cancel_pending()
        self._set(pending_confirmation=None)
        self.notepad.cancel(self._task)  # the user said no: off the list, and the rest of a
        self._run_queue = []  # "X, then Y" request waits (it may depend on X); offered later
        reply = prompts.localized(prompts.CANCELLED_REPLIES, self.reply_lang)
        self._finish(reply, gen)
        self._after_task(gen if gen is not None else self._gen, reply)

    # ------------------------------------------------------------------ lifecycle
    def startup(self) -> None:
        def greet() -> None:
            if hasattr(self.voice, "warm_up"):
                self.voice.warm_up()
            try:
                self.voice.play_chime("startup")
            except Exception:
                pass
            if self.setup.needed:  # first run: the spoken setup instead of the greeting
                self.setup.start(self.reply_lang)
                return
            text = prompts.localized(READY_GREETING, self.reply_lang)
            self._set(reply=text)
            self._speak(text)
            self._recall_reminders()

        if self._pool is not None:  # the real app: follow the focus and the mouse (access modes)
            self.focus.start()
            self.mouse.start()
        modes = getattr(netstate, "MODES", None)
        if modes is not None:  # FULL / BASIC / MINIMAL transitions, announced once each
            modes.listeners.append(self._on_mode_change)
        if callable(getattr(self.brain, "can_spend", None)) and hasattr(netstate, "register_credit_check"):
            netstate.register_credit_check(self.brain.can_spend)  # out of credit -> back online by itself
        ping = getattr(netstate, "start_health_ping", None)
        if callable(ping):
            try:
                ping(lambda: getattr(self.brain, "openai", None))  # follows an account made later
            except Exception as exc:
                log.warning("health ping not started: %s", exc)

        preload = getattr(self.voice, "preload_offline_speech", None) or getattr(self.voice, "preload_offline_tts", None)
        prerender = getattr(self.voice, "prerender_phrases", None)

        def warm_speech() -> None:
            if callable(preload):  # on-PC EN/SN speech models ready before the first command
                preload()
            if callable(prerender):  # fixed replies play instantly instead of after synthesis
                try:
                    log.info("fixed replies ready: %s", prerender(self.common_phrases()))
                except Exception as exc:
                    log.debug("phrase prerender failed: %s", exc)

        if callable(preload) or callable(prerender):
            threading.Thread(target=warm_speech, name="offline-tts-preload", daemon=True).start()
        self._submit(greet)

    def common_phrases(self) -> list[tuple[str, LanguageMode]]:
        """Replies Inzwi says word for word (quick launch, Safety Lock answers, not-heard...):
        rendered once at startup so they cost no synthesis when spoken."""
        lang = self.reply_lang
        tables = [READY_GREETING, ERROR_REPLY, prompts.NOT_HEARD_REPLIES, prompts.VOICE_OFFLINE_REPLIES,
                  prompts.CONFIRMED_REPLIES, prompts.CANCELLED_REPLIES, prompts.UNCLEAR_REPLIES,
                  prompts.OFFLINE_REPLIES, prompts.BUSY_REPLIES]
        out = [(prompts.localized(t, lang), lang) for t in tables]
        for target in QUICK_TARGETS.values():
            out += [(opened_reply(target, lang), lang),
                    (phrase(OPEN_FAILED, lang, label=target.label), lang)]
        out += [(self._switch_confirmation(m), m) for m in LanguageMode]
        out += [(h, lang) for h in STILL_WORKING.get(lang, STILL_WORKING[LanguageMode.EN])]  # talker's waits
        return out

    def _on_mode_change(self, old: str, new: str) -> None:
        """netstate.MODES listener (any thread): badge now, spoken announcement on the worker."""
        try:
            if hasattr(self.hud, "set_mode"):
                self.hud.set_mode(new)
        except Exception:
            pass
        announce = getattr(offline_commands, "mode_announcement", None) if offline_commands else None
        if callable(announce):
            reason = "credit" if getattr(netstate.CAIMEX, "no_credit", False) else ""

            def say() -> None:
                try:
                    text = announce(new, self.reply_lang, reason) if reason else announce(new, self.reply_lang)
                except TypeError:
                    text = announce(new, self.reply_lang)
                # The turn that found the empty balance may have said this already.
                if text and text != self.last_spoken and self.state.status in ("Ready", "Speaking"):
                    self.last_spoken = text
                    self._set(reply=text)
                    self._speak(text)
            self._submit(say)

    def shutdown(self) -> None:
        for follower in (getattr(self, "focus", None), getattr(self, "mouse", None)):
            if follower is not None:
                follower.stop()
        if getattr(self, "mcp", None) is not None:
            self.mcp.stop()  # closes the MCP server processes
        try:
            self.talker.close()
        except Exception:
            pass
        try:
            if self._tracker_timer is not None:
                self._tracker_timer.stop()
            if hasattr(self.hud, "disable_global_hotkey"):
                self.hud.disable_global_hotkey()
            self.voice.stop_speaking()
        except Exception:
            pass
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)

    def _finish_background(self, english: str, brain_lang: LanguageMode, gen: int, outcome: AgentOutcome,
                           task: Task | None) -> None:
        """A task that carried on in the background is done: tick it off and say how it went, naming it
        (the user has talked about other things since)."""
        self._apply_memory_ops(getattr(outcome, "remember", []), getattr(outcome, "forget", []))
        if outcome.pending is not None:  # it needs a "confirm": ask now, like any Safety Lock
            self._settle_task(notes.WAITING, "Safety Lock", task=task)
            self._pending_task = (english, brain_lang, list(outcome.steps))
            self._enter_safety_lock(outcome.pending, outcome.pending_message, None,
                                    english=brain_lang is LanguageMode.EN)
            return
        ok = task_verified(outcome)
        self._settle_task(notes.DONE if ok else notes.FAILED, "" if ok else outcome.reply, task=task)
        self._remember_turn(english, outcome.reply, outcome.steps)
        label = (task.text if task is not None else english).rstrip(".")
        lead = f"About {label}: " if brain_lang is LanguageMode.EN else ""
        spoken, voice_lang = self._localize(lead + (outcome.reply or ("Done." if ok else "I couldn't finish it.")),
                                            brain_lang)
        log.info("[background] finished: %s", label)
        self._earcon("done" if outcome.succeeded else "error")
        self.last_spoken = spoken or self.last_spoken
        self._set(reply=spoken)
        self._speak(spoken, voice_lang)  # the talker waits for anything being said now: one voice

    @staticmethod
    def _voice_connections(brain: Any) -> dict:
        """Listening and speaking clients and models, as src/providers chose them."""
        providers = getattr(brain, "providers", None)
        if providers is None or not hasattr(brain, "client_task"):
            return {"openai_client": getattr(brain, "openai", None)}
        from src.providers import Task

        return {"openai_client": brain.client_task(Task.STT), "tts_client": brain.client_task(Task.TTS),
                "stt_model": providers.model(Task.STT), "tts_model": providers.model(Task.TTS),
                "tts_voice": providers.choice(Task.TTS).options.get("voice"),
                "tts_native_model": providers.choice(Task.TTS).options.get("native_model"),
                "stt_breaker": providers.breaker(Task.STT), "tts_breaker": providers.breaker(Task.TTS),
                "voice_pick": providers.offline_engine(Task.TTS)}

    def _apply_models(self) -> None:
        """The user changed models (by voice or in the settings), or a key arrived (an Inzwi account):
        hand speech and sight the new ones."""
        state = getattr(self, "state", None)
        if getattr(self.brain, "openai", None) is not None and state is not None and "AI credit" in (state.error_message or ""):
            self._set(error_message=None)
        connections = self._voice_connections(self.brain)
        if hasattr(self.voice, "set_connections") and "stt_model" in connections:
            self.voice.set_connections(**connections)
        sight = getattr(self, "sight", None)
        if sight is not None and hasattr(self.brain, "client_task"):
            from src.providers import Task
            from src.sight.online import OnlineSight

            providers = self.brain.providers
            sight.online = OnlineSight(self.brain.client_task(Task.VISION), providers.model(Task.VISION),
                                       breaker=providers.breaker(Task.VISION))

    def _make_sight(self) -> Any | None:
        """Inzwi's eyes: CAIMEx vision online, on-device offline; the screen and the camera as sources."""
        try:
            from src.sight import Sight
            from src.sight.images import camera_frames, from_camera
            from src.sight.offline import OfflineSight
            from src.sight.online import OnlineSight

            def screen() -> tuple[bytes, str] | None:
                if self.desktop is None or not hasattr(self.desktop, "screenshot"):
                    return None
                return self.desktop.screenshot(getattr(self.reader, "last_hwnd", None)), "image/png"

            providers = getattr(self.brain, "providers", None)
            if providers is not None and hasattr(self.brain, "client_task"):
                from src.providers import Task

                online = OnlineSight(self.brain.client_task(Task.VISION), providers.model(Task.VISION),
                                     breaker=providers.breaker(Task.VISION))
            else:
                client = getattr(self.brain, "openai", None)
                model = getattr(self.brain, "vision_model", None)
                online = OnlineSight(client, model) if model else OnlineSight(client)
            return Sight(online=online, offline=OfflineSight(), sources={"screen": screen, "camera": from_camera,
                                                                     "camera_frames": lambda: camera_frames(2)})
        except Exception as exc:
            log.warning("sight unavailable: %s", exc)
            return None

    @staticmethod
    def _start_mcp() -> Any | None:
        """MCP tool servers (mcp_servers.json) start in the background; INZWI_MCP=0 turns them off."""
        if os.getenv("INZWI_MCP", "1").strip() in ("0", "false", "off"):
            return None
        try:
            from src.actions.mcp_hub import McpHub

            return McpHub().start()
        except Exception as exc:
            log.warning("MCP tools unavailable: %s", exc)
            return None

    def quit(self) -> None:
        self._new_request()
        app = getattr(self.hud, "app", None)
        if app is not None:
            app.quit()

    def restart(self) -> None:
        """Start a fresh Inzwi process, then quit this one."""
        try:
            if getattr(sys, "frozen", False):  # installed Inzwi.exe
                subprocess.Popen([sys.executable], close_fds=True)
            else:
                subprocess.Popen([sys.executable, "-m", "src.main"], cwd=str(PROJECT_ROOT), close_fds=True)
        except Exception as exc:
            log.warning("restart failed: %s", exc)
            return
        self.quit()

    def _quit_on_signals(self) -> None:
        """Ctrl+C / SIGTERM in a terminal quit cleanly. Qt's event loop never returns to Python on
        its own, so without this Ctrl+C was ignored; Python runs the handler at the next Python
        callback, and the 250 ms foreground tracker guarantees one."""
        import signal

        for name in ("SIGINT", "SIGTERM", "SIGBREAK"):  # SIGBREAK: Ctrl+Break on Windows
            sig = getattr(signal, name, None)
            if sig is None:
                continue
            try:
                signal.signal(sig, lambda *_: self.quit())
            except (ValueError, OSError):  # not the main thread / unsupported here
                pass

    def run(self) -> int:
        self.hud.show()
        self.start_foreground_tracker()
        if hasattr(self.hud, "enable_global_hotkey"):
            self.hud.enable_global_hotkey()
        self.startup()
        self._quit_on_signals()
        try:
            return int(self.hud.app.exec())
        finally:
            self.shutdown()


def main() -> int:
    logging.basicConfig(
        level=os.getenv("INZWI_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # Qt 6 makes the process per-monitor DPI aware, so UIA rects are physical pixels and
    # the executor's overlay converts them with the screen's devicePixelRatio.
    try:
        return InzwiApp().run()
    except Exception:
        log.exception("Inzwi failed to start")
        return 1


if __name__ == "__main__":
    sys.exit(main())
