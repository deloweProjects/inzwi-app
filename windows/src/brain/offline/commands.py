"""Deterministic command set (plan §5.2): instant, never wrong, works offline and online.

    cmd = match(text, language)          # Command | None   (None -> intents / agent handle it)
    res = run(cmd, ctx)                  # CommandResult
    offline_help(language)               # what to say when offline and nothing matched
    mode_announcement(mode, language)    # "I've lost the internet..." / "We're back online."

``text`` is English when the language bridge translated it; when it couldn't (offline), raw Shona /
Ndebele is matched against closed phrase tables with fuzzy matching (a closed vocabulary is far more
robust than open Shona transcription). Replies for fixed phrases come back already in the user's
language (``CommandResult.reply_language`` set); replies carrying screen content are English
(``reply_language`` None) so the bridge may translate them online.

Shona / Ndebele phrases are first drafts: have a native speaker review them before the demo.
"""

from __future__ import annotations

import datetime as _dt
import difflib
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from src.control.offline import access
from src.language.access_phrases import render as render_phrase
from src.language.offline_commands import MONTHS, ND_FIXED, ND_SLOTS, PHRASES, SN_FIXED, SN_SLOTS, WEEKDAYS
from src.control.offline.files import SEARCH_FOLDERS, find_files, known_folder, list_folder, open_path  # noqa: F401
from src.control.offline.system import battery_status, send_volume_key, wifi_status  # noqa: F401
from src.control.offline.windows import close_window, window_titles
from src.core import netstate, prompts
from src.core.contracts import ActionPlan, LanguageMode, ModelTier, RiskLevel, ScreenSnapshot

log = logging.getLogger("inzwi.commands")

EN, SN, ND = LanguageMode.EN, LanguageMode.SN, LanguageMode.ND


# =========================================================================== data types
@dataclass
class Command:
    kind: str
    args: dict[str, Any] = field(default_factory=dict)
    needs_screen: bool = False
    language: LanguageMode = EN


@dataclass
class CommandContext:
    reader: Any = None
    executor: Any = None
    desktop: Any = None
    voice: Any = None
    hud: Any = None
    language: LanguageMode = EN
    last_reply: str = ""
    stop: Callable[[], None] | None = None
    sight: Any = None  # src.sight.Sight: Inzwi's eyes (camera / screen pictures)
    models: Any = None  # src.providers.Providers: which AI model does each job (changed by voice)


@dataclass
class CommandResult:
    reply: str
    pending: ActionPlan | None = None          # click held by the Safety Lock -> main._enter_safety_lock
    new_language: LanguageMode | None = None
    handled: bool = True                       # False -> main falls through to intents / agent
    reply_language: LanguageMode | None = None  # None = English (translate); set = speak as is


# =========================================================================== phrases
# Phrase tables (EN / Shona / Ndebele) live in src/language/offline_commands.py.


def say(phrase_id: str, language: LanguageMode, /, **kw: Any) -> tuple[str, LanguageMode | None]:
    """(text, reply_language) for a fixed phrase in the user's language."""
    table = PHRASES[phrase_id]
    lang = language if language in table else EN
    return table[lang].format(**kw), (None if lang is EN else lang)


def _set_mode(name: str, ctx: CommandContext) -> CommandResult:
    """Switch access mode (the app applies it: window to the corner, reading on or off)."""
    if name == "which":
        return _r("profile_which", ctx, mode=MODE_NAMES.get(access.PROFILE.name, access.PROFILE.name))
    if name not in access.PROFILES:
        return CommandResult("", handled=False)
    access.PROFILE.set(name)
    return _r(f"profile_{name}", ctx)


def ask_hands_on(language: LanguageMode) -> tuple[str, LanguageMode | None]:
    """The user started moving the mouse: ask whether they want to drive. A yes switches to hybrid."""
    STATE.ask("profile", name=access.HYBRID)
    return say("hands_on_ask", language)


def offline_help(language: LanguageMode) -> str:
    return say("offline_help", language)[0]


def mode_announcement(mode: str, language: LanguageMode, reason: str = "") -> str:
    """Spoken once per mode change. MINIMAL is always English: only the Windows voice is left.
    ``reason="credit"``: offline because the AI ran out of credit, not because the internet went."""
    if mode != "full" and reason == "credit":
        return prompts.localized(prompts.BUDGET_REPLIES, language)
    if mode == "full":
        return say("mode_full", language)[0]
    if mode == "basic":
        return say("mode_basic", language)[0]
    return ("I'm offline and my voice models aren't available, so I'm using the basic Windows voice. "
            "Type commands in the box, or say 'help'.")


# =========================================================================== matching
_POLITE = r"(?:please|kindly|can you|could you|would you|will you|i want you to|i'd like you to|hey inzwi|inzwi|ok inzwi|okay)"
_KEYS = r"enter|return|tab|escape|esc|backspace|delete|space|up|down|left|right|page up|page down|pageup|pagedown|home|end|f5"
_ORDINALS = {"first": 0, "1st": 0, "one": 0, "1": 0, "second": 1, "2nd": 1, "two": 1, "2": 1,
             "third": 2, "3rd": 2, "three": 2, "3": 2}
