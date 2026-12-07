"""The model settings as plain data, for the settings screen (ui), and applying what a helper saved.

The ui module may only import core, so it never sees ``Providers``: ``main.py`` passes it
``settings_state(providers)`` to draw and ``apply_settings(providers, change)`` to call on Save."""

from __future__ import annotations

from src.providers.catalog import OFFLINE_ENGINES, display_name
from src.providers.hub import Providers
from src.providers.tasks import SPOKEN, Task

TASK_LABELS: dict[Task, str] = {
    Task.CHAT_FAST: "Quick chat", Task.CHAT_DEEP: "Deep thinking", Task.VISION: "Seeing (vision)",
    Task.STT: "Listening (speech to text)", Task.TTS: "Speaking (text to speech)",
    Task.TRANSLATE: "Translating", Task.SEARCH: "Web search",
}
VOICE_LABELS = {"kokoro": "Natural (Kokoro)", "mms": "Meta MMS (Shona, English)", "sapi": "Windows voice"}
CHAT_LABELS = {"commands": "Instant commands only", "ollama": "Instant commands + local model (Ollama)"}


def settings_state(pv: Providers) -> dict:
    """Everything the settings screen shows."""
    tasks = []
    for task in Task:
        choice = pv.choice(task)
        names = [name for name, spec in pv.profile.providers.items() if task in spec.tasks]
        tasks.append({
            "key": task.value, "label": TASK_LABELS[task], "provider": choice.provider, "model": choice.model,
            "auto_model": pv.profile.auto[task].model,
            "providers": names, "provider_labels": {name: display_name(name) for name in names},
        })
    return {
        "mode": pv.mode,
        "tasks": tasks,
        "voice": {"value": pv.offline_engine(Task.TTS),
                  "choices": [[e.name, VOICE_LABELS.get(e.name, e.name)] for e in OFFLINE_ENGINES[Task.TTS]]},
        "chat": {"value": pv.offline_engine(Task.CHAT_FAST),
                 "model": pv.profile.offline_models.get(Task.CHAT_FAST, ""),
                 "choices": [[e.name, CHAT_LABELS.get(e.name, e.name)] for e in OFFLINE_ENGINES[Task.CHAT_FAST]]},
        "summary": pv.describe(),
        "problems": list(pv.profile.problems),
    }


def apply_settings(pv: Providers, change: dict) -> str:
    """Apply what the helper chose. Returns one plain message: what changed and anything refused."""
    refused: list[str] = []
    for key, pick in (change.get("tasks") or {}).items():
        task = next((t for t in Task if t.value == key), None)
        if task is None:
            continue
        provider = str(pick.get("provider") or "caimex").strip().lower()
        model = str(pick.get("model") or "").strip()
        current = pv.choice(task)
        if provider == "caimex" and model in ("", pv.profile.auto[task].model):
            if task in pv.profile.custom:
                pv.clear_online(task)
            continue
        if (provider, model or current.model) == (current.provider, current.model) and task in pv.profile.custom:
            continue
        why = pv.set_online(task, provider, model)
        if why and not why.startswith("I couldn't save"):
            refused.append(f"{SPOKEN[task]}: {why}")
    mode = change.get("mode")
    if mode in ("auto", "custom") and mode != pv.mode:
        pv.set_mode(mode)
    voice = change.get("voice")
    if voice and voice != pv.offline_engine(Task.TTS):
        why = pv.set_offline(Task.TTS, voice)
        if why and not why.startswith("I couldn't save"):
            refused.append(f"offline voice: {why}")
    chat = change.get("chat") or {}
    engine, model = chat.get("engine"), str(chat.get("model") or "").strip()
    if engine and (engine != pv.offline_engine(Task.CHAT_FAST)
                   or (model and model != pv.profile.offline_models.get(Task.CHAT_FAST))):
        why = pv.set_offline(Task.CHAT_FAST, engine, model)
        if why and not why.startswith("I couldn't save"):
            refused.append(f"offline chat: {why}")
    message = "Saved. " + pv.describe()
    if refused:
        message += " Not changed: " + " ".join(refused)
    return message
