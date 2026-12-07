"""Which provider and model each task uses: the user's profile.

Two modes:
- ``auto`` (the default): every online task goes to CAIMEx. Chat and vision use ``caimex/auto``, so
  CAIMEx picks the model; the older ``CAIMEX_*_MODEL`` settings in .env still pin a model if set.
- ``custom``: the user's own provider and model per task. A task they leave out keeps its auto
  choice. Custom picks are kept while auto is on, so switching back loses nothing.

A pick that can't work (unknown provider, a provider without that task, no model) is refused with
a plain reason, and the task keeps what it had: a bad setting never breaks Inzwi.

``providers.json`` (project root, or the path in ``INZWI_PROVIDERS_FILE``)::

    {"mode": "custom",
     "online":  {"vision": {"provider": "openai", "model": "gpt-4.1-mini"},
                 "chat_deep": {"provider": "openrouter", "model": "anthropic/claude-sonnet-4.5"}},
     "offline": {"tts": "sapi", "chat": {"engine": "ollama", "model": "llama3.2"}},
     "providers": {"mylab": {"base_url": "https://lab.example/v1", "key_env": "MYLAB_KEY",
                             "tasks": ["chat_fast", "vision"]}}}

``INZWI_MODELS=auto|custom`` in .env overrides the file's mode."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from src.core import config
from src.providers.catalog import CAIMEX, OFFLINE_ENGINES, OLLAMA_DEFAULT_MODEL, PROVIDERS, ProviderSpec, display_name
from src.providers.tasks import Task, parse_task

log = logging.getLogger("inzwi.providers")

MODES = ("auto", "custom")

# CAIMEx's defaults per task, with the .env setting that may pin each one.
CAIMEX_DEFAULTS: dict[Task, tuple[str, str]] = {
    Task.CHAT_FAST: ("CAIMEX_FAST_MODEL", "caimex/auto"),
    Task.CHAT_DEEP: ("CAIMEX_REASONING_MODEL", "caimex/auto"),
    Task.VISION: ("CAIMEX_VISION_MODEL", "caimex/auto"),
    Task.STT: ("CAIMEX_STT_MODEL", "whisper-1"),
    Task.TTS: ("CAIMEX_TTS_MODEL", "tts-1"),
    # Measured 2026-12-06, Shona both ways: deepseek-v4-1-flash-1017 1.8-3.6 s, correct, no hidden
    # reasoning. glm-5.3-flash spent all its tokens reasoning on replies and returned nothing.
    Task.TRANSLATE: ("CAIMEX_TRANSLATE_MODEL", "deepseek-v4-1-flash-1017"),
    Task.SEARCH: ("CAIMEX_SEARCH_MODEL", "gpt-5-search-api"),
}
# The speaking model for Shona and Ndebele text (a TTS option, "native_model"). tts-1 reads Shona
# with English sounds; CAIMEx's languages-lab voice is made for African languages (~1.3-2.8 s).
NATIVE_TTS = ("CAIMEX_TTS_NATIVE_MODEL", "languages-lab-tts-large-1.3")


@dataclass(frozen=True)
class Choice:
    provider: str
    model: str
    options: dict = field(default_factory=dict, hash=False, compare=False)  # e.g. {"voice": "alloy"} for TTS


@dataclass
class Profile:
    mode: str = "auto"
    auto: dict[Task, Choice] = field(default_factory=dict)     # CAIMEx's choices
    custom: dict[Task, Choice] = field(default_factory=dict)   # the user's own picks (kept while auto is on)
    offline: dict[Task, str] = field(default_factory=dict)     # engine per task
    offline_models: dict[Task, str] = field(default_factory=dict)  # e.g. the Ollama model for offline chat
    providers: dict[str, ProviderSpec] = field(default_factory=lambda: dict(PROVIDERS))
    problems: list[str] = field(default_factory=list)  # settings that were dropped, in plain words

    @property
    def online(self) -> dict[Task, Choice]:
        """What each task uses right now."""
        if self.mode != "custom":
            return dict(self.auto)
        return {**self.auto, **self.custom}


def auto_choices(env: Mapping[str, str]) -> dict[Task, Choice]:
    out = {}
    for task, (var, default) in CAIMEX_DEFAULTS.items():
        model = (env.get(var) or default).strip() or default
        options = {}
        if task is Task.TTS:
            options = {"voice": (env.get("CAIMEX_TTS_VOICE") or "alloy").strip(),
                       "native_model": (env.get(NATIVE_TTS[0]) or NATIVE_TTS[1]).strip() or NATIVE_TTS[1]}
        out[task] = Choice(CAIMEX.name, model, options)
    return out


def default_offline() -> dict[Task, str]:
    return {task: engines[0].name for task, engines in OFFLINE_ENGINES.items() if engines}


def settings_path(env: Mapping[str, str]) -> Path:
    return Path(env.get("INZWI_PROVIDERS_FILE") or os.environ.get("INZWI_PROVIDERS_FILE")
                or (config.PROJECT_ROOT / "providers.json"))


# ---------------------------------------------------------------------- checking one pick
def check_online(profile: Profile, task: Task, provider: str, model: str = "",
                 options: dict | None = None) -> tuple[Choice | None, str]:
    """(the choice, '') if the pick can work, else (None, why not in plain words)."""
    name = (provider or "").strip().lower().replace(" ", "")
    spec = profile.providers.get(name)
    if spec is None:
        known = ", ".join(display_name(n) for n in sorted(profile.providers))
        return None, f"I don't know a provider called {provider or 'that'}. I know {known}."
    if task not in spec.tasks:
        return None, f"{display_name(name)} can't do {task.value.replace('_', ' ')}."
    model = (model or spec.default_models.get(task) or "").strip()
    if not model:
        return None, f"Say which {display_name(name)} model to use for {task.value.replace('_', ' ')}."
    options = dict(options or {})
    if task is Task.TTS and "voice" not in options:
        options["voice"] = profile.auto[Task.TTS].options.get("voice", "alloy")
    if task is Task.TTS and name == CAIMEX.name and "native_model" not in options:
        native = profile.auto[Task.TTS].options.get("native_model")
        if native:
            options["native_model"] = native  # CAIMEx keeps its Shona voice when the English one changes
    return Choice(name, model, options), ""


def check_offline(task: Task, engine: str) -> str:
    """'' if the engine can do the task offline, else why not."""
    known = [e.name for e in OFFLINE_ENGINES.get(task, ())]
    if engine in known:
        return ""
    return f"There's no offline {engine or 'engine'} for {task.value.replace('_', ' ')}. I have {', '.join(known) or 'none'}."


# ---------------------------------------------------------------------- loading and saving
def load_profile(env: Mapping[str, str] | None = None, path: Path | str | None = None) -> Profile:
    """The profile from .env and providers.json. Never raises: problems are listed, not thrown."""
    env = os.environ if env is None else env
    profile = Profile(auto=auto_choices(env), offline=default_offline())
    file = Path(path) if path is not None else settings_path(env)
    data: dict = {}
    if file.is_file():
        try:
            data = json.loads(file.read_text(encoding="utf-8")) or {}
        except (OSError, ValueError) as exc:
            profile.problems.append(f"I couldn't read {file.name}: {exc}. Using the automatic choices.")
            data = {}
    mode = str(env.get("INZWI_MODELS") or data.get("mode") or "auto").strip().lower()
    if mode not in MODES:
        profile.problems.append(f"Unknown model mode '{mode}'; using auto.")
        mode = "auto"
    profile.mode = mode
    _add_custom_providers(profile, data.get("providers") or {})
    _apply_online(profile, data.get("online") or {})
    _apply_offline(profile, data.get("offline") or {})
    for problem in profile.problems:
        log.warning("[providers] %s", problem)
    return profile


def to_json(profile: Profile) -> dict:
    """What providers.json holds for this profile (never any key)."""
    offline: dict = {}
    defaults = default_offline()
    for task, engine in profile.offline.items():
        model = profile.offline_models.get(task)
        if engine == defaults.get(task) and not model:
            continue
        key = "chat" if task is Task.CHAT_FAST else task.value
        offline[key] = {"engine": engine, "model": model} if model else engine
    extra = {name: {"base_url": s.base_url, "key_env": s.key_env, "tasks": sorted(t.value for t in s.tasks),
                    "local": s.local, "about": s.about}
             for name, s in profile.providers.items() if name not in PROVIDERS}
    data: dict = {"mode": profile.mode,
                  "online": {task.value: {"provider": c.provider, "model": c.model, **c.options}
                             for task, c in profile.custom.items()},
                  "offline": offline}
    if extra:
        data["providers"] = extra
    return data


def save_profile(profile: Profile, path: Path | str) -> str:
    """Write providers.json. '' on success, else why not."""
    try:
        Path(path).write_text(json.dumps(to_json(profile), indent=2) + "\n", encoding="utf-8")
        return ""
    except OSError as exc:
        return f"I couldn't save the model settings: {exc}"


def _add_custom_providers(profile: Profile, specs: dict) -> None:
    for name, spec in specs.items():
        try:
            tasks = frozenset(t for t in (parse_task(x) for x in spec.get("tasks") or [t.value for t in Task]) if t)
            profile.providers[name] = ProviderSpec(
                name, str(spec["base_url"]), str(spec.get("key_env") or ""), "", tasks,
                local=bool(spec.get("local")), about=str(spec.get("about") or "Your own provider."))
        except (KeyError, TypeError, AttributeError) as exc:
            profile.problems.append(f"Provider '{name}' needs at least a base_url ({exc}); skipped.")


def _apply_online(profile: Profile, picks: dict) -> None:
    for key, pick in picks.items():
        task = parse_task(key)
        if task is None:
            profile.problems.append(f"Unknown task '{key}' in the online picks; skipped.")
            continue
        if isinstance(pick, str):  # shorthand: "vision": "openai"
            pick = {"provider": pick}
        pick = dict(pick or {})
        options = {k: v for k, v in pick.items() if k not in ("provider", "model")}
        choice, why = check_online(profile, task, str(pick.get("provider") or ""), str(pick.get("model") or ""), options)
        if choice is None:
            profile.problems.append(f"{why} Kept the automatic choice for {task.value}.")
            continue
        profile.custom[task] = choice


def _apply_offline(profile: Profile, picks: dict) -> None:
    for key, pick in picks.items():
        task = parse_task(key)
        engine, model = (pick.get("engine"), pick.get("model")) if isinstance(pick, dict) else (pick, None)
        engine = str(engine or "")
        if task is None:
            profile.problems.append(f"Unknown offline task '{key}'; skipped.")
            continue
        why = check_offline(task, engine)
        if why:
            profile.problems.append(f"{why} Kept {profile.offline.get(task, 'the default')}.")
            continue
        profile.offline[task] = engine
        if engine == "ollama":
            profile.offline_models[task] = str(model or OLLAMA_DEFAULT_MODEL)
        elif model:
            profile.offline_models[task] = str(model)
