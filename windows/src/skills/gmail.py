"""Gmail send skill: the agent says WHAT (to, subject, body); this module does HOW, reliably.

Why a skill instead of clicking: Gmail's compose dialog is deep in a huge page, so step-by-step
clicking is slow (a screen read per step) and fragile. Gmail's compose URL opens a full-page
draft with To / Subject / Body already filled in, so a whole email is one navigation plus the
final Send click, which always goes through the Safety Lock with a spoken read-back.

RECIPIENT PROTOCOL (who is "Viola"?), first rule that gives an answer wins:
  1. An email address in the request ("viola dot moyo at gmail dot com" counts) -> use it.
  2. The user profile: facts the user asked Inzwi to remember ("Viola's email is ...").
     One match -> use it; several -> ask which.
  3. Gmail's own contact suggestions: type the name into a blank compose "To" field and read the
     suggestions Gmail shows (people the user has emailed before).
  4. Nothing found -> ask the user to say or spell the address. Never guess an address.
Then: exactly one candidate -> prepare the draft and read it back (name, address, subject, body);
the user must say Confirm before Send is clicked. Several candidates -> list up to 3 and ask
which one; the next turn carries the chosen address back through the brain (conversation memory).
After a send to an address that is not in the profile, Inzwi offers to remember it.

Every method degrades instead of raising; failures come back as a spoken question or explanation.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import quote

from src.core.contracts import ActionPlan, ModelTier, RiskLevel

log = logging.getLogger("inzwi.gmail")

COMPOSE_URL = "https://mail.google.com/mail/?view=cm&fs=1&tf=1"
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
SUGGEST_WAIT_S = 3.0  # a cold Gmail page fills the dropdown slowly
PAGE_TIMEOUT_S = 10.0  # Gmail can take several seconds to draw the compose form
POLL_S = 0.4
MAX_CHOICES = 3


# --------------------------------------------------------------------------- pure helpers
_SEP = {"dot": ".", "underscore": "_", "dash": "-", "hyphen": "-"}
_SPOKEN_RE = re.compile(
    r"\b([A-Za-z0-9]+(?:\s+(?:dot|underscore|dash|hyphen)\s+[A-Za-z0-9]+)*)"  # local part
    r"\s+at\s+"
    r"([A-Za-z0-9-]+(?:\s+dot\s+[A-Za-z0-9-]+)+)\b",  # domain: needs at least one "dot"
    re.I,
)


def spoken_to_email(text: str) -> str:
    """'mail viola dot moyo at gmail dot com' -> 'mail viola.moyo@gmail.com' (rest left alone)."""
    def join(m: re.Match) -> str:
        local = re.sub(r"\s+(dot|underscore|dash|hyphen)\s+", lambda s: _SEP[s.group(1).lower()],
                       m.group(1), flags=re.I)
        domain = re.sub(r"\s+dot\s+", ".", m.group(2), flags=re.I)
        return f"{local}@{domain}".lower()

    return _SPOKEN_RE.sub(join, text or "")


def find_emails(text: str) -> list[str]:
    out: list[str] = []
    for m in EMAIL_RE.findall(spoken_to_email(text or "")):
        m = m.strip(".").lower()
        if m not in out:
            out.append(m)
    return out


def _name_tokens(name: str) -> list[str]:
    return [w for w in re.findall(r"[a-z']+", (name or "").lower()) if len(w) > 1 and w not in ("my", "the", "to")]


@dataclass
class Candidate:
    name: str
    email: str
    source: str  # "said" | "profile" | "gmail"

    def spoken(self) -> str:
        return f"{self.name}, {self.email}" if self.name and self.name.lower() not in self.email else self.email


def from_profile(who: str, facts: list[str]) -> list[Candidate]:
    """Facts like "Viola's email is viola@x.com" / "The user's mom's email is ..." matching ``who``."""
    tokens = _name_tokens(who)
    if not tokens:
        return []
    out: list[Candidate] = []
    for fact in facts or []:
        emails = find_emails(fact)
        low = fact.lower()
        if emails and all(t in low for t in tokens):
            for e in emails:
                if all(c.email != e for c in out):
                    out.append(Candidate(who.strip(), e, "profile"))
    return out


def parse_suggestion(text: str) -> Candidate | None:
    """A Gmail suggestion row: 'Viola Moyo viola.moyo@gmail.com' / 'Viola Moyo <v@x.com>'."""
    emails = find_emails(text)
    if not emails:
        return None
    email = emails[0]
    name = re.sub(r"[<>()]", " ", text.replace(email, " "))
    name = re.sub(r"\s+", " ", name).strip(" ,-")
    return Candidate(name, email, "gmail")


def leaf_rows(found: list[tuple[int, str]]) -> list[str]:
    """Keep only the deepest suggestion rows. Gmail wraps the rows in a list item whose name glues
    every row together ("Huldah Nkomon0242...@...") and would yield a wrong address."""
    if not found:
        return []
    deepest = max(d for d, _ in found)
    return [name for d, name in found if d == deepest]


def _to_field(snap: Any) -> Any | None:
    return next((e for e in snap.elements if e.control_type in ("EditControl", "ComboBoxControl")
                 and re.search(r"\bto\b|recipient", e.name or "", re.I)), None)


def _send_button(snap: Any) -> Any | None:
    return next((e for e in snap.elements if e.control_type == "ButtonControl"
                 and re.match(r"\s*send\b", e.name or "", re.I)
                 and "option" not in (e.name or "").lower()), None)


@dataclass
class EmailResult:
    reply: str = ""
    pending: ActionPlan | None = None
    candidates: list[Candidate] = field(default_factory=list)
    offer_remember: Candidate | None = None


# --------------------------------------------------------------------------- skill
class EmailSkill:
    def __init__(self, desktop: Any, reader: Any, profile: Any | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.desktop, self.reader, self.profile = desktop, reader, profile
        self._sleep = sleep

    # ---------------------------------------------------------------- recipients
    def resolve(self, to: str) -> list[Candidate]:
        to = (to or "").strip()
        said = find_emails(to)
        if said:
            return [Candidate("", e, "said") for e in said]
        facts = self.profile.as_list() if self.profile is not None else []
        known = from_profile(to, facts)
        if known:
            return known
        return self.gmail_suggestions(to)

    def gmail_suggestions(self, name: str) -> list[Candidate]:
        """Type ``name`` into a blank compose 'To' field and read Gmail's suggestions."""
        if not name or self.desktop is None or self.reader is None:
            return []
        try:
            hwnd = self.desktop.open_url(COMPOSE_URL)
            if not hwnd:
                return []
            self._target(hwnd)
            snap = self._wait_for(_to_field)
            field_el = _to_field(snap)
            control = self.reader.get_control(field_el.id) if field_el is not None else None
            if control is None:
                log.info("[gmail] no To field found for lookup")
                return []
            try:
                control.SetFocus()
            except Exception:
                pass
            control.SendKeys("{Ctrl}a{Back}", waitTime=0.05)  # leftovers from an earlier lookup
            control.SendKeys(name.replace("{", "{{}").replace("}", "{}}"), interval=0.02, waitTime=0.05)
            tokens = _name_tokens(name)
            out: list[Candidate] = []
            for _ in range(int(SUGGEST_WAIT_S / POLL_S) + 1):  # the dropdown fills in after typing
                self._sleep(POLL_S)
                out = self._match(self._suggestion_rows(hwnd), tokens)
                if out:
                    break
            try:
                control.SendKeys("{Ctrl}a{Back}", waitTime=0.05)  # leave no half-typed draft behind
            except Exception:
                pass
        except Exception as exc:
            log.warning("[gmail] suggestion lookup failed: %s", exc)
            return []
        log.info("[gmail] suggestions for %r: %s", name, [c.email for c in out])
        return out

    @staticmethod
    def _match(rows: list[str], tokens: list[str]) -> list[Candidate]:
        out: list[Candidate] = []
        for row in rows:
            if "google account" in row.lower() or len(find_emails(row)) != 1:
                continue  # the signed-in user's own account button / a row joining several people
            cand = parse_suggestion(row)
            if cand and all(t in (cand.name + " " + cand.email).lower() for t in tokens):
                if all(c.email != cand.email for c in out):
                    out.append(cand)
        return out

    def _suggestion_rows(self, hwnd: int) -> list[str]:
        """Names of Gmail's suggestion rows ("Name email"). They sit ~30 levels deep, below what
        ScreenReader.capture() walks, so read them straight from UI Automation; fall back to capture."""
        rows: list[str] = []
        try:
            import uiautomation as auto

            win = auto.ControlFromHandle(hwnd)
            if win is not None:
                found = [(depth, ctl.Name) for ctl, depth in auto.WalkControl(win, maxDepth=45)
                         if ctl.ControlTypeName == "ListItemControl" and "@" in (ctl.Name or "")]
                rows = leaf_rows(found)
        except Exception as exc:
            log.debug("[gmail] UIA walk failed: %s", exc)
        if not rows:
            try:
                rows = [e.name or "" for e in self.reader.capture().elements]
            except Exception:
                rows = []
        return rows

    def _wait_for(self, find: Callable[[Any], Any], timeout: float = PAGE_TIMEOUT_S) -> Any:
        """Re-read the page until ``find(snapshot)`` succeeds: Gmail draws its content well after
        Chrome reports the page loaded, so one fixed wait often sees only the browser's own buttons."""
        deadline = time.monotonic() + timeout
        for _ in range(max(1, int(timeout / POLL_S))):
            snap = self.reader.capture()
            if find(snap) is not None or time.monotonic() >= deadline:
                break
            self._sleep(POLL_S)
        return snap

    def _target(self, hwnd: int) -> None:
        for fn in ("set_target",):
            if hasattr(self.reader, fn):
                try:
                    getattr(self.reader, fn)(hwnd)
                except Exception:
                    pass

    # ---------------------------------------------------------------- compose
    @staticmethod
    def compose_url(to: str, subject: str, body: str) -> str:
        return (f"{COMPOSE_URL}&to={quote(to)}&su={quote(subject or '')}&body={quote(body or '')}")

    def prepare(self, to: str, subject: str = "", body: str = "") -> EmailResult:
        """Resolve the recipient, open a filled-in draft, and return a Safety-Locked Send click."""
        who = (to or "").strip()
        if not who:
            return EmailResult(reply="Who should I send it to?")
        if not (body or "").strip():
            return EmailResult(reply=f"What would you like the email to {who} to say?")
        candidates = self.resolve(who)
        if not candidates:
            return EmailResult(reply=(
                f"I couldn't find an email address for {who} in what you've asked me to remember or in "
                "your Gmail contacts. Please say their address, for example viola dot moyo at gmail dot com."))
        if len(candidates) > 1:
            options = "; ".join(f"{i}: {c.spoken()}" for i, c in enumerate(candidates[:MAX_CHOICES], 1))
            return EmailResult(candidates=candidates, reply=(
                f"I found {len(candidates)} people who could be {who}. {options}. Which one should I use?"))
        target = candidates[0]
        hwnd = self.desktop.open_url(self.compose_url(target.email, subject, body)) if self.desktop else None
        if not hwnd:
            return EmailResult(reply="I couldn't open Gmail in Chrome. Is Chrome installed and signed in?")
        self._target(hwnd)
        send = None
        try:
            send = _send_button(self._wait_for(_send_button))
        except Exception as exc:
            log.warning("[gmail] could not read the draft: %s", exc)
        if send is None:
            return EmailResult(reply=(
                f"I've written the email to {target.spoken()} in Chrome, but I can't find the Send button. "
                "Is Gmail asking you to sign in?"))
        readback = (f"Here's your email to {target.spoken()}. "
                    + (f"Subject: {subject}. " if subject else "")
                    + f"It says: {body}")
        plan = ActionPlan(action="click", element_id=send.id, text_input=None, reply=readback,
                          new_language=None, risk=RiskLevel.HIGH, model_tier=ModelTier.FAST,
                          reason=f"Sending an email to {target.email}.", done=True)
        offer = target if target.source == "gmail" else None  # found by lookup, not yet remembered
        return EmailResult(pending=plan, candidates=[target], offer_remember=offer)
