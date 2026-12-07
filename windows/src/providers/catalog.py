"""What each provider and each offline engine can do.

Online providers all speak the OpenAI-compatible API, so switching is a base URL, a key and a
model name. What differs is which tasks they offer (OpenRouter has no speech endpoints) and whether
they are a *router* like CAIMEx, which picks the model for us ("caimex/auto") and takes extra
request fields (routing policy, gateway retry, fallback models) that other providers reject.

Offline engines live in their own modules (speech, sight, brain). This catalog only names them,
so a settings screen or a voice command can list and choose them."""

from __future__ import annotations

from dataclasses import dataclass, field

from src.providers.tasks import Task

ALL_TASKS = frozenset(Task)
TEXT_TASKS = frozenset({Task.CHAT_FAST, Task.CHAT_DEEP, Task.VISION, Task.TRANSLATE})


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    base_url: str
    key_env: str = ""                 # env var holding the API key ("" = no key needed, e.g. a local server)
    url_env: str = ""                 # env var that may override base_url
    tasks: frozenset = ALL_TASKS
    router: bool = False              # picks models itself and accepts CAIMEx's extra request fields
    local: bool = False               # runs on this computer (works without internet)
    default_models: dict = field(default_factory=dict)  # Task -> model when a custom pick names no model
    about: str = ""


CAIMEX = ProviderSpec(
    "caimex", "https://api.caimex.ai/v1", "CAIMEX_API_KEY", "CAIMEX_BASE_URL", ALL_TASKS, router=True,
    # "use CAIMEx for deep thinking" with no model = let CAIMEx choose for that job.
    default_models={Task.CHAT_FAST: "caimex/auto", Task.CHAT_DEEP: "caimex/auto", Task.VISION: "caimex/auto"},
    about="The default. One key; 'caimex/auto' lets CAIMEx choose the model for each request.")

PROVIDERS: dict[str, ProviderSpec] = {
    "caimex": CAIMEX,
    "openai": ProviderSpec(
        "openai", "https://api.openai.com/v1", "OPENAI_API_KEY", "OPENAI_BASE_URL", ALL_TASKS,
        default_models={Task.CHAT_FAST: "gpt-4.1-mini", Task.CHAT_DEEP: "gpt-4.1", Task.VISION: "gpt-4.1-mini",
                        Task.STT: "whisper-1", Task.TTS: "tts-1", Task.TRANSLATE: "gpt-4.1-mini",
                        Task.SEARCH: "gpt-4o-search-preview"},
        about="OpenAI directly, with your own OpenAI key."),
    "openrouter": ProviderSpec(
        "openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "", TEXT_TASKS,
        about="Many models under one key. No speech endpoints."),
    "ollama": ProviderSpec(
        "ollama", "http://localhost:11434/v1", "", "OLLAMA_BASE_URL", TEXT_TASKS, local=True,
        about="Models running on this computer through Ollama. Works without internet."),
}


@dataclass(frozen=True)
class EngineSpec:
    name: str
    module: str     # the module that owns and runs it
    about: str
    needs: str = ""  # what to install, if anything


# The on-device engines Inzwi has today, per task, best first.
OFFLINE_ENGINES: dict[Task, tuple[EngineSpec, ...]] = {
    Task.STT: (EngineSpec("whisper", "speech", "Whisper on this computer (English and Shona).",
                          "transformers + a Whisper model"),),
    Task.TTS: (EngineSpec("kokoro", "speech", "Kokoro, a natural English voice.", "kokoro-onnx"),
               EngineSpec("mms", "speech", "Meta MMS voices (Shona, English).", "transformers"),
               EngineSpec("sapi", "speech", "Windows' built-in voice.", "")),
    Task.VISION: (EngineSpec("windows-ocr", "sight", "Reads text with Windows' built-in OCR.", ""),
                  EngineSpec("efficientdet", "sight", "Finds everyday objects (EfficientDet-Lite0).",
                             "ai-edge-litert + scripts/download_sight_models.py")),
    # Offline chat: instant commands always work; a local model (Ollama) can also answer free questions.
    Task.CHAT_FAST: (EngineSpec("commands", "brain", "Instant spoken commands only.", ""),
                     EngineSpec("ollama", "brain", "Commands, plus a local model for free questions.",
                                "Ollama running on this computer, with a model pulled")),
}
# Offline tasks where the user picks one engine. (Vision's engines do different jobs and are both used.)
SELECTABLE_OFFLINE = (Task.TTS, Task.CHAT_FAST)
OLLAMA_DEFAULT_MODEL = "llama3.2"


DISPLAY_NAMES = {"caimex": "CAIMEx", "openai": "OpenAI", "openrouter": "OpenRouter", "ollama": "Ollama"}


def display_name(name: str) -> str:
    """How a provider's name is written and spoken ("openai" -> "OpenAI")."""
    return DISPLAY_NAMES.get(name, name)


def engine(task: Task, name: str) -> EngineSpec | None:
    return next((e for e in OFFLINE_ENGINES.get(task, ()) if e.name == name), None)
