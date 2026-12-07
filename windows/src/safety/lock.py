"""What the Safety Lock says when it holds an action."""

from __future__ import annotations

ASK = "Say Confirm to proceed, or Cancel to stop."


def hold_message(what: str) -> str:
    """'Safety Lock: this will click on 'Send'. Say Confirm to proceed, or Cancel to stop.'"""
    return f"Safety Lock: this will {what}. {ASK}"
