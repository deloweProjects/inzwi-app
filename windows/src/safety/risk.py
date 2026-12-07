"""Risk: does an action need the user's "Confirm" first? (The Safety Lock.)

The model may raise risk; these deterministic checks can only raise it further, never lower it."""

from __future__ import annotations

import re
from typing import Any, Callable

from src.core.contracts import HIGH_RISK_KEYWORDS, ActionPlan, RiskLevel, UIElement

EXTRA_RISK_PHRASES: tuple[str, ...] = (
    "confirm purchase", "confirm payment", "purchase", "checkout", "check out", "buy now",
    "place order", "transfer", "sign out", "log out", "restart", "close without saving",
    "publish", "post it", "deregister", "unenroll", "withdraw",
    # Shona
    "tumira", "bvisa", "bhadhara", "dzima", "kubhadhara",
    # Ndebele / isiZulu
    "thumela", "susa", "khokha", "cima", "bhadala",
)


def is_high_risk_text(*texts: str | None) -> bool:
    """True if any text contains a Safety Lock keyword (contracts.HIGH_RISK_KEYWORDS + extras)."""
    blob = " ".join(t for t in texts if t).lower()
    if not blob:
        return False
    for kw in HIGH_RISK_KEYWORDS:
        # word-start match so "pay" hits "payment" but not "display"
        if re.search(rf"\b{re.escape(kw)}", blob):
            return True
    return any(re.search(rf"\b{re.escape(p)}", blob) for p in EXTRA_RISK_PHRASES)


def risk_is_high(risk: Any) -> bool:
    if isinstance(risk, RiskLevel):
        return risk == RiskLevel.HIGH
    return str(risk).strip().lower() == RiskLevel.HIGH.value


def element_is_risky(element: UIElement | None) -> bool:
    """The target element's own name says it is irreversible ("Send", "Delete", "Pay now")."""
    if element is None:
        return False
    name = (element.name or "").lower()
    return any(kw in name for kw in HIGH_RISK_KEYWORDS)


def needs_confirmation(plan: ActionPlan, element: UIElement | None,
                       tool_is_read_only: Callable[[str], bool] | None = None) -> bool:
    """The Safety Lock decision: hold this plan until the user says Confirm?

    High when the plan says so, when an MCP tool is not known to be read-only, or when the
    target element's name is a risky word."""
    if risk_is_high(plan.risk):
        return True
    if (plan.action or "").strip().lower() == "mcp_call":
        name = (plan.tool or {}).get("name", "")
        return not (tool_is_read_only is not None and tool_is_read_only(name))
    return element_is_risky(element)