_FOLDERS = {"documents": "Documents", "document": "Documents", "downloads": "Downloads",
            "download": "Downloads", "desktop": "Desktop"}


def normalize(text: str) -> str:
    t = (text or "").lower().replace("’", "'")
    t = re.sub(r"[^\w\s'.-]", " ", t)
    t = re.sub(r"(?<!\w)[.](?!\w)", " ", t)  # sentence dots, keep file.ext
    t = re.sub(r"\s+", " ", t).strip(" .")
    for _ in range(2):
        t = re.sub(rf"^(?:{_POLITE})\s+", "", t)
        t = re.sub(r"\s+(?:please|for me|now|thanks|thank you)$", "", t)
    return t.strip()


# (kind, regex) - full matches on the normalized text, checked in order
_EN_PATTERNS: list[tuple[str, str]] = [
    # Sight (camera): light and colour work offline; describing and reading need the internet.
    ("sight_light", r"(?:is|are) the lights? on|is it (?:dark|bright)(?: in here)?|how (?:bright|dark) is it(?: in here)?"),
    ("sight_colour", r"(?:what|which) colou?r is (?:this|it|that)(?: \w+)?"),
    ("sight_read", r"read (?:this|it|that) (?:with|using|through) the camera|read (?:the |this )?(?:paper|letter|label|sign|page|document) (?:in front of me|i'm holding)|what does (?:this|the) (?:paper|letter|label|sign) say"),
    # Choosing AI models by voice (src/providers); the words live in language/model_commands.py.
    ("models_info", r"what models are you using|which (?:ai )?models? (?:are you using|do you use)|what ai are you using|"
                    r"(?:tell me |what are )?(?:the |my |your )?model settings"),
    ("models_auto", r"let caimex (?:choose|decide|pick)(?: the models)?|use (?:the )?automatic models?|"
                    r"(?:go|switch) (?:back )?to automatic(?: models)?|use auto(?:matic)? mode"),
    ("models_custom", r"use my (?:own )?models(?: again)?|(?:go|switch) (?:back )?to (?:my |custom )models"),
    ("models_reset", r"reset (?:the |all |my )?models?(?: settings)?"),
    ("models_voice", r"use (?:the )?(?P<voice>windows|kokoro|natural|meta|mms) voice(?: when (?:i'm |we're )?offline)?"),
    ("models_offline_chat", r"use (?:a |the )?local model (?:when|for) (?:i'm |we're |you're )?offline|"
                            r"use ollama (?:when|for) offline(?: chat)?"),
    ("models_commands_only", r"(?:stop using|don't use|turn off) (?:the )?local model"),
    ("models_use", r"use (?P<provider>caimex|open ?ai|open ?router|ollama) for (?P<task>[a-z ]+?)"
                   r"(?: with (?:the )?(?:model )?(?P<model>[\w./:-]+))?"),
    ("sight_more", r"read on|keep reading|continue reading|read more|read the next part"),
    ("sight_find", r"(?:is there|do you see|can you see|find) (?:a |an |the |my )?(?P<thing>.+?) in front of me"),
    ("sight", r"what(?:'s| is) in front of me|what am i (?:looking at|holding)|look (?:through|with) the camera|"
              r"(?:use|open) the camera|what do you see|describe (?:what you see|the room|what's in front of me)|"
              r"describe (?:my |the )?(?:surroundings|room|place|area)|describe (?:where i am|what's around me)|"
              r"what(?:'s| is) around me|what(?:'s| is) near me|look around(?: for me)?|where am i physically"),
    ("stop", r"stop|stop talking|stop it|be quiet|quiet|shut up|silence|enough|that's enough|hush"),
    ("repeat", r"repeat|repeat that|repeat it|say (?:that|it) again|what did you say|come again|pardon|sorry what"),
    ("help", r"help|help me|what can you do|what can i say|what can i ask|list (?:the )?commands|commands"),
    ("confirm", r"confirm|confirm it"),
    ("cancel", r"cancel|cancel it"),
    ("time", r"(?:what's|what is) the time|what time is it|tell me the time|the time|time|current time"),
    ("date", r"(?:(?:what's|what is) (?:the |today's )?date|what day is (?:it|today)|today's date|the date|date|what's today)"
             r"(?: today)?"),
    ("battery", r"battery|battery level|battery status|how much battery(?: is left| do i have)?|"
                r"(?:what's|what is|check) (?:my |the )?battery(?: level)?|how's (?:my |the )?battery"),
    ("volume_up", r"(?:turn )?(?:the )?volume up|turn up the volume|louder|increase (?:the )?volume"),
    ("volume_down", r"(?:turn )?(?:the )?volume down|turn down the volume|quieter|softer|lower (?:the )?volume|decrease (?:the )?volume"),
    ("mute", r"mute|unmute|mute (?:the )?(?:sound|volume)|unmute (?:the )?(?:sound|volume)"),
    ("wifi", r"wi-?fi|wi-?fi status|(?:am i|are we) (?:online|connected)|is (?:the )?(?:internet|wi-?fi) (?:on|working|connected)|"
             r"internet status|network status|check (?:the )?(?:wi-?fi|internet|connection)"),
    ("whats_open", r"(?:what's|what is|what are) open|what windows are open|which (?:apps|windows|programs) are open|"
                   r"list (?:the |all )?(?:open )?windows|what apps are running"),
    ("read_title", r"read (?:the )?(?:window )?title|which window am i in|what window is this|where am i|what app is this|"
                   r"(?:what's|what is) the title"),
    ("focused", r"(?:what's|what is) focused|what has focus|where is the focus|what am i on|what is selected"),
    ("read_screen", r"read (?:the |this |my )?(?:screen|page|window)|read (?:it )?(?:all|everything)|read out the (?:screen|page)"),
    ("list_buttons", r"(?:list|read|what are|tell me) (?:the |all )?(?:the )?buttons|what buttons are there|which buttons"),
    ("list_links", r"(?:list|read|what are|tell me) (?:the |all )?(?:the )?links|what links are there|which links"),
    ("next", r"next|next item|next one|go to (?:the )?next(?: item)?"),
    ("previous", r"previous|previous item|previous one|go to (?:the )?previous(?: item)?|last item"),
    ("scroll", r"scroll (?P<dir>up|down)(?: a bit| more| please)?|(?P<dir2>page) (?P<pd>up|down)"),
    ("press_key", rf"(?:press|hit|push) (?:the )?(?P<key>(?:(?:control|ctrl|alt|shift|windows)(?: plus)? )*(?:{_KEYS}|f\d{{1,2}})|"
                  r"(?:(?:control|ctrl|alt|shift|windows)(?: plus)? )+[a-z0-9])(?: key)?"),
    ("open_folder", r"open (?:my |the )?(?P<folder>documents?|downloads?|desktop)(?: folder)?"),
    ("open_result", r"open (?:the )?(?P<ord>first|second|third|1st|2nd|3rd)(?: one| file| result)?|open (?:file |result )?number (?P<num>one|two|three|1|2|3)"),
    ("find_file", r"(?:find|search for|look for|locate) (?:a |the |my )?(?:file|document)s? (?:called |named )?(?P<name>.+)|"
                  r"(?:find|locate) (?P<name2>[\w' -]+\.\w{2,4})|"
                  # "find my electronics practical report": personal ("my") + a document-type noun, so
                  # "find the apply button" / "find out ..." still go to the agent.
                  r"(?:find|search for|look for|locate) my (?P<name3>[\w' -]*?(?:report|assignment|essay|notes|"
                  r"thesis|dissertation|cv|resume|letter|presentation|slides|spreadsheet|pdf|homework|project))"),
    ("close_window", r"close (?:this|the|current) (?:window|app|program)|close it|close window"),
    ("close_app", r"(?:close|quit|exit) (?:the )?(?P<app>.+?)(?: app| window| program)?"),
    ("switch_app", r"(?:switch to|go to|focus|bring up) (?:the )?(?P<app>.+?)(?: app| window)?"),
    ("open_app", r"(?:open|launch|start|run) (?:the |up )?(?P<app>.+?)(?: app| program)?"),
    ("type", r"(?:type|write|enter the text|type in) (?P<text>.+)"),
    ("click", r"(?:click|click on|press|tap|select|choose|activate|open the link|follow the link) (?:on )?(?:the )?"
              r"(?P<name>.+?)(?: button| link| tab| menu| item| option)?"),
]
# Only when CAIMEx is down: online these deserve the agent (summaries are better than raw text).
_EN_OFFLINE_ONLY: list[tuple[str, str]] = [
    ("read_screen", r"(?:what's|what is) on (?:the |my |this )?(?:screen|page)|summari[sz]e (?:this |the )?(?:page|screen)|"
                    r"what do you see|describe (?:the |this )?(?:screen|page)"),
]

