"""The jobs Inzwi needs an AI model for. Every model choice, online or offline, is made per task."""

from __future__ import annotations

from enum import Enum


class Task(str, Enum):
    CHAT_FAST = "chat_fast"    # quick turns: "open Chrome", chat, the agent's fast tier
    CHAT_DEEP = "chat_deep"    # harder turns: summaries, explanations, multi-step plans
    VISION = "vision"          # pictures: the screen, the camera, photos
    STT = "stt"                # speech to text
    TTS = "tts"                # text to speech
    TRANSLATE = "translate"    # Shona / Ndebele <-> English at the speech edges
    SEARCH = "search"          # live web answers (news, weather, prices)


# How a person names each task by voice or in the settings file.
SPOKEN: dict[Task, str] = {
    Task.CHAT_FAST: "quick chat", Task.CHAT_DEEP: "deep thinking", Task.VISION: "seeing",
    Task.STT: "listening", Task.TTS: "speaking", Task.TRANSLATE: "translating", Task.SEARCH: "web search",
}


def parse_task(name: str) -> Task | None:
    name = (name or "").strip().lower().replace("-", "_").replace(" ", "_")
    for task in Task:
        if name in (task.value, task.name.lower(), SPOKEN[task].replace(" ", "_")):
            return task
    return ALIASES.get(name)


ALIASES: dict[str, Task] = {
    "chat": Task.CHAT_FAST, "talking": Task.CHAT_FAST, "thinking": Task.CHAT_DEEP, "reasoning": Task.CHAT_DEEP,
    "eyes": Task.VISION, "sight": Task.VISION, "the_screen": Task.VISION, "pictures": Task.VISION,
    "hearing": Task.STT, "speech_to_text": Task.STT, "voice": Task.TTS, "the_voice": Task.TTS,
    "text_to_speech": Task.TTS, "translation": Task.TRANSLATE, "shona": Task.TRANSLATE,
    "searching": Task.SEARCH, "the_web": Task.SEARCH, "news": Task.SEARCH,
}
