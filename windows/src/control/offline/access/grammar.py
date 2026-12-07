"""What the user can say to the access layer: Voice Access-style commands + NVDA-style navigation.

``match(text, numbers_showing=False) -> AccessCommand | None``. Deterministic, instant, offline.
English only (Shona / Ndebele reach here after translation, or through the brain's phrase tables).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
}
_NUM = r"(?P<n>\d{1,3}|" + "|".join(NUMBER_WORDS) + r")"

# Element kinds for quick navigation -> UIA control types (screen.ScreenReader element types).
NAV_KINDS: dict[str, tuple[str, ...]] = {
    "link": ("HyperlinkControl",),
    "button": ("ButtonControl", "SplitButtonControl"),
    "field": ("EditControl", "ComboBoxControl"),
    "checkbox": ("CheckBoxControl",),
    "radio button": ("RadioButtonControl",),
    "list": ("ComboBoxControl",),
    "tab": ("TabItemControl",),
    "menu item": ("MenuItemControl",),
    "item": (),  # any interactive element
}
_KIND_WORDS = {
    "link": "link", "links": "link", "button": "button", "buttons": "button",
    "edit box": "field", "edit field": "field", "text box": "field", "text field": "field", "field": "field",
    "form field": "field", "box": "field", "input": "field", "search box": "field",
    "check box": "checkbox", "checkbox": "checkbox", "radio button": "radio button", "option": "radio button",
    "combo box": "list", "combobox": "list", "drop down": "list", "dropdown": "list", "list": "list",
    "tab": "tab", "menu item": "menu item", "item": "item", "element": "item", "control": "item",
}
_LEVEL = r"[1-6]|one|two|three|four|five|six"
_KIND_RE = "|".join(sorted((re.escape(k) for k in _KIND_WORDS), key=len, reverse=True))

SHORTCUTS: dict[str, str] = {  # spoken -> actions.desktop.HOTKEYS name
    "copy": "copy", "copy that": "copy", "copy it": "copy", "paste": "paste", "paste it": "paste",
    "paste that": "paste", "cut": "cut", "cut that": "cut", "undo": "undo", "undo that": "undo",
    "redo": "redo", "redo that": "redo", "select all": "select_all", "select everything": "select_all",
    "save": "save", "save it": "save", "save this": "save", "save the file": "save", "save the document": "save",
    "find on page": "find", "find on the page": "find", "search this page": "find",
    "new tab": "new_tab", "open a new tab": "new_tab", "open new tab": "new_tab",
    "close tab": "close_tab", "close the tab": "close_tab", "close this tab": "close_tab",
    "next tab": "next_tab", "switch tab": "next_tab", "previous tab": "previous_tab",
    "go back": "back", "back": "back", "go to the previous page": "back", "previous page": "back",
    "go forward": "forward", "forward": "forward", "refresh": "refresh", "reload": "refresh",
    "refresh the page": "refresh", "reload the page": "refresh", "refresh page": "refresh",
    "zoom in": "zoom_in", "zoom out": "zoom_out", "switch window": "switch_window",
    "switch windows": "switch_window", "show desktop": "show_desktop", "show the desktop": "show_desktop",
}

_POLITE = r"(?:(?:please|inzwi|hey inzwi|okay|ok|can you|could you)[ ,]+)*"
_TAIL = r"(?:[ ,]+(?:please|now|for me))*"


@dataclass
class AccessCommand:
    kind: str  # show_numbers | more_numbers | hide_numbers | pick | activate | nav | where | shortcut
    args: dict[str, Any] = field(default_factory=dict)


def _n(word: str) -> int | None:
    word = word.lower()
    return int(word) if word.isdigit() else NUMBER_WORDS.get(word)


_PATTERNS: list[tuple[str, re.Pattern]] = [(k, re.compile(rf"^{_POLITE}(?:{p}){_TAIL}$", re.I)) for k, p in (
    ("show_numbers", r"show (?:me )?(?:the )?(?:numbers|labels|tags|options)|number (?:the |all )?(?:items|buttons|links|things|everything)|"
                     r"what can i (?:click|press|choose|select)(?: here| on this page)?|(?:list|give me) (?:the )?(?:numbers|options)"),
    ("more_numbers", r"more numbers|(?:the )?next numbers|more options|read more numbers|keep going with the numbers"),
    ("hide_numbers", r"hide (?:the )?(?:numbers|labels|tags)|stop numbers|clear (?:the )?numbers"),
    ("pick", rf"(?:(?:click|press|choose|pick|select|tap|open|activate)(?: on)?(?: number| item| option)?|"
             rf"number|item|option) {_NUM}"),
    ("activate", r"(?:click|press|open|activate|select|choose|tap) (?:it|that|this|that one|this one)|"
                 r"(?:click|press) (?:the )?(?:current|focused) (?:one|item|element)"),
    ("headings", r"(?:list|read|say|tell me)(?: me)?(?: all)? (?:the |all )?(?:the )?headings(?: on (?:this|the) page)?|"
                 r"what are the headings|which headings are there|(?:read|give me) (?:the )?(?:page )?outline|"
                 r"how is (?:this|the) page (?:organi[sz]ed|laid out)"),
    ("section", r"read (?:this|the|that) section|read (?:from )?(?:here|this heading)|what does this section say|"
                r"read (?:under|below) (?:this|the|that) heading"),
    ("heading", rf"(?:(?:go|jump|move|take me) to (?:the )?)?(?P<hdir>next|previous|prev|first|last)?(?: one)? ?"
                rf"(?:heading(?: level)? (?P<lvl>{_LEVEL})|(?:level )?(?P<lvl2>{_LEVEL}) heading|h(?P<lvl3>[1-6])|heading)"),
    ("nav", rf"(?P<dir>next|previous|prev|last|first)(?: one)? (?P<kind>{_KIND_RE})|"
            rf"(?:go|jump|move|take me) to (?:the )?(?P<dir2>next|previous|first|last) (?P<kind2>{_KIND_RE})"),
    ("where", r"where am i|where are we|what(?:'s| is) (?:on )?(?:this|here)(?: page| window| screen)?|"
              r"what can i do here|what is this (?:page|window|screen|app)|orient me|give me an overview(?: of (?:this|the) (?:page|screen))?|"
              r"describe (?:this|the) (?:page|screen|window)|what am i looking at"),
    ("shortcut", "|".join(re.escape(s) for s in sorted(SHORTCUTS, key=len, reverse=True))),
)]


def match(text: str, numbers_showing: bool = False) -> AccessCommand | None:
    t = re.sub(r"\s+", " ", (text or "").strip().lower()).strip(" .!?")
    t = t.replace("check-box", "checkbox").replace("drop-down", "dropdown")
    if not t:
        return None
    if numbers_showing:  # after "show numbers", a bare number picks it, like Voice Access
        m = re.fullmatch(_NUM, t)
        if m and _n(m.group("n")):
            return AccessCommand("pick", {"n": _n(m.group("n"))})
    for kind, pattern in _PATTERNS:
        m = pattern.match(t)
        if not m:
            continue
        if kind == "pick":
            n = _n(m.group("n") or "")
            if not n:
                return None
            return AccessCommand("pick", {"n": n})
        if kind == "heading":
            direction = m.group("hdir") or "next"
            direction = "previous" if direction == "prev" else direction
            lvl = m.group("lvl") or m.group("lvl2") or m.group("lvl3")
            if lvl is None and not m.group("hdir") and t.strip() == "heading":
                return None  # the bare word "heading" is too vague to act on
            return AccessCommand("heading", {"dir": direction, "level": _n(lvl) if lvl else None})
        if kind == "nav":
            direction = m.group("dir") or m.group("dir2") or "next"
            direction = "previous" if direction == "prev" else direction
            word = m.group("kind") or m.group("kind2")
            return AccessCommand("nav", {"dir": direction, "kind": _KIND_WORDS[word]})
        if kind == "shortcut":
            name = SHORTCUTS.get(_strip(t))
            return AccessCommand("shortcut", {"name": name}) if name else None
        return AccessCommand(kind)
    return None


def _strip(t: str) -> str:
    t = re.sub(rf"^{_POLITE}", "", t, flags=re.I)
    return re.sub(rf"{_TAIL}$", "", t, flags=re.I).strip()
