"""The messages between Python and Inzwi's window (src/appui/windows, C#): one JSON object per line.

Python -> window
    config        {"disclaimer"}                                   once, at start
    state         {"status", "transcript", "reply", "language", "tier", "tier_label", "error",
                   "lock": {"text"} | null}                        every HUDState change
    mode          {"mode": "full" | "basic" | "minimal"}           online / offline badge
    settings      {"mics": [...], "mic": str | null, "models": {...}}   answer to open_settings
    models_saved  {"message"}                                      answer to models_save
    account       {"available", "has_account", "source", "phone", "wallet", "amounts": [..],
                   "balance", "message", "busy"}                    the AI credit page
    minimise                          the panel shrinks into a dot in the corner (e.g. "hide Inzwi")
    restore                           the corner dot grows back into the panel
    show, quit

Window -> Python
    ready         {"hwnd"}            the window exists (its handle, so the screen reader skips it)
    text          {"text"}            typed command
    ptt           {"down": bool}      hold-to-talk pressed / released
    language      {"value": "en" | "sn" | "nd"}
    confirm, cancel                   Safety Lock answers
    open_settings                     App Settings opened (or Refresh): send "settings"
    mic           {"name": str | null}     null = system default
    quick         {"key": "gmail" | "chrome" | "settings"}
    models_save   {"change": {...}}   see providers.settings_view.apply_settings
    account       {"action": "open" | "create" | "topup" | "key" | "setup", "value": str}
                                      the AI credit page (phone number, dollars, or a pasted key)
    view          {"view": "mini" | "full"}   the window was minimised to the corner dot / opened again
                                      (by the user, by Python, or by a Safety Lock opening it)
    restart, quit

Pure functions, no Qt and no process: easy to test."""

from __future__ import annotations

import json
from typing import Any

from src.core.contracts import HUD_MODEL_LABELS, ActionPlan, HUDState


def lock_text(plan: ActionPlan) -> str:
    return plan.reply or plan.reason or f"This will {plan.action}."


def state_message(state: HUDState, lock: ActionPlan | None = None) -> dict[str, Any]:
    plan = lock if lock is not None else state.pending_confirmation
    tier = getattr(state.active_model_tier, "value", str(state.active_model_tier))
    return {
        "type": "state",
        "status": state.status or "Ready",
        "transcript": state.transcript or "",
        "reply": state.reply or "",
        "language": getattr(state.language_mode, "value", str(state.language_mode)),
        "tier": tier,
        "tier_label": HUD_MODEL_LABELS.get(state.active_model_tier, str(tier)),
        "error": state.error_message or "",
        "lock": {"text": lock_text(plan)} if plan is not None else None,
    }


def settings_message(mics: list[str], selected: str | None, models: dict | None) -> dict[str, Any]:
    msg: dict[str, Any] = {"type": "settings", "mics": list(mics), "mic": selected}
    if models is not None:
        msg["models"] = models
    return msg


def account_message(state: dict) -> dict[str, Any]:
    """The AI credit page: the account state (brain.account_desk.AccountDesk.state) plus a balance
    line and a message for the helper. The key itself is never sent."""
    msg: dict[str, Any] = {"type": "account"}
    for name in ("available", "has_account", "busy"):
        msg[name] = bool(state.get(name))
    for name in ("source", "phone", "wallet", "balance", "message"):
        msg[name] = str(state.get(name) or "")
    msg["amounts"] = [float(a) for a in state.get("amounts") or []]
    return msg


def view_message(minimised: bool) -> dict[str, Any]:
    """Python asks the window to go to the corner (True) or open the panel (False)."""
    return {"type": "minimise" if minimised else "restore"}


def encode(msg: dict[str, Any]) -> bytes:
    return (json.dumps(msg, ensure_ascii=False, default=str) + "\n").encode("utf-8")


def parse(line: bytes | str) -> dict[str, Any] | None:
    """One line from the window, or None if it isn't a message."""
    try:
        text = line.decode("utf-8") if isinstance(line, bytes) else line
        msg = json.loads(text)
    except (ValueError, UnicodeDecodeError):
        return None
    return msg if isinstance(msg, dict) and isinstance(msg.get("type"), str) else None
