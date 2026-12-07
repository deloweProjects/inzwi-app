"""Short spoken answers: yes / no to a question or to the Safety Lock (English, Shona, Ndebele)."""

from __future__ import annotations

import re

# Spoken answers to the Safety Lock question. Anything else cancels.
CONFIRM_RE = re.compile(
    r"^\s*(?:yes|yeah|yep|confirm(?:ed)?|proceed|go ahead|do it|ok(?:ay)?|sure|"
    r"hongu|ehe|ehoyi|ndizvo|yebo|ye|kulungile)\b",
    re.IGNORECASE,
)
DECLINE_RE = re.compile(
    r"^\s*(?:no|nope|not now|later|maybe later|leave it|skip(?: it)?|don'?t|cancel|kwete|aiwa|hatshi|cha)\b",
    re.IGNORECASE,
)


def is_confirmation(text: str) -> bool:
    return bool(CONFIRM_RE.match(text or ""))


def is_decline(text: str) -> bool:
    return bool(DECLINE_RE.match(text or ""))
