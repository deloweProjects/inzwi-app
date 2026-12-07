"""Instant intents that skip the LLM planner: language switches, quick launch, "any new mail?".

`match_intent(text)` is deterministic and cheap. Compound requests ("Open Chrome, go to google.com
and search ...") deliberately do NOT match quick launch (fullmatch only) and go to the agent loop.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

from src.core import prompts
from src.core.contracts import LanguageMode
from src.language.quick_intents import NO_MAIL, OPEN_FAILED, OPENING, SIGN_IN, UNREAD_COUNT, WHAT_NEXT  # noqa: F401

log = logging.getLogger("inzwi.intents")

GMAIL_URL = "https://mail.google.com/mail/u/0/#inbox"


@dataclass(frozen=True)
class QuickTarget:
    key: str
    label: str
    app: str | None = None  # desktop.launch_or_focus key
    url: str | None = None  # desktop.open_url


QUICK_TARGETS: dict[str, QuickTarget] = {
    t.key: t
    for t in (
        QuickTarget("chrome", "Google Chrome", app="chrome"),
        QuickTarget("gmail", "Gmail", url=GMAIL_URL),
        QuickTarget("youtube", "YouTube", url="https://www.youtube.com"),
        QuickTarget("whatsapp", "WhatsApp Web", url="https://web.whatsapp.com"),
        QuickTarget("settings", "Windows Settings", app="settings"),
    )
}

_TARGET_WORDS: dict[str, str] = {
    r"(?:google\s+)?chrome|(?:the\s+)?browser": "chrome",
    r"g\s?mail|(?:my\s+)?(?:e-?mail|inbox)": "gmail",
    r"you\s?tube": "youtube",
    r"whats\s?app(?:\s+web)?": "whatsapp",
    r"(?:windows\s+)?settings": "settings",
}
_OPEN_VERBS = r"open|launch|start|go\s+to|show(?:\s+me)?|bring\s+up|vhura|vula"
_POLITE = r"(?:please|now|for\s+me|ndapota|ngicela)"

_MAIL_PATTERNS = (
    r"\b(?:any|new|unread)\b.{0,20}\b(?:e-?mails?|mails?|gmail|messages?\s+in\s+(?:my\s+)?inbox)\b",
    r"\b(?:check|read|what(?:'s| is) in)\b.{0,12}\b(?:my\s+)?(?:e-?mails?|mail|gmail|inbox)\b",
    r"\bdo\s+i\s+have\b.{0,15}\b(?:e-?mails?|mail)\b",
    r"\b(?:tarisa|verenga)\b.{0,12}\b(?:e-?mail|gmail|mail|ma-?email)\b",       # Shona
    r"\b(?:hlola|funda)\b.{0,12}\b(?:i-?e-?mail|gmail|imeyili|mail)\b",          # Ndebele
)


@dataclass(frozen=True)
class Intent:
    kind: str  # "language" | "open" | "check_mail"
    language: LanguageMode | None = None
    target: QuickTarget | None = None


def _clean(text: str) -> str:
    t = re.sub(r"[^\w\s'-]", " ", (text or "").lower())
    return re.sub(r"\s+", " ", t).strip()


def match_intent(text: str) -> Intent | None:
    t = _clean(text)
    if not t:
        return None
    lang = prompts.detect_language_switch(text)
    if lang is not None:
        return Intent("language", language=lang)
    if any(re.search(p, t) for p in _MAIL_PATTERNS) and not re.search(r"\b(?:send|write|compose|reply)\b", t):
        return Intent("check_mail")
    for words, key in _TARGET_WORDS.items():
        pattern = rf"(?:{_POLITE}\s+)?(?:{_OPEN_VERBS})\s+(?:up\s+)?(?:the\s+)?(?:{words})(?:\s+{_POLITE})?"
        if re.fullmatch(pattern, t):
            return Intent("open", target=QUICK_TARGETS[key])
    return None


# ---------------------------------------------------------------------- spoken phrases
# OPENING / WHAT_NEXT and the mail replies: src/language/quick_intents.py.

def opened_reply(target: QuickTarget, language: LanguageMode) -> str:
    """'I've opened Google Chrome. What would you like to do on it? ...'"""
    follow = WHAT_NEXT.get(target.key)
    head = phrase(OPENING, language, label=target.label)
    return f"{head} {prompts.localized(follow, language)}" if follow else head
