"""How much Inzwi does on its own: five access modes the user switches between by voice.

    quiet         Inzwi only speaks when spoken to. No announcements, no check-ins.
    voice access  You drive the computer by voice: "show numbers", "click 4", "copy", "go back".
                  Inzwi doesn't read out what changes and the AI never clicks by itself.
    reader        Like NVDA: Inzwi reads new windows and dialogs, and where the keyboard focus goes
                  as you press Tab and the arrows. "next heading", "where am I". The AI doesn't click.
    hybrid        Voice access + reader together: the user drives, Inzwi reads and clicks by voice.
                  "Let me use the computer" switches here (and minimises the window).
    smart         The default: hybrid, plus the AI does whole tasks ("reply to Tendai's email")
                  and asks what you're doing if you start moving the mouse.

The conversation never stops in any mode: push-to-talk (Ctrl+Space) always reaches Inzwi, questions
are always answered. The modes only change what Inzwi does *without being asked*, and whether the
AI may drive the computer.

``match_profile(text)`` finds a mode switch in what the user said ("hybrid mode", "be quiet",
"let me use the computer", "you take over"); ``PROFILE`` holds the current mode and tells listeners
(the app) when it changes. Words for the replies live in the language module.
"""

from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass
from typing import Callable

log = logging.getLogger("inzwi.access.profiles")

QUIET, VOICE_ACCESS, READER, HYBRID, SMART = "quiet", "voice_access", "reader", "hybrid", "smart"
ORDER = (QUIET, VOICE_ACCESS, READER, HYBRID, SMART)


@dataclass(frozen=True)
class Profile:
    name: str
    announce_windows: bool  # speak up when a window or dialog appears (NVDA)
    echo_focus: bool        # read the focused element as the user tabs around (NVDA)
    ai_drives: bool         # the AI may click and type by itself for a task
    check_ins: bool         # ask what the user is doing when they start moving the mouse
    hands_on: bool          # the user drives the computer: the window goes to the corner


PROFILES: dict[str, Profile] = {
    QUIET: Profile(QUIET, announce_windows=False, echo_focus=False, ai_drives=True, check_ins=False, hands_on=False),
    VOICE_ACCESS: Profile(VOICE_ACCESS, announce_windows=False, echo_focus=False, ai_drives=False,
                          check_ins=False, hands_on=True),
    READER: Profile(READER, announce_windows=True, echo_focus=True, ai_drives=False, check_ins=False, hands_on=True),
    HYBRID: Profile(HYBRID, announce_windows=True, echo_focus=True, ai_drives=False, check_ins=False, hands_on=True),
    SMART: Profile(SMART, announce_windows=True, echo_focus=False, ai_drives=True, check_ins=True, hands_on=False),
}

_P = r"(?:(?:please|inzwi|hey inzwi|okay|ok|can you|could you|now)[ ,]+)*"
_T = r"(?:[ ,]+(?:please|now|mode|for now|for me))*"
_GO = r"(?:switch|change|go|turn|set|put|move|get)(?: (?:yourself|it|inzwi))?(?: (?:on|over|back))?(?: (?:to|into|in))? "


def _mode(words: str) -> str:
    """A mode name said with a verb ("switch to hybrid") or with "mode" ("hybrid mode"), never bare:
    a bare "smart" or "quiet" is too likely to mean something else."""
    return rf"(?:{_GO}|use |(?:back )?to )(?:{words})(?: mode)?|(?:{words}) mode"


_HYBRID_WORDS = (r"hybrid|both|voice access (?:and|plus|with) (?:nvda|the screen reader|screen reader|reader)|"
                 r"(?:nvda|screen reader|reader) (?:and|plus|with) voice access")
_SWITCHES: list[tuple[str, re.Pattern]] = [(name, re.compile(rf"^{_P}(?:{p}){_T}$", re.I)) for name, p in (
    # "let me use the computer" and friends: the user wants to drive -> hybrid, window to the corner
    (HYBRID, r"(?:let me|i(?:'d like| want| wanna)(?: to)?|can i) (?:try )?(?:to )?(?:use|using|drive|driving|work on|working on|"
             r"control|controlling|try|have) (?:the |my |this )?(?:computer|pc|laptop|machine)"
             r"(?: myself| by myself| on my own| for a (?:bit|while|moment))?|"
             r"(?:i(?:'ll| will| want to| wanna|'d like to)|let me) (?:try (?:to )?)?(?:use|drive|do) (?:it|the computer|the pc|the laptop|this)"
             r" (?:myself|by myself|on my own)|i(?:'ll| will) (?:take it|drive)(?: from here)?|"
             r"i(?:'ll| will) do it myself|hands off|step back|let me drive|" + _mode(_HYBRID_WORDS)),
    (SMART, r"(?:you )?take (?:it )?over|you (?:can )?drive(?: now)?|you do it|i'?m done using (?:it|the computer)|"
            r"(?:go )?back to normal|be smart|" + _mode(r"smart|normal")),
    # ("be quiet" / "shh" alone mean "stop talking now": that's the stop command, not this mode.)
    (QUIET, r"(?:stay|keep|be) quiet unless i (?:ask|talk to you)|don'?t (?:interrupt(?: me)?|talk unless i ask)|"
            r"only (?:talk|speak) when i (?:ask|talk to you)|go quiet|" + _mode(r"quiet|silent")),
    (VOICE_ACCESS, r"(?:just )?voice access(?: only)?|voice control only|let me click by voice|" + _mode(r"voice access|voice control")),
    (READER, r"(?:just )?(?:nvda|screen reader)(?: only)?|read (?:things|the screen|everything) (?:out )?as i (?:go|move)|"
             + _mode(r"nvda|screen reader|reader|reading")),
)]

_WHICH = re.compile(rf"^{_P}(?:what|which) mode (?:are you in|is (?:this|on|it)|am i in)|what(?:'s| is) (?:the|your) (?:current )?mode$",
                    re.I)


def match_profile(text: str) -> str | None:
    """The mode the user asked for, or None. "which mode" -> "which"."""
    t = re.sub(r"\s+", " ", (text or "").strip().lower()).strip(" .!?")
    t = t.replace("n.v.d.a", "nvda").replace("n v d a", "nvda").replace("envy da", "nvda")
    if not t:
        return None
    if _WHICH.match(t):
        return "which"
    for name, pattern in _SWITCHES:
        if pattern.match(t):
            return name
    return None


class ProfileState:
    """The current mode, shared by the offline brain (which switches it) and the app (which applies it:
    window to the corner, announcements on or off, mouse check-ins)."""

    def __init__(self, start: str = SMART) -> None:
        self._name = start if start in PROFILES else SMART
        self._lock = threading.Lock()
        self.listeners: list[Callable[[Profile, Profile], None]] = []

    @property
    def current(self) -> Profile:
        return PROFILES[self._name]

    @property
    def name(self) -> str:
        return self._name

    def set(self, name: str) -> Profile:
        if name not in PROFILES:
            return self.current
        with self._lock:
            old, self._name = PROFILES[self._name], name
        new = PROFILES[name]
        if old.name != new.name:
            log.info("[access] mode %s -> %s", old.name, new.name)
            for fn in list(self.listeners):
                try:
                    fn(old, new)
                except Exception as exc:
                    log.debug("profile listener failed: %s", exc)
        return new


PROFILE = ProfileState()
