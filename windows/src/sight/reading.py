"""Reading long text aloud a part at a time.

A blind user listens to every word, so a page is never read in one go: Inzwi reads the first part,
keeps the rest, and reads on only when asked ("read on")."""

from __future__ import annotations

import re

PART_WORDS = 90      # about 35 seconds of speech
MORE = "Say read on for more."
DONE = "That's the end."
NOTHING_MORE = "There's nothing more to read. Ask me to read the screen, or a page with the camera."


def split_part(text: str, words: int = PART_WORDS) -> tuple[str, str]:
    """(first part, rest). Cuts at a sentence end near ``words`` words when it can, else at a word."""
    text = " ".join((text or "").split())
    all_words = text.split(" ") if text else []
    if len(all_words) <= words:
        return text, ""
    head = " ".join(all_words[:words])
    # back up to the last sentence end in the second half of the part
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s|$)", head)]
    cut = ends[-1] if ends and ends[-1] > len(head) // 2 else len(head)
    return head[:cut].strip(), text[cut:].strip()


class Reader:
    """Holds what's left to read after a first part was spoken."""

    def __init__(self) -> None:
        self.rest = ""

    def start(self, text: str) -> str:
        """The first part to say (with "Say read on for more." if there is more)."""
        part, self.rest = split_part(text)
        return f"{part} {MORE}" if self.rest else part

    def read_on(self) -> str:
        if not self.rest:
            return NOTHING_MORE
        part, self.rest = split_part(self.rest)
        return f"{part} {MORE if self.rest else DONE}"

    @property
    def has_more(self) -> bool:
        return bool(self.rest)
