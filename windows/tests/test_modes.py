"""FULL / BASIC / MINIMAL modes, the CAIMEx health ping and the HUD badge (plan §5.1, C1)."""

from __future__ import annotations

import os
import threading
import time
from unittest.mock import MagicMock

import pytest

from src.core import netstate
from src.core.netstate import BASIC, FULL, MINIMAL, Breaker, Modes


def conn_error() -> Exception:
    class APIConnectionError(Exception):
        pass

    return APIConnectionError("no route to host")


def test_mode_follows_the_breaker_and_announces_each_transition_once() -> None:
    b = Breaker("x", cooldown=0.05)
    m = Modes(b, local_speech=lambda: True)
    seen: list = []
    m.listeners.append(lambda old, new: seen.append((old, new)))
    b.mark_down("x")
    b.mark_down("again")  # still down: no second announcement
    assert m.current == BASIC
    time.sleep(0.06)  # cooldown over, but nothing has worked yet: still offline
    assert m.refresh() == BASIC and seen == [(FULL, BASIC)]
    b.mark_up()
    assert m.current == FULL and seen == [(FULL, BASIC), (BASIC, FULL)]


def test_minimal_when_no_local_voice_is_installed() -> None:
    b = Breaker("x")
    m = Modes(b, local_speech=lambda: False)
    b.mark_down("x")
    assert m.current == MINIMAL


def test_a_broken_listener_never_breaks_the_others() -> None:
    b = Breaker("x")
    m = Modes(b, local_speech=lambda: True)
    seen: list = []
    m.listeners += [lambda o, n: 1 / 0, lambda o, n: seen.append(n)]
    b.mark_down("x")
    assert seen == [BASIC]


def test_ping_classifies_errors() -> None:
    ok = MagicMock()
    assert netstate.ping_caimex(ok) and ok.models.list.call_args.kwargs["timeout"] == 4.0
    down = MagicMock()
    down.models.list.side_effect = conn_error()
    assert not netstate.ping_caimex(down)

    class APITimeoutError(Exception):
        pass

    down.models.list.side_effect = APITimeoutError("slow")
    assert not netstate.ping_caimex(down)

    class AuthenticationError(Exception):
        pass

    down.models.list.side_effect = AuthenticationError("401")
    assert netstate.ping_caimex(down)  # the network is there


def test_check_once_drives_the_global_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(netstate.MODES, "local_speech", lambda: True)
    client = MagicMock()
    client.models.list.side_effect = conn_error()
    assert netstate.check_once(client) == BASIC and netstate.CAIMEX.is_down
    client.models.list.side_effect = None
    assert netstate.check_once(client) == FULL and not netstate.CAIMEX.is_down
    assert netstate.check_once(None) == BASIC  # no API key: offline


def test_health_ping_thread_runs_and_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(netstate.MODES, "local_speech", lambda: True)
    calls = threading.Event()
    client = MagicMock()
    client.models.list.side_effect = lambda timeout: calls.set()
    th = netstate.start_health_ping(client, interval=0.05)
    try:
        assert calls.wait(2) and netstate.start_health_ping(client) is th  # idempotent
    finally:
        netstate.stop_health_ping()
        th.join(2)
    assert not th.is_alive()


def test_hud_badge_is_thread_safe() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QCoreApplication

    from src.ui.hud import InzwiHUD

    hud = InzwiHUD()
    assert hud.mode_badge.isHidden()
    hud.set_mode(BASIC)
    assert hud.mode_badge.text() == "OFFLINE · basic" and not hud.mode_badge.isHidden()
    threading.Thread(target=hud.set_mode, args=(MINIMAL,)).start()
    deadline = time.monotonic() + 2
    while hud.mode != MINIMAL and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)
    assert hud.mode_badge.text() == "OFFLINE · minimal"
    assert "Windows voice" in hud.mode_badge.accessibleName()
    hud.set_mode(FULL)
    assert hud.mode_badge.isHidden()


def test_ping_is_skipped_right_after_a_successful_call(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(netstate.MODES, "local_speech", lambda: True)
    clock = [100.0]
    monkeypatch.setattr(netstate.CAIMEX, "_clock", lambda: clock[0])
    client = MagicMock()
    netstate.CAIMEX.mark_up()  # e.g. a chat call just succeeded
    assert netstate.check_once(client, interval=15) == FULL and client.models.list.call_count == 0
    clock[0] += 16  # quiet for longer than the interval: ping again
    netstate.check_once(client, interval=15)
    assert client.models.list.call_count == 1
    client.models.list.side_effect = conn_error()
    clock[0] += 16
    netstate.check_once(client, interval=15)  # goes offline
    assert netstate.MODES.current == BASIC
    client.models.list.side_effect = None
    netstate.check_once(client, interval=15)  # offline: always pinged, however recent the last success
    assert client.models.list.call_count == 3 and netstate.MODES.current == FULL