MAIL_SUMMARY_INSTRUCTION = (
    "Below is what Inzwi read from the user's Gmail inbox (unread rows first, or a screenshot "
    "description). Tell the user how many unread emails there are, then the sender and subject of "
    "up to the 5 most recent unread ones, as natural speech in at most 4 short sentences. If nothing "
    "is unread, say so. Never invent emails that are not listed."
)


def phrase(table: dict[LanguageMode, str], language: LanguageMode, **kw: Any) -> str:
    return prompts.localized(table, language).format(**kw)


# ---------------------------------------------------------------------- quick launch
def open_target(target: QuickTarget, desktop: Any, reader: Any) -> int | None:
    hwnd = desktop.open_url(target.url) if target.url else desktop.launch_or_focus(target.app or "")
    if hwnd and hasattr(reader, "set_target"):
        reader.set_target(hwnd)
    return hwnd


# ---------------------------------------------------------------------- Gmail
_UNREAD_ROW = re.compile(r"^\s*unread\b", re.I)
_INBOX_COUNT = re.compile(r"\binbox\b\D{0,12}(\d{1,5})\s*unread", re.I)


def unread_rows(rows: list[str]) -> list[str]:
    return [r for r in rows if _UNREAD_ROW.search(r)]


def check_mail(
    desktop: Any,
    reader: Any,
    brain: Any,
    language: LanguageMode,
    should_stop: Callable[[], bool] = lambda: False,
    load_timeout: float = 12.0,
    sleep: Callable[[float], None] = time.sleep,
) -> str:
    """Open/focus Gmail in Chrome, read unread senders/subjects (UIA, else vision), summarise."""
    hwnd = open_target(QUICK_TARGETS["gmail"], desktop, reader)
    if not hwnd:
        return phrase(OPEN_FAILED, language, label="Gmail")

    snap = reader.capture()
    rows = list(getattr(reader, "last_rows", []) or [])
    deadline = time.monotonic() + load_timeout
    # Gmail renders the list after the title changes: poll until rows (or a sign-in page) appear.
    while not rows and time.monotonic() < deadline and not should_stop():
        if "sign in" in (snap.window_title or "").lower():
            break
        sleep(0.8)
        snap = reader.capture()
        rows = list(getattr(reader, "last_rows", []) or [])
    if should_stop():
        return ""
    title = (snap.window_title or "").lower()
    if "sign in" in title or "accounts.google" in title:
        return phrase(SIGN_IN, language)

    unread = unread_rows(rows)
    count_match = _INBOX_COUNT.search(snap.page_text or "")
    count = int(count_match.group(1)) if count_match else len(unread)
    if unread:
        content = f"Inbox unread count: {count}\nUnread rows:\n" + "\n".join(unread[:10])
    elif rows:
        content = f"Inbox unread count: {count}\nInbox rows (none marked unread):\n" + "\n".join(rows[:10])
    else:
        png = desktop.screenshot(hwnd)
        desc = brain.describe_image(
            png, "List the UNREAD (bold) emails in this Gmail inbox: sender and subject of each, "
                 "newest first, and the unread count shown next to Inbox.", language) if png else ""
        if not desc:
            return phrase(NO_MAIL, language) if count == 0 and snap.window_title else phrase(
                OPEN_FAILED, language, label="Gmail")
        content = f"Screenshot description of the inbox:\n{desc}"

    if should_stop():
        return ""
    summary = brain.ask_text(MAIL_SUMMARY_INSTRUCTION, content, language) if hasattr(brain, "ask_text") else ""
    if summary:
        return summary
    # Offline fallback: count + senders straight from the rows.
    if not unread and count == 0:
        return phrase(NO_MAIL, language)
    return phrase(UNREAD_COUNT, language, n=count or len(unread))
