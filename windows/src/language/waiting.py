"""What Inzwi says while a long task is still running ("Still working on it."), per language.

Spoken by the brain's talker when the work goes quiet for a few seconds, so the user never wonders
whether anything is happening. Each list is said in turn. The Shona and Ndebele lines are a first
draft: a native speaker should review them. Keep them short.
"""

from __future__ import annotations

from src.core.contracts import LanguageMode

STILL_WORKING: dict[LanguageMode, tuple[str, ...]] = {
    LanguageMode.EN: (
        "Still working on it.",
        "Bear with me, I'm still on it.",
        "Almost there.",
        "This is taking a moment, but I'm on it.",
    ),
    LanguageMode.SN: (
        "Ndichiri kuzviita.",
        "Mirai zvishoma, ndichiri kushanda.",
        "Ndava pedyo.",
        "Zviri kutora nguva, asi ndiri kuzviita.",
    ),
    LanguageMode.ND: (
        "Ngisakwenza.",
        "Ake ulinde, ngisasebenza.",
        "Sengiseduze.",
        "Kuthatha isikhathi, kodwa ngiyakwenza.",
    ),
}

# The first line names the task. Only in English: the task is the brain's English wording, and a
# Shona sentence with English words in it is what the user asked us to stop doing.
STILL_WORKING_ON = "Still working on {task}."


def still_working(language: LanguageMode, turn: int, task: str = "") -> str:
    """The line for the ``turn``-th wait (1, 2, 3...) in ``language`` (English if unknown)."""
    try:
        language = LanguageMode(language)
    except ValueError:
        language = LanguageMode.EN
    if language is LanguageMode.EN and task and turn == 1:
        return STILL_WORKING_ON.format(task=task)
    lines = STILL_WORKING.get(language) or STILL_WORKING[LanguageMode.EN]
    return lines[(turn - 1) % len(lines)]
