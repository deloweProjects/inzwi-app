"""Is the AI out of credit? Tell a real empty balance from a busy moment, so Inzwi can switch to
offline mode and keep helping instead of going silent.

The problem: CAIMEx answers HTTP 402 "Budget limit reached (too many concurrent requests)" both when
the workspace has no money left AND when too many requests run at once. Waiting fixes the second,
never the first. So a 402 alone proves nothing.

The clever part: CAIMEx has a free endpoint, ``GET /v1/key``, that reports the key's spending state
(``can_spend``, ``workspace_budget_reached``, ``remaining``, ``limit_remaining``). It costs no credit
to ask. On a suspicious error we ask it once:

  * it says the money is gone        -> out of credit: switch to offline
  * it says the key can still spend  -> just busy: retry or try another model
  * it can't be reached / says nothing -> fall back to the error's own words (other providers:
    OpenAI "insufficient_quota", OpenRouter / Anthropic "credit balance is too low"...)

    checker = CreditCheck()
    if checker.out_of_credit(exc, client):   # after a failed call
        ...switch to offline...
    checker.can_spend(client)                # later, before going back online: True / False / None

Never raises. The answer is cached for a few seconds so a burst of failures asks only once.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any, Callable

log = logging.getLogger("inzwi.providers.credit")

# Words providers use when the money (not the load) is the problem.
_NO_CREDIT_RE = re.compile(
    r"insufficient[_ ](?:quota|credits?|balance|funds)|credit balance is too low|out of credits?"
    r"|no (?:remaining )?credits?|exceeded your current quota|billing (?:hard )?limit|payment required"
    r"|workspace budget|top ?up|balance is (?:too low|insufficient|exhausted)",
    re.IGNORECASE,
)
# Words that make a 402 / 429 ambiguous: it could be money or load.
_AMBIGUOUS_RE = re.compile(r"budget|quota|limit reached|concurrent", re.IGNORECASE)
CACHE_S = 20.0


def status_of(exc: BaseException | None) -> int | None:
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    try:
        return int(status) if status is not None else None
    except (TypeError, ValueError):
        return None


def says_no_credit(exc: BaseException | None) -> bool:
    """The error's own words say the money ran out (no network call)."""
    if exc is None:
        return False
    text = f"{exc} {getattr(exc, 'code', '') or ''} {getattr(exc, 'body', '') or ''}"
    return bool(_NO_CREDIT_RE.search(text))


def is_suspicious(exc: BaseException | None) -> bool:
    """Worth asking the provider: a 402, or a budget / quota / limit message."""
    if exc is None:
        return False
    return status_of(exc) == 402 or says_no_credit(exc) or (
        status_of(exc) == 429 and bool(_AMBIGUOUS_RE.search(str(exc))))


def read_key_state(data: Any) -> bool | None:
    """CAIMEx /v1/key JSON -> True (can spend), False (out of credit), None (can't tell)."""
    if not isinstance(data, dict):
        return None
    key = data.get("data") if isinstance(data.get("data"), dict) else {}
    if data.get("workspace_budget_reached") is True or data.get("can_spend") is False:
        return False
    for value in (data.get("remaining"), key.get("limit_remaining")):
        try:
            if value is not None and float(value) <= 0:
                return False
        except (TypeError, ValueError):
            pass
    if data.get("can_spend") is True:
        return True
    return None


def _default_fetch(client: Any, timeout: float = 4.0) -> Any:
    """GET {base_url}/key with the client's own key. The key is never logged."""
    try:
        import httpx2 as httpx  # the HTTP library the openai client already uses
    except ImportError:  # pragma: no cover - older SDKs use httpx
        import httpx  # type: ignore[no-redef]

    base = str(getattr(client, "base_url", "") or "").rstrip("/")
    key = getattr(client, "api_key", None)
    if not base or not key:
        return None
    resp = httpx.get(f"{base}/key", headers={"Authorization": f"Bearer {key}"}, timeout=timeout)
    if resp.status_code != 200:
        return None
    return resp.json()


class CreditCheck:
    def __init__(self, fetch: Callable[[Any], Any] | None = None, clock: Callable[[], float] = time.monotonic,
                 cache_s: float = CACHE_S) -> None:
        self._fetch = fetch or _default_fetch
        self._clock = clock
        self._cache_s = cache_s
        self._cached: tuple[float, bool | None] | None = None
        self._lock = threading.Lock()

    def can_spend(self, client: Any, fresh: bool = False) -> bool | None:
        """True / False from the provider's key endpoint; None if it can't tell (or isn't CAIMEx)."""
        with self._lock:
            if not fresh and self._cached and self._clock() - self._cached[0] < self._cache_s:
                return self._cached[1]
        try:
            state = read_key_state(self._fetch(client))
        except Exception as exc:
            log.debug("credit check failed: %s", type(exc).__name__)
            state = None
        with self._lock:
            self._cached = (self._clock(), state)
        return state

    def out_of_credit(self, exc: BaseException | None, client: Any) -> bool:
        """After a failed call: True only if the money is really gone."""
        if not is_suspicious(exc):
            return False
        state = self.can_spend(client)
        if state is not None:
            if state is False:
                log.warning("[credit] the AI provider reports no credit left")
            return state is False
        return says_no_credit(exc)  # the endpoint couldn't tell: trust explicit words only
