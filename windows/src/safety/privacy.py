"""Privacy: private fields (passwords, PINs, card numbers, one-time codes).

Inzwi never types into them, never reads their contents out, and never sends them to a model."""

from __future__ import annotations

import re

from src.core.contracts import REDACTED_PLACEHOLDER, SENSITIVE_KEYWORDS, UIElement

# Short keywords must start a word so "Shopping"/"Spinner" are not flagged as "pin"; long ones
# match anywhere (e.g. "txtPassword", "client_secret").
_SHORT_KEYWORDS = {"pin", "otp", "cvv", "cvc"}
# Common UI words that are only sensitive on their own ("Card", not "Cards"/"Discard").
_WHOLE_WORD_KEYWORDS = {"card"}
_EXTRA_PATTERNS = (
    r"pass\s*code",
    r"card\s*(number|no\b|num)",
    r"credit\s*card",
    r"security\s*code",
)
REFUSE_TYPING = "For your safety I won't type into a password field. Please type it yourself."


def _build_sensitive_regex() -> re.Pattern[str]:
    parts: list[str] = []
    for kw in set(SENSITIVE_KEYWORDS) | _SHORT_KEYWORDS:
        if kw.lower() in _WHOLE_WORD_KEYWORDS:
            parts.append(rf"(?<![a-z]){re.escape(kw.lower())}(?![a-z])")
            continue
        k = re.escape(kw.lower())
        parts.append(rf"(?<![a-z]){k}" if kw.lower() in _SHORT_KEYWORDS else k)
    parts.extend(_EXTRA_PATTERNS)
    return re.compile("|".join(parts))


SENSITIVE_RE = _build_sensitive_regex()


def split_camel(text: str) -> str:
    """'txtPinCode' -> 'txt Pin Code' so word-start matching works on automation ids."""
    return re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text or "")


def is_sensitive_field(name: str, automation_id: str = "", is_password: bool = False) -> bool:
    if is_password:
        return True
    haystack = f"{split_camel(name or '')} {split_camel(automation_id or '')}".lower()
    return bool(SENSITIVE_RE.search(haystack))


def redacted_name(name: str, automation_id: str = "") -> str:
    """Never echo the raw name (it may hold the value). Emit only the matched keyword
    ("Password field: [REDACTED...]") so the model can still target the field."""
    for source in (name, automation_id):
        match = SENSITIVE_RE.search(split_camel(source or "").lower())
        if match:
            word = " ".join(match.group(0).split())
            keyword = word.upper() if len(match.group(0)) <= 3 else word.capitalize()
            return f"{keyword} field: {REDACTED_PLACEHOLDER}"
    return REDACTED_PLACEHOLDER


def typing_refusal(element: UIElement | None) -> str | None:
    """The reason Inzwi refuses to type into this element, or None when typing is fine."""
    return REFUSE_TYPING if element is not None and element.is_sensitive else None
