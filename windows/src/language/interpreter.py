"""The interpreter: the brain always works in English; the user hears and speaks their own language.

    user (any language) --to_brain()--> English --> brain / agent --> English
                                                                       |
    user  <--------------------------------to_user()-------------------+

Rules (one place, so the logic stays tight):

1. **Detect what was actually said, every turn.** The language picked in the app is a hint, not a
   promise: people set Shona and then speak English, or mix the two ("ndiri kuda kuopen Chrome").
   ``detect`` is offline and instant (word lists, no network).
2. **English passes straight through.** No translation call, no added latency.
3. **Shona / Ndebele (or a mix) is translated to English** for the brain, with the caller's
   ``translate`` function (the fast model; ``main.py`` injects it). A failed translation returns
   ``None`` and the caller falls back to giving the brain the original words.
4. **Replies go back in the language the user spoke** this turn (``reply_language``), unless the
   app is set to speak English only. A failed reply translation returns ``None``: the caller speaks
   English rather than nothing.

Results are cached (the same short commands come back again and again). May import: core."""

from __future__ import annotations

import logging
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable

from src.core.contracts import LanguageMode

log = logging.getLogger("inzwi.translate")

CACHE_SIZE = 256

# translate(text, source, target, kind="request"|"reply") -> translated text ('' or raise on failure)
Translate = Callable[..., str]

# Common English words: if most of an utterance is these, it's English.
ENGLISH_WORDS = frozenset("""
a about after all also am an and any are as at be because been but by can could did do does done
for from get give go going good have he hello help her here hi his how i if in is it its just know
let like me more my no not now of off ok okay on one open or our out please read right say see
she show so some stop tell than thank thanks that the their them then there these they this to
too up us use want was we well what when where which who why will with would yes you your
again back close down email find first last mail make message next new page play quiet screen
search send start time today turn type volume what's where's who's it's i'm don't can't
""".split())

# Shona and Ndebele words and word starts that English never has. Code-switched speech counts as
# the vernacular: it needs translating even if half the words are English.
SHONA_WORDS = frozenset("""
ndi ndiri ndinoda ndoda ndapota ndatenda ndeipi ndiani ndiudze ndiratidze ndibatsire ndokumbira
vhura vhara tsvaga nyora verenga taura teerera rega mira enda dzokera ita tumira bvisa
chii chinhu chiri sei rini kupi ani zvino nhasi mangwana nezuro iye iwe ini isu imi ivo uyu iyi
ehe kwete hongu aiwa mhoro makadii maswera mangwanani masikati manheru zvakanaka zviri zvinhu
ndine une ane tine mune vane kuti asi uye kana nekuti saka chete zvakare zvese
""".split())
NDEBELE_WORDS = frozenset("""
ngicela ngifuna ngiyabonga ngiyacela ngitshele ngibonise ngincedise sawubona salibonani unjani
vula vala dinga bhala bala khuluma lalela yima hamba buyela yenza thumela susa
yini njani nini ngaphi ngubani lamuhla kusasa izolo yena wena mina thina lina bona
yebo hatshi kulungile kuhle khona lapha manje kakhulu futhi kodwa njalo ngoba
""".split())
# Loanwords that appear inside the Shona / Ndebele command tables but are English too.
_LOANWORDS = frozenset("wifi internet documents downloads desktop app apps file files notepad chrome".split())


def _table_words(fixed: dict[str, list[str]], slots: list[tuple[str, tuple[str, ...]]]) -> set[str]:
    """Every word of the offline command tables (offline_commands.py) of 4+ letters, so a command a
    native speaker added there ("inguva yei", "batsira") is also recognised as that language here."""
    out: set[str] = set()
    phrases = [p for ps in fixed.values() for p in ps] + [v for _k, verbs in slots for v in verbs]
    for phrase in phrases:
        for w in re.findall(r"[a-zA-Z']+", phrase.lower()):
            if len(w) >= 4 and w not in ENGLISH_WORDS and w not in _LOANWORDS:
                out.add(w)
    return out


def _with_tables() -> tuple[frozenset[str], frozenset[str]]:
    from src.language.offline_commands import ND_FIXED, ND_SLOTS, SN_FIXED, SN_SLOTS

    sn, nd = _table_words(SN_FIXED, SN_SLOTS), _table_words(ND_FIXED, ND_SLOTS)
    return frozenset(SHONA_WORDS | (sn - nd)), frozenset(NDEBELE_WORDS | (nd - sn))


