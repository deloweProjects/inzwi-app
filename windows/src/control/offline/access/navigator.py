"""Running access commands: Voice Access-style numbers and shortcuts, NVDA-style navigation, and
"where am I". Everything here is deterministic and offline; it reads the screen through the
screen module and acts only through the actions module (so the Safety Lock still applies)."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

from src.core.contracts import ActionPlan, ModelTier, RiskLevel, ScreenSnapshot, UIElement
from src.core.phrases import Phrase
from src.control.offline.access.grammar import NAV_KINDS, AccessCommand

log = logging.getLogger("inzwi.access")

INTERACTIVE = ("ButtonControl", "SplitButtonControl", "HyperlinkControl", "EditControl", "CheckBoxControl",
               "RadioButtonControl", "ComboBoxControl", "MenuItemControl", "TabItemControl")
TYPE_WORDS = {
    "ButtonControl": "button", "SplitButtonControl": "button", "HyperlinkControl": "link",
    "EditControl": "text field", "CheckBoxControl": "checkbox", "RadioButtonControl": "option",
    "ComboBoxControl": "list", "MenuItemControl": "menu item", "TabItemControl": "tab",
    "TextControl": "text", "ListItemControl": "item", "DataItemControl": "item", "DocumentControl": "page",
}
KIND_PLURALS = {"link": "links", "button": "buttons", "field": "text fields", "checkbox": "checkboxes",
                "radio button": "options", "list": "lists", "tab": "tabs", "menu item": "menu items",
                "item": "items"}
NUMBERS_PAGE = 8  # numbers read out at a time
NUMBERS_TTL_S = 120.0  # a bare "4" picks a number for this long after "show numbers"

SHORTCUT_REPLIES = {
    "copy": "Copied.", "paste": "Pasted.", "cut": "Cut.", "undo": "Undone.", "redo": "Redone.",
    "select_all": "Everything is selected.", "save": "Saved.",
    "find": "The find box is open. What should I look for?",
    "new_tab": "I've opened a new tab. What next?", "close_tab": "Tab closed.",
    "next_tab": "Next tab.", "previous_tab": "Previous tab.", "back": "Going back.", "forward": "Going forward.",
    "refresh": "Refreshing the page.", "zoom_in": "Zoomed in.", "zoom_out": "Zoomed out.",
    "switch_window": "Switched window.", "show_desktop": "Here's the desktop.",
}
# Every reply is a Phrase (src/core/phrases.py): English here, Shona and Ndebele in
# src/language/access_phrases.py under the same id. A new reply needs a row there too.


def shortcut_reply(name: str) -> Phrase:
    return Phrase(f"shortcut_{name}", SHORTCUT_REPLIES.get(name, "Done."))


def _pid(word: str) -> str:
    return word.replace(" ", "_")


def kind_word(word: str) -> Phrase:
    """'button' as a Phrase ("bhatani" in Shona)."""
    return Phrase(f"kind_{_pid(word)}", word)


def kind_count(n: int, word: str) -> Phrase:
    """'3 buttons' / '1 text field'."""
    if n == 1:
        return Phrase("count_one", "{n} {kind}", n=n, kind=kind_word(word))
    plural = word if word.endswith("s") else word + ("es" if word.endswith("x") else "s")
    return Phrase("count_many", "{n} {kinds}", n=n, kinds=Phrase(f"kinds_{_pid(plural)}", plural))


def join_or(names: list[Any]) -> Any:
    """'Save, Don't Save or Cancel' (the 'or' is translated, the names are not)."""
    names = [n for n in names if n]
    if len(names) <= 1:
        return names[0] if names else ""
    return Phrase("join_or", "{head} or {last}", head=", ".join(str(n) for n in names[:-1]), last=names[-1])

@dataclass
class AccessResult:
    reply: str = ""
    pending: ActionPlan | None = None  # held by the Safety Lock: the app asks the user to confirm
    handled: bool = True


