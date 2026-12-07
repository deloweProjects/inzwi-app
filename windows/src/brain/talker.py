"""The brain's talking part: the one voice the user hears, running beside the acting part.

Inzwi is for blind users: for them Inzwi IS the interface. The acting part does the work quietly
(no step-by-step commentary); the talking part says the result like a person would ("I've opened
Chrome. What would you like to do on it?"). If the work goes quiet for long, it says so once in a
while ("Still working on it.") so the user never wonders whether anything is happening.

  acting part  (worker thread)  AgentLoop: observe -> plan -> click / type / open -> verify
  talking part (this thread)    speaks the replies, plus the long-wait lines

Everything Inzwi says goes through here, so two voices never talk over each other:
- ``say()``     queue a line, return at once
- ``speak()``   speak now and wait (the final answer); waits for anything queued first
- ``cancel()``  barge-in: drop the queue; the caller also cuts the audio (voice.stop_speaking)

``sync=True`` (tests, run_sync apps) speaks inline on the caller's thread with no heartbeat.
"""

from __future__ import annotations

import logging
import os
import queue
import threading
import time
from typing import Any, Callable

from src.core.contracts import LanguageMode
from src.language.waiting import STILL_WORKING, still_working

log = logging.getLogger("inzwi.talker")

HEARTBEAT_S = float(os.getenv("INZWI_HEARTBEAT_S", "4.5"))  # silence while working before a progress line
MAX_HEARTBEATS = 3  # per turn: after that the earcons carry it, rather than nagging
DRAIN_TIMEOUT_S = 12.0

HEARTBEATS = STILL_WORKING[LanguageMode.EN]  # the lines, per language, live in language/waiting.py


class Talker:
    def __init__(self, voice: Any, language: Callable[[], LanguageMode] = lambda: LanguageMode.EN, *,
                 sync: bool = False, heartbeat_s: float = HEARTBEAT_S) -> None:
        self.voice = voice
        self.language = language
        self.sync = sync
        self.heartbeat_s = heartbeat_s
        self._q: queue.Queue = queue.Queue()
        self._speech = threading.RLock()  # held while audio plays: one voice at a time
        self._gen = 0
        self._said: list[str] = []
        self._pending = 0  # lines queued or being spoken
        self._count_lock = threading.Lock()
        self._working = False
        self._task = ""
        self._last_sound = time.monotonic()
        self._heartbeats = 0
        self._closed = False
        self._thread: threading.Thread | None = None
        if not sync:
            self._thread = threading.Thread(target=self._run, name="inzwi-talker", daemon=True)
            self._thread.start()

    # ----------------------------------------------------------------- turn control
    def begin_turn(self) -> None:
        """A new request: forget what was said, reset the heartbeat budget."""
        self._said = []
        self._heartbeats = 0
        self._last_sound = time.monotonic()

    def working(self, on: bool, task: str = "") -> None:
        """The acting part is (no longer) busy: heartbeats only play while it is."""
        self._working = on
        self._task = task if on else ""
        if on:
            self._last_sound = time.monotonic()

    def cancel(self) -> None:
        """Barge-in: queued lines are dropped and the heartbeat stops."""
        self._gen += 1
        self._working = False
        while True:
            try:
                item = self._q.get_nowait()
            except queue.Empty:
                break
            if item is not None:
                with self._count_lock:
                    self._pending = max(0, self._pending - 1)

    def close(self) -> None:
        self._closed = True
        self.cancel()
        self._q.put(None)

    # ----------------------------------------------------------------- speaking
    def say(self, text: str, language: LanguageMode | None = None) -> None:
        """Queue a narration line (non-blocking). Repeats of the previous line are skipped."""
        text = (text or "").strip()
        if not text or (self._said and self._said[-1] == text):
            return
        self._said.append(text)
        if self.sync:
            self._speak_now(text, language)
            return
        with self._count_lock:
            self._pending += 1
        self._q.put((self._gen, text, language))

    def speak(self, text: str, language: LanguageMode | None = None) -> None:
        """Speak and wait (final answers). Narration still queued plays first."""
        text = (text or "").strip()
        if not text:
            return
        self._working = False
        self.drain()
        self._said.append(text)
        self._speak_now(text, language)

    def was_said(self, text: str) -> bool:
        """True if this exact line was already narrated this turn (don't say it twice)."""
        return bool(text) and text.strip() in self._said

    @property
    def said(self) -> list[str]:
        """Lines spoken (or queued) this turn, oldest first."""
        return list(self._said)

    def drain(self, timeout: float = DRAIN_TIMEOUT_S) -> None:
        """Wait until queued narration has been spoken (or dropped by a barge-in)."""
        if self.sync or threading.current_thread() is self._thread:
            return
        end = time.monotonic() + timeout
        while self._pending > 0 and time.monotonic() < end:
            time.sleep(0.02)

    @property
    def idle(self) -> bool:
        return self._pending <= 0

    def _speak_now(self, text: str, language: LanguageMode | None) -> None:
        with self._speech:
            try:
                self.voice.speak(text, language or self.language())
            except Exception as exc:
                log.warning("talker speak failed: %s", exc)
            finally:
                self._last_sound = time.monotonic()

    # ----------------------------------------------------------------- thread
    def _run(self) -> None:
        while not self._closed:
            try:
                item = self._q.get(timeout=0.2)
            except queue.Empty:
                self._maybe_heartbeat()
                continue
            if item is None:
                break
            gen, text, language = item
            try:
                if gen == self._gen:
                    self._speak_now(text, language)
            finally:
                with self._count_lock:
                    self._pending = max(0, self._pending - 1)

    def _maybe_heartbeat(self) -> None:
        if (not self._working or self._heartbeats >= MAX_HEARTBEATS
                or time.monotonic() - self._last_sound < self.heartbeat_s
                or getattr(self.voice, "speaking", False)):
            return
        self._heartbeats += 1
        gen = self._gen
        # In the user's language: an English "Still working on it" to a Shona speaker was one of
        # the English lines they heard.
        line = still_working(self.language(), self._heartbeats, self._task)
        if gen == self._gen and self._working:
            log.info("[talker] heartbeat: %s", line)
            self._speak_now(line, None)