# Shona / Ndebele command words: src/language/offline_commands.py (SN_FIXED, SN_SLOTS, ND_FIXED, ND_SLOTS).
_FIXED_TO_COMMAND = {
    "scroll_down": ("scroll", {"dir": "down"}), "scroll_up": ("scroll", {"dir": "up"}),
    "open_documents": ("open_folder", {"folder": "Documents"}),
    "open_downloads": ("open_folder", {"folder": "Downloads"}),
    "open_desktop": ("open_folder", {"folder": "Desktop"}),
    "mode_hybrid": ("mode", {"name": access.HYBRID}), "mode_smart": ("mode", {"name": access.SMART}),
    "mode_quiet": ("mode", {"name": access.QUIET}), "mode_which": ("mode", {"name": "which"}),
    "mode_reader": ("mode", {"name": access.READER}), "mode_voice_access": ("mode", {"name": access.VOICE_ACCESS}),
    "show_numbers": ("access", {"cmd": access.AccessCommand("show_numbers")}),
    "more_numbers": ("access", {"cmd": access.AccessCommand("more_numbers")}),
    "hide_numbers": ("access", {"cmd": access.AccessCommand("hide_numbers")}),
    "activate": ("access", {"cmd": access.AccessCommand("activate")}),
    **{f"key_{n}": ("access", {"cmd": access.AccessCommand("shortcut", {"name": n})})
       for n in ("save", "new_tab", "copy", "paste", "undo", "select_all")},
}
MODE_NAMES = {access.QUIET: "quiet", access.VOICE_ACCESS: "voice access", access.READER: "screen reader",
              access.HYBRID: "hybrid", access.SMART: "smart"}