@dataclass
class AccessContext:
    reader: Any = None  # screen.ScreenReader
    executor: Any = None  # actions.Executor
    desktop: Any = None  # actions.Desktop


@dataclass
class AccessSession:
    """What the access layer remembers between commands (numbers shown, navigation position)."""
    numbers: list[UIElement] = field(default_factory=list)
    numbers_at: float = 0.0
    numbers_read: int = 0
    current: UIElement | None = None  # last element navigated to ("click it")
    nav_title: str = ""
    nav_index: dict[str, int] = field(default_factory=dict)
    headings: list[Any] = field(default_factory=list)  # screen.Heading, from the last heading read
    heading_index: int = -1  # position in ``headings`` ("read this section" reads under it)
    heading_hint_given: bool = False

    @property
    def numbers_showing(self) -> bool:
        return bool(self.numbers) and time.monotonic() - self.numbers_at < NUMBERS_TTL_S

    def clear_numbers(self) -> None:
        self.numbers, self.numbers_read = [], 0


# --------------------------------------------------------------------------- descriptions
def describe(el: UIElement) -> Phrase:
    kind = kind_word(TYPE_WORDS.get(el.control_type, "item"))
    name = (el.name or "").strip()
    return Phrase("named", "{name} {kind}", name=name, kind=kind) if name else Phrase("unnamed", "unnamed {kind}", kind=kind)


def split_title(title: str) -> tuple[str, Any]:
    """'Inbox (3) - Gmail - Google Chrome' -> ('Google Chrome', 'Inbox (3) - Gmail')."""
    parts = [p.strip() for p in (title or "").split(" - ") if p.strip()]
    if len(parts) >= 2:
        page: Any = " - ".join(parts[:-1])
        if page.startswith("*"):  # Notepad, Word...: "*notes - Notepad" = unsaved changes
            page = Phrase("unsaved", "{page} (not saved yet)", page=page.lstrip("* "))
        return parts[-1], page
    return (parts[0] if parts else ""), ""


DIALOG_MARK = "[Open dialog]"
DIALOG_ANSWERS = {"save", "don't save", "dont save", "cancel", "ok", "yes", "no", "open", "close", "replace",
                  "retry", "skip", "continue", "allow", "deny", "save as text file", "save as markdown file",
                  "keep", "delete", "discard", "apply", "done", "finish", "next", "back", "accept", "decline"}


def clean_name(name: str) -> str:
    """'&Help' -> 'Help', 'Save &As' -> 'Save As': the & marks a shortcut letter, it's not read out."""
    return re.sub(r"&(?=\w)", "", (name or "")).replace("&&", "&").strip()


def _first_sentence(text: str, limit: int = 160) -> str:
    # Only the first line: a dialog's labels ("File name:", "Save as type:") are one per line, and
    # run together they become word soup.
    lines = [ln.strip() for ln in (text or "").replace(DIALOG_MARK, "").splitlines() if ln.strip()]
    text = " ".join((lines[0] if lines else "").split())
    if not text:
        return ""
    for stop in (". ", "? ", "! "):
        i = text.find(stop)
        if 0 < i < limit:
            return text[: i + 1]
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0] + "..."


def _join_or(names: list[str]) -> Any:
    return join_or(names)