SHONA_WORDS, NDEBELE_WORDS = _with_tables()
# Word starts English never uses (checked on words of 5+ letters). Not "chi" or "achi": children, achieve.
SHONA_STARTS = ("ndi", "ndo", "zvi", "tichi", "vachi", "ndichi", "ndaka", "taka", "kuvhura")
NDEBELE_STARTS = ("ngi", "ukuv", "ukub", "ngoku", "ukuthi")

WORD = re.compile(r"[a-zA-Z']+")


@dataclass(frozen=True)
class Heard:
    """One utterance, ready for the brain."""
    english: str            # what the brain gets (the original words if translation failed)
    spoken: LanguageMode    # the language the user actually used this turn
    translated: bool        # True when ``english`` came from a translation
    failed: bool = False    # True when translation was needed but didn't work


def detect(text: str, selected: LanguageMode = LanguageMode.EN) -> LanguageMode:
    """The language of ``text``: English, Shona or Ndebele. Offline and instant.

    Any clear Shona or Ndebele word makes it that language (mixed speech needs translating).
    Otherwise mostly-English words make it English. A short or unknown utterance keeps the
    language picked in the app."""
    words = [w.lower() for w in WORD.findall(text or "")]
    if not words:
        return LanguageMode(selected)
    sn = sum(1 for w in words if w in SHONA_WORDS or (len(w) > 4 and w.startswith(SHONA_STARTS)))
    nd = sum(1 for w in words if w in NDEBELE_WORDS or (len(w) > 4 and w.startswith(NDEBELE_STARTS)))
    if sn or nd:
        if sn == nd:
            return LanguageMode(selected) if selected is not LanguageMode.EN else LanguageMode.SN
        return LanguageMode.SN if sn > nd else LanguageMode.ND
    english = sum(1 for w in words if w in ENGLISH_WORDS)
    if english / len(words) >= 0.34 or (len(words) <= 2 and english):
        return LanguageMode.EN
    # Names and app words ("Chrome", "WhatsApp") with nothing else: keep the picked language.
    return LanguageMode(selected)


class Interpreter:
    """Translate between the user's language and the English brain. Never raises."""

    def __init__(self, translate: Translate | None = None, english_replies: bool = False) -> None:
        self._translate_fn = translate
        self.english_replies = english_replies  # the app is set to always answer in English
        self._cache: OrderedDict[tuple[str, str, str], str] = OrderedDict()
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ the two directions
    def to_brain(self, text: str, selected: LanguageMode) -> Heard:
        """The user's words for the brain. English passes through with no network call."""
        text = (text or "").strip()
        spoken = detect(text, LanguageMode(selected))
        if spoken is LanguageMode.EN or not text:
            return Heard(text, LanguageMode.EN, translated=False)
        english = self._translate(text, spoken.value, LanguageMode.EN.value, "request")
        if english is None:
            return Heard(text, spoken, translated=False, failed=True)
        return Heard(english, spoken, translated=True)

    def to_user(self, english: str, spoken: LanguageMode) -> str | None:
        """The brain's English reply in the user's language; None if translation failed."""
        target = self.reply_language(spoken)
        if target is LanguageMode.EN or not (english or "").strip():
            return english
        return self._translate(english, LanguageMode.EN.value, target.value, "reply")

    def reply_language(self, spoken: LanguageMode) -> LanguageMode:
        """The language Inzwi answers in: the one the user just spoke, unless set to English only."""
        return LanguageMode.EN if self.english_replies else LanguageMode(spoken)

    # Old names (the bridge API main.py and tests used before the interpreter existed).
    def to_english(self, text: str, language: LanguageMode) -> str | None:
        if LanguageMode(language) is LanguageMode.EN:
            return text
        return self._translate(text, LanguageMode(language).value, LanguageMode.EN.value, "request")

    def from_english(self, text: str, language: LanguageMode) -> str | None:
        if LanguageMode(language) is LanguageMode.EN:
            return text
        return self._translate(text, LanguageMode.EN.value, LanguageMode(language).value, "reply")

    @staticmethod
    def needed(language: LanguageMode) -> bool:
        return LanguageMode(language) is not LanguageMode.EN

    # ------------------------------------------------------------------ translation + cache
    def _translate(self, text: str, source: str, target: str, kind: str) -> str | None:
        text = (text or "").strip()
        if not text:
            return None
        key = (kind, target, text)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
        if not callable(self._translate_fn):
            return None
        try:
            out = (self._translate_fn(text, source, target, kind=kind) or "").strip()
        except Exception as exc:
            log.warning("translation %s->%s failed: %s", source, target, exc)
            return None
        if not out:
            return None
        log.info("[translate] %s->%s: %r -> %r", source, target, text[:80], out[:80])
        with self._lock:
            self._cache[key] = out
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
        return out