FUZZY_MIN = 0.8
SCREEN_KINDS = {"read_screen", "list_buttons", "list_links", "next", "previous", "click", "focused"}
# Online the agent does these better (it understands the page, verifies the click, plans follow-ups):
# they are deterministic commands only while CAIMEx is down.
OFFLINE_ONLY_KINDS = {"read_screen", "click", "type"}


def _cmd(kind: str, args: dict[str, Any], language: LanguageMode) -> Command:
    kind, extra = _FIXED_TO_COMMAND.get(kind, (kind, {}))
    return Command(kind, {**extra, **args}, needs_screen=kind in SCREEN_KINDS, language=language)


def _match_closed(t: str, fixed: dict[str, list[str]], slots: list[tuple[str, tuple[str, ...]]],
                  language: LanguageMode) -> Command | None:
    scores: dict[str, float] = {}
    for kind, phrases in fixed.items():
        for p in phrases:
            r = 1.0 if t == p else difflib.SequenceMatcher(None, t, p).ratio()
            if len(p) <= 5 and t != p:
                r = 0.0 if r < 0.9 else r  # short words must be (nearly) exact
            scores[kind] = max(scores.get(kind, 0.0), r)
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True) + [("", 0.0), ("", 0.0)]
    best_kind, best = ranked[0]
    # A looser match was tried for the offline Shona recogniser's slips ("imbuva ye" for "inguva
    # yei") and dropped: it also turned "ndiri kufara" (I'm happy) into "where am I".
    if best >= FUZZY_MIN:
        return _cmd(best_kind, {}, language)
    words = t.split()
    for kind, verbs in slots:
        for verb in sorted(verbs, key=len, reverse=True):
            vw = verb.split()
            head = " ".join(words[:len(vw)])
            rest = " ".join(words[len(vw):]).strip()
            if rest and difflib.SequenceMatcher(None, head, verb).ratio() >= 0.85:
                arg = {"open_app": "app", "close_app": "app", "switch_app": "app", "press_key": "key",
                       "click": "name", "type": "text", "find_file": "name"}[kind]
                if kind == "switch_app" and verb.endswith("ku"):
                    rest = re.sub(r"^ku", "", rest)
                if arg == "app" and not _app_ok(rest):
                    continue  # "vhura peji" is not an app: the agent handles it
                return _cmd(kind, {arg: rest}, language)
    return None


def _app_ok(name: str) -> bool:
    from src.actions.desktop import resolve_app

    return resolve_app(name) is not None


def match(text: str, language: LanguageMode = EN) -> Command | None:
    """Deterministic command for ``text`` or None (then intents / the agent handle it)."""
    cmd = _match(text, language)
    if cmd is not None and cmd.kind in OFFLINE_ONLY_KINDS and not netstate.CAIMEX.is_down:
        return None
    return cmd


def _match(text: str, language: LanguageMode) -> Command | None:
    t = normalize(text)
    if not t:
        return None
    # A yes / no to the question the last offline reply asked ("Shall I read out what's in it?").
    if STATE.question_open():
        if re.fullmatch(_YES, t):
            return _cmd("answer_yes", {}, language)
        if re.fullmatch(_NO, t):
            return _cmd("answer_no", {}, language)
    # Switching access mode: "hybrid mode", "let me use the computer", "you take over", "be quiet".
    mode = access.match_profile(text)
    if mode is not None:
        return _cmd("mode", {"name": mode}, language)
    # The accessibility layer (Voice Access + NVDA hybrid) first: numbers, quick navigation,
    # "where am I", shortcuts.
    acc = access.match(text, ACCESS.numbers_showing)
    if acc is not None:
        return _cmd("access", {"cmd": acc}, language)
    try:
        from src.brain.offline.intents import match_intent

        if match_intent(text) is not None:
            return None  # language switch, mail, quick-launch sites: intents.py owns those
    except Exception:  # pragma: no cover
        pass
    patterns = _EN_PATTERNS + (_EN_OFFLINE_ONLY if netstate.CAIMEX.is_down else [])
    for kind, rx in patterns:
        m = re.fullmatch(rx, t)
        if not m:
            continue
        g = {k: v for k, v in m.groupdict().items() if v}
        if kind in ("open_app", "close_app", "switch_app"):
            if not _app_ok(g.get("app", "")):
                continue  # "open the second email" etc. -> not an app: let the agent handle it
        if kind == "click" and re.search(r"\b(and|then|after)\b", g.get("name", "")):
            continue  # compound request: the agent plans it
        if kind == "scroll":
            g = {"dir": g.get("dir") or g.get("pd")}
        if kind == "find_file":
            g = {"name": (g.get("name") or g.get("name2") or g.get("name3") or "").strip()}
        if kind == "type":  # keep the user's capitalisation
            raw = re.search(r"(?i)\b(?:type in|type|write|enter the text)\s+(.+)$", (text or "").strip())
            if raw:
                body = re.sub(r"(?i)\s+(?:please|for me)[.!]?$", "", raw.group(1))
                # A short "type hello" loses the full stop speech recognition adds; a dictated
                # sentence keeps it (the live test lost the paragraph's last full stop).
                g = {"text": body if len(body.split()) >= 5 else body.rstrip(".!")}
        if kind == "open_result":
            g = {"index": _ORDINALS.get(g.get("ord") or g.get("num") or "first", 0)}
        if kind == "open_folder":
            g = {"folder": _FOLDERS.get(g["folder"], "Documents")}
        return _cmd(kind, g, language)
    if language in (SN, ND):
        fixed, slots = (SN_FIXED, SN_SLOTS) if language is SN else (ND_FIXED, ND_SLOTS)
        found = _match_closed(t, fixed, slots, language)
        if found is not None and found.kind == "type":
            # "nyora Nhasi ndaedza Inzwi." types what was said, capitals and full stop included
            verbs = "|".join(re.escape(v) for k, vs in slots if k == "type" for v in sorted(vs, key=len, reverse=True))
            raw = re.search(rf"(?i)^\W*(?:{verbs})\s+(.+)$", (text or "").strip())
            if raw:
                body = raw.group(1).strip()
                found.args["text"] = body if len(body.split()) >= 5 else body.rstrip(".!")
        return found
    return None