def where_am_i(snap: ScreenSnapshot, focused: tuple[str, str] | None = None) -> Phrase:
    """'You're in Google Chrome, on Inbox (3) - Gmail. The focus is on the Search mail text field.
    There are 4 buttons, 12 links and 1 text field, like Compose, Inbox or Sent. ...'"""
    app, page = split_title(snap.window_title)
    if not app:
        return Phrase("where_no_window", "I can't tell which window you're in right now. Try clicking on the window, "
                      "or say 'switch to' and the app's name.")
    parts: list[Any] = [Phrase("where_app_page", "You're in {app}, on {page}.", app=app, page=page) if page
                        else Phrase("where_app", "You're in {app}.", app=app)]
    if DIALOG_MARK in (snap.page_text or ""):
        # A question is waiting: say it first, with its choices.
        said = _first_sentence(snap.page_text)
        if said and said[-1] not in ".?!:":
            said += "."
        choices = join_or([clean_name(e.name) for e in snap.elements
                           if e.control_type in ("ButtonControl", "SplitButtonControl") and e.name][:4])
        head = Phrase("dialog_open_says", "A dialog is open: {said}", said=said) if said \
            else Phrase("dialog_open", "A dialog is open.")
        parts.insert(0, Phrase.join([head, Phrase("choices", "Your choices are {choices}.", choices=choices)
                                     if choices else ""]))
        parts.append(Phrase("dialog_hint", "Say 'click' and a choice, or 'show numbers'."))
        return Phrase.join(parts)
    if focused and (focused[0] or focused[1]):
        name, ctype = focused
        word = kind_word(TYPE_WORDS.get(ctype, "item"))
        parts.append(Phrase("focus_named", "The focus is on the {name} {kind}.", name=name, kind=word) if name
                     else Phrase("focus_unnamed", "The focus is on a {kind}.", kind=word))
    interactive = [e for e in snap.elements if e.control_type in INTERACTIVE]
    if interactive:
        counts: dict[str, int] = {}
        for e in interactive:
            w = TYPE_WORDS[e.control_type]
            counts[w] = counts.get(w, 0) + 1
        top = sorted(counts.items(), key=lambda kv: -kv[1])[:3]
        summary = Phrase.join([kind_count(n, w) for w, n in top], ", ")
        examples = join_or([clean_name(e.name) for e in interactive if e.name and not e.is_sensitive][:3])
        parts.append(Phrase("there_are_like", "There are {summary}, like {examples}.", summary=summary, examples=examples)
                     if examples else Phrase("there_are", "There are {summary}.", summary=summary))
    said = _first_sentence(snap.page_text)
    if said:
        parts.append(Phrase("it_says", "It says: {said}", said=said))
    parts.append(Phrase("where_hint", "Say 'show numbers' to pick something, 'read the page' to hear it all, "
                        "or just tell me what you want to do."))
    return Phrase.join(parts)


def describe_window(snap: ScreenSnapshot, dialog: bool = False) -> Phrase:
    """Spoken when a window or dialog appears on its own (ScreenWatcher)."""
    app, page = split_title(snap.window_title)
    title = snap.window_title or ""
    buttons = [clean_name(e.name) for e in snap.elements if e.control_type in ("ButtonControl", "SplitButtonControl")
               and e.name and not e.is_sensitive]
    if dialog or (len(buttons) <= 4 and len(snap.elements) <= 12):
        parts: list[Any] = [Phrase("window_opened", "A window opened: {title}.", title=title) if title
                            else Phrase("window_opened_untitled", "A window opened: a new window.")]
        fields = [clean_name(e.name).rstrip(":") for e in snap.elements
                  if e.control_type in ("EditControl", "ComboBoxControl") and e.name and not e.is_sensitive]
        file_box = next((f for f in fields if "file name" in f.lower()), "")
        said = _first_sentence(snap.page_text) if DIALOG_MARK in (snap.page_text or "") or not file_box else ""
        if said and said.lower() != title.lower():
            parts.append(Phrase("it_says", "It says: {said}", said=said))
        # The answers first (Save, Cancel...), not the toolbar ("Help, Tiles, View slider").
        answers = [b for b in buttons if b.lower() in DIALOG_ANSWERS]
        choices = answers or buttons
        if choices:
            parts.append(Phrase("choices", "Your choices are {choices}.", choices=join_or(choices[:5])))
        if file_box:
            parts.append(Phrase("file_box_ready", "The {box} box is ready: say 'type' and the name, then 'press enter'.",
                                box=file_box))
        return Phrase.join(parts)
    return Phrase("now_in_page", "Now in {app}: {page}.", app=app, page=page) if page \
        else Phrase("now_in", "Now in {app}.", app=app)

