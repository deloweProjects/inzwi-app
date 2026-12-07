"""Offline mode: per-service circuit breakers so a dead connection costs one failure, not one per call.

When a call fails with a *connection* error (DNS failure, unreachable host, refused connection) the
service is marked down for ``cooldown`` seconds and every caller skips it immediately, going straight to
its local fallback (offline reply, offline TTS). After the cooldown the next real call is allowed
through as a probe: success marks the service up again, another connection error re-arms the cooldown.

Timeouts and HTTP errors do NOT trip the breaker: the server was reachable, just slow or unhappy.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Callable

log = logging.getLogger("inzwi.net")

DEFAULT_COOLDOWN_S = float(os.getenv("INZWI_OFFLINE_COOLDOWN", "20"))

_CONNECTION_ERRORS = {
    "APIConnectionError",       # openai (CAIMEx chat / STT / TTS)
    "ConnectError",             # httpx / httpx2
    "ClientConnectorError",     # aiohttp (edge-tts)
    "ClientConnectorDNSError",
    "ClientConnectionError",
    "ServerDisconnectedError",
    "ConnectionError",
    "ConnectionRefusedError",
    "ConnectionResetError",
    "gaierror",
}


def is_connection_error(exc: BaseException | None) -> bool:
    """True if ``exc`` (or anything in its cause/context chain) means 'could not reach the host'."""
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        name = type(exc).__name__
        if "Timeout" in name:
            return False
        if name in _CONNECTION_ERRORS or any(c.__name__ in _CONNECTION_ERRORS for c in type(exc).__mro__):
            return True
        if isinstance(exc, OSError) and getattr(exc, "winerror", None) in (10051, 10065, 11001, 11004):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


class Breaker:
    def __init__(self, name: str, cooldown: float = DEFAULT_COOLDOWN_S,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.name = name
        self.cooldown = cooldown
        self._clock = clock
        self._down_until = 0.0
        self._was_down = False
        self.last_ok = float("-inf")  # clock() of the last successful call (mark_up)
        # Out of credit: reachable, but every answer costs money we don't have. Stays down until a
        # credit check (register_credit_check) says the key can spend again, not after a cooldown.
        self.no_credit = False
        self._lock = threading.Lock()
        self.listeners: list[Callable[[str, bool], None]] = []

    @property
    def is_down(self) -> bool:
        with self._lock:
            return self._clock() < self._down_until

    @property
    def offline(self) -> bool:
        """Marked down and not yet seen working again (stays True after the cooldown expires)."""
        with self._lock:
            return self._was_down

    @property
    def seconds_left(self) -> float:
        with self._lock:
            return max(0.0, self._down_until - self._clock())

    def mark_down(self, reason: object = "") -> None:
        with self._lock:
            first = not self._was_down
            self._down_until = self._clock() + self.cooldown
            self._was_down = True
        if first:
            log.warning("[net] %s unreachable (%s) - offline mode, retrying in %.0f s",
                        self.name, str(reason)[:120], self.cooldown)
            self._notify(False)

    def mark_no_credit(self, reason: object = "") -> None:
        """The provider is reachable but out of credit: offline mode until the credit comes back."""
        with self._lock:
            first = not self._was_down
            self.no_credit = True
            self._down_until = float("inf")
            self._was_down = True
        log.warning("[net] %s is out of credit (%s) - offline mode until it can spend again",
                    self.name, str(reason)[:120])
        if first:
            self._notify(False)

    def mark_up(self) -> None:
        with self._lock:
            self.last_ok = self._clock()
            was = self._was_down
            self._down_until = 0.0
            self._was_down = False
            self.no_credit = False
        if was:
            log.info("[net] %s reachable again - online mode", self.name)
            self._notify(True)

    def record_failure(self, exc: BaseException) -> bool:
        """Trip the breaker if ``exc`` is a connection error. Returns True if it was one."""
        if is_connection_error(exc):
            self.mark_down(f"{type(exc).__name__}: {exc}")
            return True
        return False

    def _notify(self, up: bool) -> None:
        for fn in list(self.listeners):
            try:
                fn(self.name, up)
            except Exception:
                pass


CAIMEX = Breaker("CAIMEx")
EDGE_TTS = Breaker("edge-tts")


def reset_all() -> None:
    for b in (CAIMEX, EDGE_TTS):
        b.mark_up()
        b.last_ok = float("-inf")  # nothing has actually succeeded yet
    if "MODES" in globals():
        MODES.reset()


# --------------------------------------------------------------------------- modes (plan §5.1)
FULL, BASIC, MINIMAL = "full", "basic", "minimal"
HEALTH_PING_S = float(os.getenv("INZWI_HEALTH_PING_S", "15"))


_LOCAL_SPEECH_PROVIDERS: list[Callable[[], bool]] = []


_credit_check: Callable[[], "bool | None"] | None = None


def register_credit_check(check: Callable[[], "bool | None"] | None) -> None:
    """The app registers how to ask whether the AI key can spend (providers.CreditCheck): True,
    False, or None when it can't tell. Used to leave out-of-credit mode by itself."""
    global _credit_check
    _credit_check = check


