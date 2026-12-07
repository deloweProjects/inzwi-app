"""Shona / Ndebele for the access layer, the actions and the offline eyes (src/language/access_phrases.py).

Live test (2026-12-06): with Shona selected, "tab itsva" was answered "I've opened a new tab", the Save as
window was announced in English and the camera said "I can't make out any everyday objects". Those
replies are built where the language module can't be imported, so they carry phrase ids instead."""

from __future__ import annotations

import re
import string
from pathlib import Path

import pytest

from src.control.offline.access import navigator as nav
from src.core.contracts import LanguageMode, ScreenSnapshot, UIElement
from src.core.phrases import Phrase
from src.language.access_phrases import PHRASES, render
from src.sight.offline import light

SN, ND, EN = LanguageMode.SN, LanguageMode.ND, LanguageMode.EN
ROOT = Path(__file__).resolve().parents[1]
SOURCES = ["src/control/offline/access/navigator.py", "src/actions/executor.py", "src/sight/sight.py",
           *[str(p.relative_to(ROOT)) for p in (ROOT / "src/sight/offline").glob("*.py")]]


def _ids_in_sources() -> set[str]:
    ids: set[str] = set()
    for rel in SOURCES:
        ids |= set(re.findall(r'Phrase\(\s*"([a-z_]+)"', (ROOT / rel).read_text(encoding="utf-8")))
    ids |= {f"nav_{edge}" for edge in ("first", "last")}
    ids |= {f"shortcut_{name}" for name in nav.SHORTCUT_REPLIES}
    for word in set(nav.TYPE_WORDS.values()) | set(nav.KIND_PLURALS):
        ids.add(f"kind_{word.replace(' ', '_')}")
    for plural in nav.KIND_PLURALS.values():
        ids.add(f"kinds_{plural.replace(' ', '_')}")
    for word in set(nav.TYPE_WORDS.values()):
        plural = word if word.endswith("s") else word + ("es" if word.endswith("x") else "s")
        ids.add(f"kinds_{plural.replace(' ', '_')}")
    for _limit, words in light.LEVELS:
        ids.add(f"light_{words.replace(' ', '_')}")
    ids |= {f"light_hint_{w.replace(' ', '_')}" for w in light.NEXT_STEP}
    return ids


def test_every_phrase_built_has_shona_and_ndebele() -> None:
    missing = sorted(pid for pid in _ids_in_sources() if not {SN, ND} <= set(PHRASES.get(pid, {})))
    assert not missing, f"add these to src/language/access_phrases.py: {missing}"


def _fields(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


def test_translations_only_use_values_the_english_gives() -> None:
    english = {}
    for rel in SOURCES:
        src = (ROOT / rel).read_text(encoding="utf-8")
        for pid, body in re.findall(r'Phrase\(\s*"([a-z_]+)",\s*((?:"[^"]*"\s*)+)', src):
            english[pid] = "".join(re.findall(r'"([^"]*)"', body))
    bad = [(pid, lang.value) for pid, text in english.items() for lang, tr in PHRASES.get(pid, {}).items()
           if not _fields(tr) <= _fields(text)]
    assert not bad, f"translations use a value the English doesn't have: {bad}"


def test_where_am_i_and_dialogs_render_in_shona_and_ndebele() -> None:
    els = [UIElement(str(i), n, "ButtonControl", (0, 0, 1, 1), False)
           for i, n in enumerate(("Save as &Markdown file", "Save as text file", "Cancel"))]
    said = nav.where_am_i(ScreenSnapshot("*Notes - Notepad", els, "[Open dialog]\nSave as Markdown to keep formatting"))
    assert render(said, SN) == ("Pane hwindo remubvunzo: Save as Markdown to keep formatting. Zvamunogona kusarudza: "
                                "Save as Markdown file, Save as text file kana Cancel. Muri muNotepad, pane Notes "
                                "(hazvisati zvachengetwa). Taurai kuti 'dzvanya' nesarudzo, kana 'ratidza nhamba'.")
    assert render(said, ND).startswith("Kuvuleke iwindi lombuzo:")
    assert render(nav.shortcut_reply("new_tab"), SN) == "Ndavhura tab itsva. Toita chii?"
    assert render(nav.shortcut_reply("new_tab"), EN) is None  # English is spoken as built


def test_names_from_the_screen_are_never_translated_and_partial_is_refused() -> None:
    p = Phrase("clicked", "Done, I clicked {name}. What next?", name="Save")
    assert render(p, SN) == "Ndadzvanya Save. Toita chii zvino?"
    assert render(Phrase("no_such_row", "Something new."), SN) is None
    assert render(Phrase.join([p, Phrase("no_such_row", "Something new.")]), SN) is None
    assert render("plain English", SN) is None


@pytest.mark.parametrize("pct", [5, 30, 95])
def test_offline_light_renders(pct: int) -> None:
    words = light.light_words(pct)
    said = Phrase.join([Phrase("light", "It's {words}, about {pct} percent light.", pct=pct,
                               words=Phrase(f"light_{words.replace(' ', '_')}", words))])
    assert render(said, SN) and str(pct) in render(said, SN)
