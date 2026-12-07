"""Replies that know what they say, so they can be said in Shona or Ndebele without a translator.

Modules that may not import the language module (control, sight, actions) still build what Inzwi
says. They build it as a ``Phrase``: an ordinary English string (every caller, log and test keeps
working) that also remembers its phrase id and the values that went into it. The app hands it to
``language.access_phrases.render(text, language)``, which looks the id up in the Shona / Ndebele
tables and fills the same values in. Offline, instantly, with no translation model.

    Phrase("clicked", "Done, I clicked {name}. What next?", name="Save")   # reads "Done, I clicked Save..."
    Phrase.join([a, b])                                                   # several sentences, each translatable

Values may be Phrases themselves ("{kind}" = Phrase("kind_button", "button")); plain strings are data
(names from the screen) and are never translated. ``+`` or ``.strip()`` on a Phrase gives a plain
string and loses the ids: use ``Phrase.join``.
"""

from __future__ import annotations

from typing import Any, Iterable


class Phrase(str):
    pid: str
    kw: dict[str, Any]
    parts: tuple[Any, ...] | None
    sep: str

    def __new__(cls, pid: str, template: str, /, **kw: Any) -> "Phrase":
        obj = super().__new__(cls, template.format(**kw))
        obj.pid, obj.kw, obj.parts, obj.sep = pid, kw, None, ""
        return obj

    @classmethod
    def join(cls, parts: Iterable[Any], sep: str = " ") -> "Phrase":
        """Sentences (Phrases, or plain data) said one after another."""
        kept = tuple(p for p in parts if p)
        obj = str.__new__(cls, sep.join(str(p) for p in kept))
        obj.pid, obj.kw, obj.parts, obj.sep = "", {}, kept, sep
        return obj

    def __reduce__(self) -> Any:  # copy / pickle as the English text
        return (str, (str(self),))