def register_local_speech(provider: Callable[[], bool]) -> None:
    """The speech module registers 'is a natural on-PC voice installed?' here at import time
    (core never imports speech: see docs/MODULES.md)."""
    if provider not in _LOCAL_SPEECH_PROVIDERS:
        _LOCAL_SPEECH_PROVIDERS.append(provider)


def _local_speech_available() -> bool:
    for provider in list(_LOCAL_SPEECH_PROVIDERS):
        try:
            if provider():
                return True
        except Exception:
            pass
    return False


class Modes:
    """FULL: CAIMEx reachable (agent, translation, live answers).
    BASIC: offline, local voices: deterministic commands + on-PC speech.
    MINIMAL: offline and no local voice models: commands + the Windows voice.

    ``listeners`` get ``(old, new)`` once per transition, from whichever thread noticed it."""

    def __init__(self, breaker: Breaker, local_speech: Callable[[], bool] = _local_speech_available) -> None:
        self.breaker = breaker
        self.local_speech = local_speech
        self.listeners: list[Callable[[str, str], None]] = []
        self._current = FULL
        self._lock = threading.Lock()
        self._local_cache: tuple[float, bool] | None = None
        breaker.listeners.append(lambda _name, _up: self.refresh())

    @property
    def current(self) -> str:
        return self._current

    def _has_local_speech(self) -> bool:
        now = time.monotonic()
        if self._local_cache is None or now - self._local_cache[0] > 60:
            try:
                ok = bool(self.local_speech())
            except Exception:
                ok = False
            self._local_cache = (now, ok)
        return self._local_cache[1]

    def compute(self) -> str:
        if not self.breaker.offline:
            return FULL
        return BASIC if self._has_local_speech() else MINIMAL

    def refresh(self) -> str:
        new = self.compute()
        with self._lock:
            old, self._current = self._current, new
        if old != new:
            log.info("[net] mode %s -> %s", old, new)
            for fn in list(self.listeners):
                try:
                    fn(old, new)
                except Exception as exc:
                    log.debug("mode listener failed: %s", exc)
        return new

    def reset(self) -> None:
        with self._lock:
            self._current = FULL
        self._local_cache = None


MODES = Modes(CAIMEX)


def ping_caimex(client: object, timeout: float = 4.0) -> bool:
    """One cheap request (list models). True if CAIMEx answered at all."""
    try:
        client.models.list(timeout=timeout)  # type: ignore[attr-defined]
        return True
    except Exception as exc:
        name = type(exc).__name__
        if is_connection_error(exc) or "Timeout" in name:
            return False
        return True  # reachable, just unhappy (401, 404...): the network is there


_ping_thread: threading.Thread | None = None
_ping_stop = threading.Event()


def check_once(client: object | None, interval: float = HEALTH_PING_S) -> str:
    """Ping CAIMEx, update its breaker and the mode. Returns the mode.
    Skipped while online if a real CAIMEx call succeeded within ``interval`` s: the per-key
    concurrency budget is shared with the agent, and we already know it is up."""
    if client is None:
        CAIMEX.mark_down("no API key")
    elif CAIMEX.no_credit:
        # Listing models is free, so a ping can't tell; only the credit check can bring us back.
        try:
            back = _credit_check() if _credit_check is not None else None
        except Exception:
            back = None
        if back is True:
            CAIMEX.mark_up()
    elif not CAIMEX.offline and CAIMEX._clock() - CAIMEX.last_ok < interval:
        pass
    elif ping_caimex(client):
        CAIMEX.mark_up()
    else:
        CAIMEX.mark_down("health ping failed")
    return MODES.refresh()


def start_health_ping(client: object | None, interval: float = HEALTH_PING_S) -> threading.Thread:
    """Background ping every ``interval`` s so the mode flips back to FULL without the user having to
    try something first (and to BASIC before they do). Idempotent; daemon thread.
    ``client`` may also be a function returning the current client (it changes when the user makes an
    Inzwi account or switches key while Inzwi runs)."""
    current = client if callable(client) and not hasattr(client, "models") else (lambda: client)
    global _ping_thread
    if _ping_thread is not None and _ping_thread.is_alive():
        return _ping_thread
    _ping_stop.clear()

    def loop() -> None:
        while not _ping_stop.is_set():
            try:
                check_once(current(), interval)
            except Exception as exc:  # pragma: no cover - never kill the thread
                log.debug("health ping failed: %s", exc)
            _ping_stop.wait(interval)

    _ping_thread = threading.Thread(target=loop, name="inzwi-health-ping", daemon=True)
    _ping_thread.start()
    return _ping_thread


def stop_health_ping() -> None:
    _ping_stop.set()