# --------------------------------------------------------------------------- running
def run(cmd: AccessCommand, ctx: AccessContext, session: AccessSession) -> AccessResult:
    try:
        handler = _HANDLERS.get(cmd.kind)
        return handler(cmd, ctx, session) if handler else AccessResult(handled=False)
    except Exception as exc:  # never crash a voice command
        log.warning("access command %s failed: %s", cmd.kind, exc)
        return AccessResult(Phrase("failed", "Sorry, that didn't work. Please try again, or say it another way."))


def _capture(ctx: AccessContext) -> ScreenSnapshot | None:
    if ctx.reader is None:
        return None
    try:
        return ctx.reader.capture()
    except Exception as exc:
        log.debug("capture failed: %s", exc)
        return None


def _show_numbers(cmd: AccessCommand, ctx: AccessContext, s: AccessSession) -> AccessResult:
    snap = _capture(ctx)
    items = [e for e in (snap.elements if snap else []) if e.control_type in INTERACTIVE]
    if not items:
        s.clear_numbers()
        return AccessResult(Phrase("nothing_to_click", "I don't see anything to click in this window. "
                                   "Say 'where am I' to hear what's here."))
    s.numbers, s.numbers_at, s.numbers_read = items, time.monotonic(), 0
    return _read_numbers(s, intro=Phrase("numbers_intro", "There are {n} things you can click.", n=len(items)))


def _read_numbers(s: AccessSession, intro: Any = "") -> AccessResult:
    start, end = s.numbers_read, min(s.numbers_read + NUMBERS_PAGE, len(s.numbers))
    if start >= len(s.numbers):
        return AccessResult(Phrase("numbers_all", "That's all of them. Say 'click' and a number to choose one."))
    listed = Phrase.join([Phrase("numbered", "{n}, {what}", n=i + 1, what=describe(e))
                          for i, e in enumerate(s.numbers[start:end], start)], ". ")
    s.numbers_read, s.numbers_at = end, time.monotonic()
    more = Phrase("numbers_more", "Say 'more numbers' to hear the rest.") if end < len(s.numbers) else ""
    return AccessResult(Phrase.join([intro, Phrase("numbers_list", "{listed}. Say a number to click it.", listed=listed),
                                     more]))


def _more_numbers(cmd: AccessCommand, ctx: AccessContext, s: AccessSession) -> AccessResult:
    if not s.numbers:
        return _show_numbers(cmd, ctx, s)
    return _read_numbers(s)


def _hide_numbers(cmd: AccessCommand, ctx: AccessContext, s: AccessSession) -> AccessResult:
    s.clear_numbers()
    return AccessResult(Phrase("numbers_off", "Okay, numbers are off."))


def _find_again(ctx: AccessContext, target: UIElement) -> UIElement | None:
    """The same element in a fresh capture (ids can shift between captures)."""
    snap = _capture(ctx)
    if snap is None:
        return None
    same = [e for e in snap.elements if e.name == target.name and e.control_type == target.control_type]
    return next((e for e in same if e.id == target.id), same[0] if same else None)