# =========================================================================== state between commands
@dataclass
class _State:
    snapshot: ScreenSnapshot | None = None
    cursor: int = -1
    files: list[Path] = field(default_factory=list)
    question: tuple[str, dict] | None = None  # what the last reply offered to do, answered by yes / no
    question_at: float = 0.0

    def ask(self, kind: str, **args: Any) -> None:
        self.question, self.question_at = (kind, args), time.monotonic()

    def question_open(self) -> bool:
        return self.question is not None and time.monotonic() - self.question_at < QUESTION_TTL_S


STATE = _State()
ACCESS = access.AccessSession()  # numbers shown / navigation position for the access layer
QUESTION_TTL_S = 90.0
_YES = r"(?:yes|yeah|yep|yup|sure|ok(?:ay)?|please|please do|yes please|go ahead|do it|hongu|ehe|yebo)(?: please)?"
_NO = r"(?:no|nope|no thanks|not now|don't|kwete|aiwa|hatshi)"


# =========================================================================== device helpers
# They live in src/control/offline; imported here by name so tests can patch them on this module.
# =========================================================================== running commands
def _snapshot(ctx: CommandContext, fresh: bool = True) -> ScreenSnapshot | None:
    if ctx.reader is None:
        return None
    if fresh or STATE.snapshot is None:
        try:
            STATE.snapshot = ctx.reader.capture()
            STATE.cursor = -1
        except Exception as exc:
            log.warning("screen capture failed: %s", exc)
            return None
    return STATE.snapshot


def _best_element(snap: ScreenSnapshot, name: str) -> Any | None:
    want = name.lower().strip()
    best, score = None, 0.0
    for el in snap.elements:
        have = (el.name or "").lower()
        if not have or el.is_sensitive:
            continue
        s = difflib.SequenceMatcher(None, want, have).ratio()
        if want == have:
            s = 2.0
        elif want in have or have in want:
            s = max(s, 0.85 if len(want) >= 3 else s)
        if s > score:
            best, score = el, s
    return best if score >= 0.6 else None


def _describe(el: Any) -> str:
    kind = re.sub(r"Control$", "", el.control_type or "").lower() or "item"
    return f"{el.name}, {kind}"


def _r(phrase_id: str, ctx: CommandContext, /, **kw: Any) -> CommandResult:
    text, lang = say(phrase_id, ctx.language, **kw)
    return CommandResult(text, reply_language=lang)


def _target_hwnd(ctx: CommandContext) -> int | None:
    return getattr(ctx.reader, "last_hwnd", None)


def run(cmd: Command, ctx: CommandContext) -> CommandResult:
    """Execute ``cmd``. Never raises: failures become a spoken reply."""
    try:
        return _run(cmd, ctx)
    except Exception as exc:
        log.exception("offline command %s failed", cmd.kind)
        return CommandResult(f"Sorry, that didn't work: {exc}", handled=True)


