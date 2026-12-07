"""Inzwi's words for choosing AI models by voice (brain/offline/commands.py, kinds "models_*").

English only for now: Shona and Ndebele translations are welcome (native-speaker review needed).
Each reply ends with what the user can say next."""

from __future__ import annotations

MODEL_REPLIES: dict[str, str] = {
    "unavailable": "I can't change my models right now. Ask a sighted helper to check the settings.",
    "auto": "Done. CAIMEx chooses the models for me again. Say use my models to go back to yours.",
    "custom": "Done. I'm using your own model choices again. Say let CAIMEx choose to go back to automatic.",
    "custom_none": "You haven't picked any models of your own yet. You can say: use OpenAI for seeing.",
    "reset": "Done. Everything is back to the defaults: CAIMEx chooses, and my usual offline voice.",
    "use": "Done. I'm using {provider} for {task} now. Say what models are you using to hear everything.",
    "unknown_task": ("I can pick models for quick chat, deep thinking, seeing, listening, speaking, "
                     "translating and web search. Say, for example: use OpenAI for seeing."),
    "voice": "Done. When I'm offline I'll use the {voice} voice. Say use the natural voice to change it back.",
    "offline_chat": ("Done. When we're offline, a local model on this computer will answer your questions. "
                     "It needs Ollama running. Say stop using the local model to turn it off."),
    "commands_only": "Done. Offline, I'll only do my instant commands. Say use a local model when offline to change it.",
    "not_saved": " I couldn't save it for next time, though.",
}

# Spoken voice names -> offline speaking engines (providers.catalog OFFLINE_ENGINES).
VOICE_WORDS: dict[str, str] = {"windows": "sapi", "kokoro": "kokoro", "natural": "kokoro", "meta": "mms", "mms": "mms"}
VOICE_SAY: dict[str, str] = {"sapi": "Windows", "kokoro": "natural", "mms": "Meta"}

# Spoken provider names -> providers.catalog names.
PROVIDER_WORDS: dict[str, str] = {"caimex": "caimex", "openai": "openai", "open ai": "openai",
                                  "openrouter": "openrouter", "open router": "openrouter", "ollama": "ollama"}
