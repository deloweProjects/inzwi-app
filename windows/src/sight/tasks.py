"""What Inzwi can be asked to look for, and how a request picks one.

The set follows SightBuddy (describe, read text, find, colour, light) plus SCREEN for the
agent's screenshots of Windows apps."""

from __future__ import annotations

import re
from enum import Enum


class SightTask(str, Enum):
    DESCRIBE = "describe"    # "what's in front of me?", "describe this photo"
    READ_TEXT = "read_text"  # "read this letter", "what does the sign say?"
    FIND = "find"            # "is there a cup on the table?", "where is the door?"
    COLOUR = "colour"        # "what colour is this shirt?"
    LIGHT = "light"          # "is the light on?", "is it dark in here?"
    SCREEN = "screen"        # the agent's screenshot of a Windows app (fed back to the planner)


_PATTERNS: list[tuple[SightTask, str]] = [
    (SightTask.READ_TEXT, r"\bread\b|what does (?:it|this|the \w+) say|\btext\b|\bwords?\b|\bletter\b|\blabel\b|\bsign\b"),
    (SightTask.COLOUR, r"\bcolou?rs?\b"),
    (SightTask.LIGHT, r"\blights?\b|\bdark\b|\bbright\b"),
    (SightTask.FIND, r"\bfind\b|\bwhere(?:'s| is| are)\b|\bis there\b|\bare there\b|\blook(?:ing)? for\b"),
]


def parse_task(request: str) -> SightTask:
    """Pick the task from what the user said; DESCRIBE when nothing more specific matches."""
    text = (request or "").lower()
    for task, pattern in _PATTERNS:
        if re.search(pattern, text):
            return task
    return SightTask.DESCRIBE