def _click(ctx: AccessContext, s: AccessSession, target: UIElement) -> AccessResult:
    el = _find_again(ctx, target)
    label = describe(target)
    if el is None:
        s.clear_numbers()
        return AccessResult(Phrase("click_gone", "I can't find the {what} any more; the screen has changed. "
                                   "Say 'show numbers' to hear what's there now.", what=label))
    if ctx.executor is None:
        return AccessResult(Phrase("cant_click", "I can't click things on this computer right now."))
    plan = ActionPlan("click", el.id, None, f"This will click {label}.", None, RiskLevel.LOW, ModelTier.FAST,
                      "access command", done=True)
    result = ctx.executor.execute(plan)
    if getattr(result, "blocked_by_safety_lock", False):
        return AccessResult(result.message, pending=plan)
    s.clear_numbers()  # the screen has probably changed
    s.current = el
    if not getattr(result, "executed", False):
        why = getattr(result, "message", "") or ""
        said = why if str(why).lower().startswith("i couldn't") else Phrase.join(
            [Phrase("click_failed", "I couldn't click the {what}.", what=label),
             why if isinstance(why, Phrase) else str(why).strip()])
        return AccessResult(Phrase.join([said, Phrase("try_numbers", "Say 'show numbers' to try again.")]))
    return AccessResult(Phrase("clicked", "Done, I clicked {name}. What next?", name=(target.name or "").strip() or label))


def _pick(cmd: AccessCommand, ctx: AccessContext, s: AccessSession) -> AccessResult:
    n = int(cmd.args.get("n") or 0)
    if not s.numbers:
        return AccessResult(Phrase("numbers_first", "Say 'show numbers' first, then pick a number."))
    if not 1 <= n <= len(s.numbers):
        return AccessResult(Phrase("no_number", "There's no number {n}. Choose between 1 and {top}.", n=n,
                                   top=len(s.numbers)))
    return _click(ctx, s, s.numbers[n - 1])


def _activate(cmd: AccessCommand, ctx: AccessContext, s: AccessSession) -> AccessResult:
    if s.current is None:  # "open it" about something said earlier: the brain resolves "it"
        return AccessResult(handled=False)
    return _click(ctx, s, s.current)


def _nav(cmd: AccessCommand, ctx: AccessContext, s: AccessSession) -> AccessResult:
    kind, direction = cmd.args.get("kind", "item"), cmd.args.get("dir", "next")
    snap = _capture(ctx)
    if snap is None:
        return AccessResult(Phrase("cant_read", "I can't read this window right now."))
    types = NAV_KINDS.get(kind) or INTERACTIVE
    items = [e for e in snap.elements if e.control_type in types]
    plural = KIND_PLURALS.get(kind, "items")
    if not items:
        return AccessResult(Phrase("none_of_kind", "There are no {kinds} in this window.",
                                   kinds=Phrase(f"kinds_{_pid(plural)}", plural)))
    if snap.window_title != s.nav_title:  # a new window or page: start from the top
        s.nav_title, s.nav_index = snap.window_title, {}
    i = s.nav_index.get(kind)
    if direction == "first":
        i = 0
    elif direction == "last":
        i = len(items) - 1
    elif direction == "previous":
        i = len(items) - 1 if i is None else i - 1
    else:
        i = 0 if i is None else i + 1
    if i < 0 or i >= len(items):
        edge = "first" if i < 0 else "last"
        i = max(0, min(i, len(items) - 1))
        s.nav_index[kind] = i
        return AccessResult(Phrase(f"nav_{edge}", "That was the " + edge + " {kind}. {what}, {i} of {n}.",
                                   kind=kind_word(kind), what=describe(items[i]), i=i + 1, n=len(items)))
    s.nav_index[kind] = i
    el = items[i]
    s.current = el
    if ctx.desktop is not None and ctx.reader is not None and hasattr(ctx.desktop, "focus_control"):
        ctx.desktop.focus_control(ctx.reader.get_control(el.id))
    hint = Phrase("click_it_hint", "Say 'click it' to open it.") if kind in ("link", "button", "tab", "menu item") else ""
    return AccessResult(Phrase.join([Phrase("nav_at", "{what}, {i} of {n}.", what=describe(el), i=i + 1, n=len(items)),
                                     hint]))


