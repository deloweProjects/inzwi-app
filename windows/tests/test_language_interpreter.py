"""The interpreter (src/language/interpreter.py): English brain, the user's language at the edges."""

from __future__ import annotations

import pytest

from src.core.contracts import LanguageMode
from src.language.interpreter import Interpreter, detect

EN, SN, ND = LanguageMode.EN, LanguageMode.SN, LanguageMode.ND


@pytest.mark.parametrize("text,picked,expected", [
    ("think it through: why is the sky blue? answer in one sentence", SN, EN),  # Shona picked, English spoken
    ("what time is it", ND, EN),
    ("open whatsapp", SN, EN),
    ("come here and read the children a story", SN, EN),  # "here", "children" are not Shona markers
    ("vhura chrome", SN, SN),
    ("ndiri kuda kuopen Chrome", SN, SN),                  # mixed speech still needs translating
    ("mhoro makadii", EN, SN),                             # English picked, Shona spoken
    ("ngicela uvule iChrome", ND, ND),
    ("WhatsApp", SN, SN),                                  # just a name: keep the picked language
    ("", ND, ND),
])
def test_detect(text: str, picked: LanguageMode, expected: LanguageMode) -> None:
    assert detect(text, picked) is expected


class Translator:
    def __init__(self, table: dict[str, str]) -> None:
        self.table, self.calls = table, []

    def __call__(self, text: str, source: str, target: str, *, kind: str = "request") -> str:
        self.calls.append((text, source, target, kind))
        return self.table.get(text, "")


def test_english_passes_through_without_a_translation_call() -> None:
    tr = Translator({})
    heard = Interpreter(tr).to_brain("why is the sky blue", SN)
    assert heard.english == "why is the sky blue" and heard.spoken is EN and not heard.translated
    assert tr.calls == []


def test_shona_goes_to_english_and_the_reply_comes_back_in_shona() -> None:
    tr = Translator({"vhura chrome": "open chrome", "Done.": "Zvaitwa."})
    it = Interpreter(tr)
    heard = it.to_brain("vhura chrome", SN)
    assert (heard.english, heard.spoken, heard.translated) == ("open chrome", SN, True)
    assert it.to_user("Done.", heard.spoken) == "Zvaitwa."
    assert it.to_user("Done.", EN) == "Done."                    # spoke English: answer in English
    it.to_brain("vhura chrome", SN)
    assert len([c for c in tr.calls if c[3] == "request"]) == 1  # cached


def test_failures_fall_back_and_never_raise() -> None:
    def boom(*_a, **_k):
        raise RuntimeError("down")

    it = Interpreter(boom)
    heard = it.to_brain("vhura chrome", SN)
    assert heard.english == "vhura chrome" and heard.failed and heard.spoken is SN
    assert it.to_user("Done.", SN) is None                       # caller speaks English instead
    assert Interpreter(None).to_brain("vhura chrome", SN).failed


def test_english_only_setting_keeps_replies_in_english() -> None:
    it = Interpreter(Translator({"Done.": "Zvaitwa."}), english_replies=True)
    assert it.reply_language(SN) is EN and it.to_user("Done.", SN) == "Done."


def test_command_table_words_count_as_their_language() -> None:
    """Found live offline: "inguva yei" with English picked got the English 'can't do that offline'.
    Every word of the Shona / Ndebele command tables now counts."""
    from src.core.contracts import LanguageMode as L
    from src.language.interpreter import detect

    assert detect("inguva yei", L.EN) is L.SN
    assert detect("batsira", L.EN) is L.SN
    assert detect("thatha wena", L.EN) is L.ND
    assert detect("open documents", L.EN) is L.EN and detect("show numbers", L.EN) is L.EN