def _run(cmd: Command, ctx: CommandContext) -> CommandResult:  # noqa: C901 - a flat dispatch table
    k, a = cmd.kind, cmd.args
    if k == "stop":
        if ctx.stop is not None:
            ctx.stop()
        elif ctx.voice is not None:
            ctx.voice.stop_speaking()
        return CommandResult("", reply_language=ctx.language)
    if k == "repeat":
        return CommandResult(ctx.last_reply, reply_language=ctx.language) if ctx.last_reply else _r("nothing_to_repeat", ctx)
    if k == "help":
        return _r("help", ctx)
    if k in ("confirm", "cancel"):
        return _r("nothing_pending", ctx)  # main answers a real pending Safety Lock before we run
    if k == "time":
        now = _dt.datetime.now()
        t = now.strftime("%I:%M %p").lstrip("0") if ctx.language is EN else now.strftime("%H:%M")
        return _r("time", ctx, time=t)
    if k == "date":
        now = _dt.date.today()
        lang = ctx.language if ctx.language in WEEKDAYS else EN
        return _r("date", ctx, weekday=WEEKDAYS[lang][now.weekday()], day=now.day,
                  month=MONTHS[lang][now.month - 1], year=now.year)
    if k.startswith("sight"):
        return _run_sight(cmd, ctx)
    if k.startswith("models_"):
        return _run_models(cmd, ctx)
    if k == "battery":
        pct, charging = battery_status()
        if pct is None:
            return _r("no_battery", ctx)
        return _r("battery", ctx, pct=pct, charging=say("charging", ctx.language)[0] if charging else "")
    if k in ("volume_up", "volume_down", "mute"):
        send_volume_key(k)
        return _r(k, ctx)
    if k == "wifi":
        connected, ssid = wifi_status()
        if connected is None:
            return _r("wifi_unknown", ctx)
        return _r("wifi_on", ctx, ssid=ssid) if connected else _r("wifi_off", ctx)
    if k == "open_folder":
        folder = a.get("folder", "Documents")
        path = known_folder(folder)
        open_path(path)
        STATE.ask("list_folder", path=path, name=folder)  # the reply asks "Shall I read out what's in it?"
        return _r("folder_open", ctx, name=folder)
    if k == "answer_yes":
        return _answer_question(ctx)
    if k == "answer_no":
        STATE.question = None
        return _r("okay", ctx)
    if k == "mode":
        return _set_mode(a.get("name", ""), ctx)
    if k == "access":
        res = access.run(a["cmd"], access.AccessContext(ctx.reader, ctx.executor, ctx.desktop), ACCESS)
        return CommandResult(res.reply, pending=res.pending, handled=res.handled)
    if k == "find_file":
        STATE.files = find_files(a.get("name", ""), roots=[known_folder(n) for n in SEARCH_FOLDERS])
        if not STATE.files:
            return _r("no_files", ctx, name=a.get("name", ""))
        names = "; ".join(p.name for p in STATE.files[:3])
        return _r("files_found", ctx, n=len(STATE.files), names=names)
    if k == "open_result":
        i = int(a.get("index", 0))
        if not STATE.files or i >= len(STATE.files):
            return _r("no_results", ctx)
        open_path(STATE.files[i])
        return _r("file_opened", ctx, name=STATE.files[i].name)
    if k in ("open_app", "close_app", "switch_app", "close_window", "whats_open", "read_title"):
        return _run_window(cmd, ctx)
    if k in ("read_screen", "list_buttons", "list_links", "next", "previous", "focused"):
        return _run_reading(cmd, ctx)
    if k in ("click", "type", "press_key", "scroll"):
        return _run_acting(cmd, ctx)
    return CommandResult("", handled=False)


def _answer_question(ctx: CommandContext) -> CommandResult:
    question, STATE.question = STATE.question, None
    if question is None:
        return CommandResult("", handled=False)
    kind, args = question
    if kind == "profile":
        return _set_mode(args.get("name", access.HYBRID), ctx)
    if kind == "list_folder":
        items = list_folder(args["path"])
        if not items:
            return _r("folder_empty", ctx, name=args.get("name", ""))
        STATE.files = [p for p in items if p.is_file()] or items
        names = "; ".join(p.name + (" folder" if p.is_dir() else "") for p in items)
        return _r("folder_items", ctx, n=len(items), names=names)
    return CommandResult("", handled=False)


def _run_window(cmd: Command, ctx: CommandContext) -> CommandResult:
    from src.actions import desktop as dk

    k, a = cmd.kind, cmd.args
    if k == "open_app":
        spec = dk.resolve_app(a.get("app", ""))
        label = spec.key.capitalize() if spec else a.get("app", "")
        hwnd = ctx.desktop.launch_or_focus(spec.key) if (spec and ctx.desktop) else None
        if hwnd and ctx.reader is not None and hasattr(ctx.reader, "set_target"):
            ctx.reader.set_target(hwnd)
        if hwnd:
            # Say which document is in front: an app that was already open may be showing a real
            # file, and the user must know before typing into it.
            page = access.split_title(dk.window_title(hwnd) or "")[1]
            page = render_phrase(page, ctx.language) or page  # "(not saved yet)" in the user's language
            if page:
                label = _r("app_on_page", ctx, app=label, page=page).reply
        return _r("opened" if hwnd else "open_failed", ctx, label=label)
    if k == "switch_app":
        spec = dk.resolve_app(a.get("app", ""))
        hwnd = ctx.desktop.find_window(spec) if (spec and ctx.desktop) else None
        if not hwnd:
            return _r("not_running", ctx, label=spec.key.capitalize() if spec else a.get("app", ""))
        ctx.desktop.focus(hwnd)
        if ctx.reader is not None and hasattr(ctx.reader, "set_target"):
            ctx.reader.set_target(hwnd)
        return _r("switched", ctx, label=dk.window_title(hwnd) or spec.key.capitalize())
    if k in ("close_app", "close_window"):
        if k == "close_app":
            spec = dk.resolve_app(a.get("app", ""))
            hwnd = ctx.desktop.find_window(spec) if (spec and ctx.desktop) else None
            label = spec.key.capitalize() if spec else a.get("app", "")
            if not hwnd:
                return _r("not_running", ctx, label=label)
        else:
            hwnd = _target_hwnd(ctx)
            if not hwnd:
                return _r("no_window", ctx)
            label = dk.window_title(hwnd) or "the window"
        close_window(hwnd)  # the app asks to save unsaved work itself
        return _r("closed", ctx, label=label)
    if k == "whats_open":
        titles = open_window_titles(ctx)
        return _r("windows_open", ctx, names="; ".join(titles[:8]) or "none")
    # read_title
    hwnd = _target_hwnd(ctx)
    title = dk.window_title(hwnd) if hwnd else ""
    return _r("title", ctx, title=title) if title else _r("no_window", ctx)