def _where(cmd: AccessCommand, ctx: AccessContext, s: AccessSession) -> AccessResult:
    snap = _capture(ctx)
    focused = None
    if ctx.reader is not None and hasattr(ctx.reader, "focused_element"):
        try:
            focused = ctx.reader.focused_element()
        except Exception:
            focused = None
    return AccessResult(where_am_i(snap or ScreenSnapshot(""), focused))


def _shortcut(cmd: AccessCommand, ctx: AccessContext, s: AccessSession) -> AccessResult:
    name = cmd.args.get("name", "")
    if ctx.desktop is None or not hasattr(ctx.desktop, "hotkey"):
        return AccessResult(Phrase("no_shortcuts", "I can't use keyboard shortcuts on this computer right now."))
    hwnd = getattr(ctx.reader, "last_hwnd", None)
    if not ctx.desktop.hotkey(name, hwnd):
        return AccessResult(Phrase("shortcut_failed", "That shortcut didn't work in this window."))
    s.clear_numbers()
    if name == "save" and hwnd:
        return AccessResult(_check_saved(hwnd))
    return AccessResult(shortcut_reply(name))


def _check_saved(hwnd: int, wait_s: float = 0.8) -> Phrase:
    """Don't say "Saved." on faith: Notepad may ask "Save as Markdown?" or open the Save as window."""
    try:
        from src.actions import desktop as dk

        time.sleep(wait_s)
        front = dk.foreground_hwnd()
        if front and front != hwnd:
            return Phrase("save_window", "A save window opened. Say 'where am I' to hear it, or 'show numbers'.")
        if (dk.window_title(hwnd) or "").lstrip().startswith("*"):
            return Phrase("not_saved", "I pressed save, but it doesn't look saved yet. Say 'where am I' to check.")
    except Exception as exc:
        log.debug("save check failed: %s", exc)
    return shortcut_reply("save")


# --------------------------------------------------------------------------- headings (NVDA H / 1-6)
HEADINGS_READ = 10  # headings read out by "list the headings"
SECTION_CHARS = 600


def heading_label(h: Any) -> Phrase:
    return Phrase("heading_level", "{name}, heading level {level}", name=h.name, level=h.level) if h.level \
        else Phrase("heading", "{name}, heading", name=h.name)


def _which(level: Any) -> Phrase:
    return Phrase("which_level", "level {level} heading", level=level) if level else Phrase("which_heading", "heading")


def _read_heads(ctx: AccessContext, s: AccessSession) -> list[Any] | None:
    """The page's headings (fresh read: the page may have changed). None = this reader can't."""
    reader = ctx.reader
    if reader is None or not hasattr(reader, "headings"):
        return None
    heads = list(reader.headings() or [])
    names = [h.name for h in heads]
    if names != [h.name for h in s.headings]:  # new page or it changed: stay on the same heading if it's there
        current = s.headings[s.heading_index].name if 0 <= s.heading_index < len(s.headings) else None
        s.heading_index = names.index(current) if current in names else -1
    s.headings = heads
    return heads


