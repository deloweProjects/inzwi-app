"""Which models to skip for now, so a request doesn't wait on a model that can't answer.

Two kinds of failure are worth remembering (live logs, 2026-12-06):

* **Refused by the plan**: HTTP 400 "... not in this workspace's model access tier (Everyday)".
  It won't change during the session, so the model is skipped until Inzwi restarts.
* **Down for a while**: HTTP 503 "... temporarily unavailable ... Retry in 742 s". The model is
  skipped until that time has passed.

    health = ModelHealth()
    health.note_failure("gpt-6.1-terra", exc)   # after a failed call
    health.is_skipped("gpt-6.1-terra")          # True: leave it out of the next attempts
"""

from __future__ import annotations

import logging
import re
import time
from typing import Callable

log = logging.getLogger("inzwi.caimex.health")

# Phrases CAIMEx uses when the workspace's plan does not include a model.
_REFUSED_RE = re.compile(
    r"model access tier|not in this workspace|not available (?:on|in) (?:your|this) (?:plan|tier|workspace)"
    r"|not allowed for this (?:plan|workspace)|upgrade your plan",
    re.IGNORECASE,
)
_RETRY_RE = re.compile(r"retry (?:in|after)\s*(\d+(?:\.\d+)?)\s*(?:s\b|sec|seconds?)", re.IGNORECASE)
DEFAULT_DOWN_S = 60.0  # a 503 that says "temporarily unavailable" without a time
MAX_DOWN_S = 3600.0


def _status(exc: BaseException) -> int:
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    try:
        return int(status or 0)
    except (TypeError, ValueError):
        return 0


class ModelHealth:
    """Per-session memory of models that are refused by the plan or down for a while."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self.refused: set[str] = set()
        self._down_until: dict[str, float] = {}

    def note_failure(self, model: str, exc: BaseException) -> str | None:
        """Remember why ``model`` failed, if it is worth skipping. Returns "refused" / "down" / None."""
        if not model:
            return None
        text = str(exc)
        status = _status(exc)
        if status in (400, 403, 404) and _REFUSED_RE.search(text):
            if model not in self.refused:
                log.warning("[models] %s is not in this plan: skipping it for this session", model)
            self.refused.add(model)
            return "refused"
        if status == 503 or "temporarily unavailable" in text.lower():
            m = _RETRY_RE.search(text)
            if m is None and status != 503:
                return None
            wait = min(float(m.group(1)), MAX_DOWN_S) if m else DEFAULT_DOWN_S
            self._down_until[model] = self._clock() + wait
            log.warning("[models] %s is down: skipping it for %.0f s", model, wait)
            return "down"
        return None

    def is_skipped(self, model: str) -> bool:
        if model in self.refused:
            return True
        until = self._down_until.get(model)
        if until is None:
            return False
        if self._clock() >= until:
            del self._down_until[model]
            return False
        return True

    def usable(self, models: list[str]) -> list[str]:
        """``models`` without the skipped ones (order kept)."""
        return [m for m in models if not self.is_skipped(m)]
