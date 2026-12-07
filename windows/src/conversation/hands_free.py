"""Hands-free answers: after Inzwi asks a question, the mic opens by itself so the user can just
answer. It keeps going while the user keeps answering; silence, a beep-sized clip or Inzwi
hearing its own voice ends it.

    hf = HandsFree()
    if hf.should_listen(spoken, enabled, can_listen):   # counts the answer
        wav = listen(max_seconds=FOLLOW_UP_SECONDS)       # after FOLLOW_UP_SETTLE_S
        if hf.is_answer(wav): ...                         # else: hf.reset()
    hf.ended(text, spoken, is_command)                    # nothing real heard, an echo, a stray word
"""

from __future__ import annotations

import difflib
import io
import os
import re
import wave
from typing import Callable

from src.conversation.replies import is_confirmation, is_decline

FOLLOW_UP_ENABLED = os.getenv("INZWI_FOLLOW_UP", "1").strip().lower() in ("1", "true", "yes", "on")
FOLLOW_UP_SECONDS = 5.0  # the mic stays open this long after a question
FOLLOW_UP_LIMIT = int(os.getenv("INZWI_FOLLOW_UP_LIMIT", "8"))  # safety net against a runaway loop
FOLLOW_UP_SETTLE_S = 0.7  # after the cue beep, so it has left the mic's 0.5 s pre-roll
MIN_ANSWER_SECONDS = 0.5  # shorter clips are clicks, beeps or echoes, not words
ECHO_SIMILARITY = 0.6  # a "reply" this close to what Inzwi just said is its own voice in the mic


def wav_seconds(wav: bytes) -> float:
    """Duration of a PCM WAV in seconds (0.0 if unreadable)."""
    try:
        with wave.open(io.BytesIO(wav)) as w:
            return w.getnframes() / float(w.getframerate() or 1)
    except Exception:
        return 0.0


def is_echo(heard: str, spoken: str) -> bool:
    """Did the mic just hear Inzwi itself? (speakers, no headset)."""
    h = re.sub(r"[^\w ]", "", (heard or "").lower()).strip()
    s = re.sub(r"[^\w ]", "", (spoken or "").lower()).strip()
    if len(h) < 8 or not s:
        return False
    if h in s:
        return True
    return difflib.SequenceMatcher(None, h, s).ratio() >= ECHO_SIMILARITY


def is_stray_word(heard: str, is_command: Callable[[str], bool] | None = None) -> bool:
    """A lone word that is not an answer: not yes / no, not a number, not a known command.

    Live (2026-12-06) the open mic picked up "Iwe." after a Shona reply (echo or room noise) and
    Inzwi answered it at length. A real hands-free answer is yes / no, a choice ("two"), a command
    ("stop"), or a sentence."""
    words = re.findall(r"[\w']+", heard or "")
    if len(words) != 1:
        return False
    word = words[0]
    if word.isdigit() or is_confirmation(word) or is_decline(word):
        return False
    if is_command is not None:
        try:
            if is_command(heard.strip()):
                return False
        except Exception:
            pass
    return True


class HandsFree:
    """Counts hands-free answers in a row and decides when to listen and when to stop."""

    def __init__(self, limit: int = FOLLOW_UP_LIMIT) -> None:
        self.limit = limit
        self.count = 0

    def reset(self) -> None:
        self.count = 0

    def should_listen(self, spoken: str, enabled: bool = True, can_listen: bool = True) -> bool:
        """Only after a question, while enabled, and at most ``limit`` answers in a row."""
        if not enabled or not can_listen or not (spoken or "").rstrip().endswith("?") or self.count >= self.limit:
            self.reset()
            return False
        self.count += 1
        return True

    def is_answer(self, wav: bytes | None) -> bool:
        """Long enough to be words. Otherwise the hands-free run ends."""
        ok = bool(wav) and wav_seconds(wav) >= MIN_ANSWER_SECONDS
        if not ok:
            self.reset()
        return ok

    def ended(self, heard: str, spoken: str, is_command: Callable[[str], bool] | None = None) -> str | None:
        """Why a hands-free answer ends the run ("nothing heard" / "echo" / "stray word"), or None to
        carry on. ``is_command(text)``: True for a command Inzwi knows (kept even as one word)."""
        if not (heard or "").strip():
            self.reset()
            return "nothing heard"
        if is_echo(heard, spoken):
            self.reset()
            return "echo"
        if is_stray_word(heard, is_command):
            self.reset()
            return "stray word"
        return None