_SIGHT_TASKS = {"sight": "describe", "sight_light": "light", "sight_colour": "colour", "sight_read": "read_text",
                "sight_find": "find"}


def _run_sight(cmd: Command, ctx: CommandContext) -> CommandResult:
    """Camera questions: Inzwi's eyes (src/sight) answer, online or offline."""
    if ctx.sight is None:
        return CommandResult("I can't see right now: my camera eyes aren't connected. Ask me about the screen instead.")
    from src.sight import SightTask

    if cmd.kind == "sight_more":
        return CommandResult(ctx.sight.read_on().text)
    task = SightTask(_SIGHT_TASKS.get(cmd.kind, "describe"))
    question = cmd.args.get("thing", "")
    answer = ctx.sight.look(task, "camera", f"Looking for: {question}" if question else "")
    return CommandResult(answer.text)


def _run_models(cmd: Command, ctx: CommandContext) -> CommandResult:
    """Choosing AI models by voice: what's in use, automatic (CAIMEx) or the user's own picks."""
    from src.language.model_commands import MODEL_REPLIES as R, PROVIDER_WORDS, VOICE_SAY, VOICE_WORDS
    from src.providers import Task, parse_task
    from src.providers.tasks import SPOKEN

    pv = ctx.models
    if pv is None:
        return CommandResult(R["unavailable"])

    def done(problem: str, reply: str) -> CommandResult:
        if problem and not problem.startswith("I couldn't save"):
            return CommandResult(problem)  # refused: nothing changed, say why
        return CommandResult(reply + (R["not_saved"] if problem else ""))

    k = cmd.kind
    if k == "models_info":
        return CommandResult(pv.describe())
    if k == "models_auto":
        return done(pv.set_mode("auto"), R["auto"])
    if k == "models_custom":
        if not pv.profile.custom:
            return CommandResult(R["custom_none"])
        return done(pv.set_mode("custom"), R["custom"])
    if k == "models_reset":
        return done(pv.reset(), R["reset"])
    if k == "models_voice":
        engine = VOICE_WORDS.get(cmd.args.get("voice", ""), "")
        return done(pv.set_offline(Task.TTS, engine), R["voice"].format(voice=VOICE_SAY.get(engine, engine)))
    if k == "models_offline_chat":
        return done(pv.set_offline(Task.CHAT_FAST, "ollama"), R["offline_chat"])
    if k == "models_commands_only":
        return done(pv.set_offline(Task.CHAT_FAST, "commands"), R["commands_only"])
    # models_use: "use OpenAI for seeing (with gpt-4.1)"
    task = parse_task(cmd.args.get("task", ""))
    if task is None:
        return CommandResult(R["unknown_task"])
    provider = PROVIDER_WORDS.get(cmd.args.get("provider", "").strip(), cmd.args.get("provider", ""))
    problem = pv.set_online(task, provider, cmd.args.get("model") or "")
    from src.providers.catalog import display_name

    return done(problem, R["use"].format(provider=display_name(provider), task=SPOKEN[task]))


def open_window_titles(ctx: CommandContext) -> list[str]:
    return window_titles(getattr(ctx.reader, "is_inzwi_window", None))