def _heading(cmd: AccessCommand, ctx: AccessContext, s: AccessSession) -> AccessResult:
    heads = _read_heads(ctx, s)
    if heads is None:
        return AccessResult(Phrase("no_heading_reader", "I can't read headings in this window."))
    if not heads:
        return AccessResult(Phrase("no_headings_hint", "There are no headings on this page. "
                                   "Say 'where am I' or 'read the page' instead."))
    level, direction = cmd.args.get("level"), cmd.args.get("dir", "next")
    pool = [i for i, h in enumerate(heads) if level is None or h.level == level]
    which = _which(level)
    if not pool:
        return AccessResult(Phrase("no_level_headings", "There are no level {level} headings on this page.", level=level))
    cur = s.heading_index
    if direction == "first":
        i = pool[0]
    elif direction == "last":
        i = pool[-1]
    elif direction == "previous":
        before = [p for p in pool if p < cur]
        if not before:
            return AccessResult(Phrase("heading_none_before", "There's no {which} before this one.", which=which)
                                if cur >= 0 else Phrase("heading_top", "You're at the top. Say 'next {which}' to start.",
                                                        which=which))
        i = before[-1]
    else:
        after = [p for p in pool if p > cur]
        if not after:
            return AccessResult(Phrase("heading_last", "That was the last {which}. Say 'previous {which}' to go back.",
                                       which=which))
        i = after[0]
    s.heading_index = i
    h = heads[i]
    if ctx.desktop is not None and hasattr(ctx.desktop, "show_control") and hasattr(ctx.reader, "heading_control"):
        ctx.desktop.show_control(ctx.reader.heading_control(h.id))
    reply: list[Any] = [Phrase("heading_at", "{label}. {i} of {n}.", label=heading_label(h), i=pool.index(i) + 1,
                               n=len(pool))]
    if not s.heading_hint_given:
        s.heading_hint_given = True
        reply.append(Phrase("section_hint", "Say 'read this section' to hear what's under it."))
    return AccessResult(Phrase.join(reply))


def _headings(cmd: AccessCommand, ctx: AccessContext, s: AccessSession) -> AccessResult:
    heads = _read_heads(ctx, s)
    if heads is None:
        return AccessResult(Phrase("no_heading_reader", "I can't read headings in this window."))
    if not heads:
        return AccessResult(Phrase("no_headings", "There are no headings on this page."))
    listed = Phrase.join([Phrase("level_name", "Level {level}, {name}", level=h.level, name=h.name) if h.level
                          else h.name for h in heads[:HEADINGS_READ]], ". ")
    n = len(heads)
    more = Phrase("and_more", "And {n} more.", n=n - HEADINGS_READ) if n > HEADINGS_READ else ""
    count = Phrase("headings_one", "This page has 1 heading.") if n == 1 \
        else Phrase("headings_many", "This page has {n} headings.", n=n)
    return AccessResult(Phrase.join([count, Phrase("listed", "{listed}.", listed=listed), more,
                                     Phrase("headings_hint", "Say 'next heading' to move through them, "
                                            "or 'heading level 2' to jump by level.")]))


def _section(cmd: AccessCommand, ctx: AccessContext, s: AccessSession) -> AccessResult:
    if not (0 <= s.heading_index < len(s.headings)):
        return AccessResult(Phrase("section_first", "Go to a heading first, by saying 'next heading'. "
                                   "Then say 'read this section'."))
    h = s.headings[s.heading_index]
    nxt = s.headings[s.heading_index + 1].name if s.heading_index + 1 < len(s.headings) else None
    snap = _capture(ctx)
    text = " ".join(((snap.page_text if snap else "") or "").split())
    start = text.lower().find(h.name.lower())
    if start < 0:
        return AccessResult(Phrase("section_unseen", "I can't see the text under {name} right now. "
                                   "Say 'read the page' to hear everything.", name=h.name))
    body = text[start + len(h.name):]
    if nxt:
        end = body.lower().find(nxt.lower())
        body = body[:end] if end >= 0 else body
    body = body.strip(" .:-")
    if not body:
        return AccessResult(Phrase("section_empty", "There's no text under {name}. Say 'next heading' to keep going.",
                                   name=h.name))
    rest: Any = ""
    if len(body) > SECTION_CHARS:
        body = body[:SECTION_CHARS].rsplit(" ", 1)[0] + "..."
        rest = Phrase("section_rest", "Say 'read the page' for the rest.")
    return AccessResult(Phrase.join([Phrase("section_under", "Under {name}: {body}", name=h.name, body=body), rest]))


_HANDLERS = {
    "show_numbers": _show_numbers, "more_numbers": _more_numbers, "hide_numbers": _hide_numbers,
    "pick": _pick, "activate": _activate, "nav": _nav, "where": _where, "shortcut": _shortcut,
    "heading": _heading, "headings": _headings, "section": _section,
}
