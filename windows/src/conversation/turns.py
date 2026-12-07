"""One turn: did the task really get done, and how long each stage took."""

from __future__ import annotations

import time
from typing import Any, Callable


def task_verified(outcome: Any) -> bool:
    """Did the task really get done? The agent must not have given up, and its last action must
    not have failed (a brain that ends with "I couldn't find it" still "succeeds" as a turn)."""
    if not getattr(outcome, "succeeded", True):
        return False
    steps = getattr(outcome, "steps", None) or []
    return not (steps and "-> FAILED" in steps[-1])


class TurnTimer:
    """Per-turn latency: ``start()``, ``mark("stt")`` after each stage, ``line(first_sound)`` at the end
    -> 'stt 0.92s · brain 1.10s · first sound 0.30s | to first sound 2.32s'."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self.t0: float | None = None
        self.last = 0.0
        self.marks: list[str] = []

    def start(self) -> None:
        self.t0 = self.last = self._clock()
        self.marks = []

    def mark(self, stage: str) -> None:
        if self.t0 is None:
            self.start()
        now = self._clock()
        self.marks.append(f"{stage} {now - self.last:.2f}s")
        self.last = now

    def line(self, first_sound: float | None = None) -> str | None:
        """The finished turn's log line (None if no turn is running). Ends the turn."""
        if self.t0 is None:
            return None
        parts = list(self.marks)
        if isinstance(first_sound, (int, float)):
            parts.append(f"first sound {first_sound:.2f}s")
            total = self.last - self.t0 + first_sound
        else:
            total = self._clock() - self.t0
        self.t0 = None
        return f"{' · '.join(parts) or '-'} | to first sound {total:.2f}s"