def _run_reading(cmd: Command, ctx: CommandContext) -> CommandResult:
    k = cmd.kind
    if k == "focused":
        return _focused(ctx)
    snap = _snapshot(ctx, fresh=k not in ("next", "previous") or STATE.snapshot is None)
    if snap is None:
        return _r("no_window", ctx)
    if k == "read_screen":
        text = (snap.page_text or "").strip()
        if not text:
            names = [e.name for e in snap.elements if e.name and not e.is_sensitive][:15]
            text = ". ".join(names)
        if not text:
            return _r("empty_screen", ctx)
        return CommandResult(f"{snap.window_title}. {text[:1500]}")
    if k in ("list_buttons", "list_links"):
        want = "ButtonControl" if k == "list_buttons" else "HyperlinkControl"
        names = [e.name for e in snap.elements if e.control_type == want and e.name and not e.is_sensitive]
        what = {EN: "buttons" if k == "list_buttons" else "links",
                SN: "mabhatani" if k == "list_buttons" else "malinks",
                ND: "izinkinobho" if k == "list_buttons" else "ama-link"}
        if not names:
            return _r("none_of", ctx, what=what.get(ctx.language, what[EN]))
        head = {EN: f"{len(names)} {what[EN]}: ", SN: f"{what[SN].capitalize()} {len(names)}: ",
                ND: f"{what[ND].capitalize()} {len(names)}: "}.get(ctx.language, f"{len(names)} {what[EN]}: ")
        return CommandResult(head + "; ".join(names[:12]) + ".")
    # next / previous over the snapshot's elements
    items = [e for e in snap.elements if e.name]
    if not items:
        return _r("empty_screen", ctx)
    step = 1 if k == "next" else -1
    i = STATE.cursor + step
    if i >= len(items):
        return _r("end_of_list", ctx)
    if i < 0:
        return _r("start_of_list", ctx)
    STATE.cursor = i
    return CommandResult(_describe(items[i]))


def _focused(ctx: CommandContext) -> CommandResult:
    if ctx.reader is not None and hasattr(ctx.reader, "focused_element"):
        # The reader skips Inzwi's own panel and redacts secret fields.
        got = ctx.reader.focused_element()
        if not got:
            return _r("focus_unknown", ctx)
        name, role = got
        word = access.ROLE_WORDS.get(role, re.sub(r"Control$", "", role or "").lower())
        return _r("focused", ctx, name=name or "an unnamed item", kind=word or "control")
    try:
        import uiautomation as auto

        from src.actions.desktop import _UIAThread

        with _UIAThread():
            c = auto.GetFocusedControl()
            name = (c.Name or "").strip() if c else ""
            kind = re.sub(r"Control$", "", c.ControlTypeName or "").lower() if c else ""
            if c is not None and getattr(c, "IsPassword", False):
                name = "a password field"
    except Exception as exc:
        log.debug("focused control: %s", exc)
        return _r("focus_unknown", ctx)
    if not name and not kind:
        return _r("focus_unknown", ctx)
    return _r("focused", ctx, name=name or "an unnamed item", kind=kind or "control")


def _run_acting(cmd: Command, ctx: CommandContext) -> CommandResult:
    k, a = cmd.kind, cmd.args
    if k == "click":
        snap = _snapshot(ctx)
        if snap is None:
            return _r("no_window", ctx)
        el = _best_element(snap, a.get("name", ""))
        if el is None:
            res = _r("not_found", ctx, name=a.get("name", ""))
            res.handled = netstate.CAIMEX.is_down  # online: let the agent try (it sees the screen)
            return res
        plan = ActionPlan(action="click", element_id=el.id, text_input=None, reply=f"Clicking {el.name}.",
                          new_language=None, risk=RiskLevel.LOW, model_tier=ModelTier.FAST,
                          reason="offline command: click by name")
        result = ctx.executor.execute(plan)
        if result.blocked_by_safety_lock:
            return CommandResult(result.message, pending=plan)
        return CommandResult(result.message or f"Clicked {el.name}.")
    if k == "type":
        return _type_text(ctx, a.get("text", ""))
    if k == "press_key":
        key = " ".join(a.get("key", "").replace("+", " ").split())
        key = {"return": "enter", "esc": "escape"}.get(key, key)
        ok = ctx.desktop.press_key(key, hwnd=_target_hwnd(ctx)) if ctx.desktop else False
        return _r("pressed" if ok else "cant_press", ctx, key=key)
    # scroll
    down = a.get("dir", "down") == "down"
    plan = ActionPlan(action="scroll_down" if down else "scroll_up", element_id=None, text_input=None,
                      reply="", new_language=None, risk=RiskLevel.LOW, model_tier=ModelTier.FAST,
                      reason="offline command: scroll")
    result = ctx.executor.execute(plan)
    if not result.executed:
        return CommandResult(result.message)
    return _r("scrolled_down" if down else "scrolled_up", ctx)


def _type_text(ctx: CommandContext, text: str) -> CommandResult:
    from src.actions import desktop as dk

    hwnd = _target_hwnd(ctx)
    try:
        import uiautomation as auto

        with dk._UIAThread():
            if hwnd and ctx.desktop is not None:
                ctx.desktop.focus(hwnd)
            c = auto.GetFocusedControl()
            if c is not None and getattr(c, "IsPassword", False):
                return _r("no_password_typing", ctx)
            # Several words: one paste, so the app's autocorrect can't garble them (Shona words are
            # all "misspelled" to it). One word, or a clipboard Inzwi mustn't touch: Unicode keys.
            pasted = " " in text.strip() and dk.paste_text(text)
            if not pasted and not dk.send_text(text):
                (c.SendKeys if c is not None else auto.SendKeys)(dk._escape_keys(text), waitTime=0.05)
    except Exception as exc:
        log.warning("type failed: %s", exc)
        return CommandResult("I couldn't type there.")
    log.info("[command] typed %d chars", len(text))
    words = text.split()
    preview = " ".join(words[:8]) + ("..." if len(words) > 8 else "")
    return _r("typed", ctx, text=preview)
