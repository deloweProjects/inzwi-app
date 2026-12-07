"""Providers: the one place other modules get a model for a task.

    providers = Providers.from_env()
    route = providers.route(Task.VISION)      # provider, model, base URL, options
    client = providers.client(Task.VISION)    # an OpenAI-compatible client, or None (no key / no SDK)

Brain, speech and sight never read ``CAIMEX_*`` settings or open connections themselves: they ask
here (or ``main.py`` asks for them and passes the result in). Clients are opened once per provider
and shared. Each provider has its own breaker, so one provider being down doesn't switch off
another; CAIMEx keeps ``core.netstate.CAIMEX`` so everything that already watches it still works."""

from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from src.core import config, netstate
from src.providers.catalog import ProviderSpec, display_name
from src.providers.connect import open_client
from src.providers.profile import (Choice, Profile, check_offline, check_online, default_offline, load_profile,
                                   save_profile, settings_path)
from src.providers.tasks import SPOKEN, Task

log = logging.getLogger("inzwi.providers")


@dataclass(frozen=True)
class Route:
    task: Task
    provider: str
    model: str
    base_url: str
    api_key: str
    router: bool        # CAIMEx-style router: accepts routing_policy / retry / fallback_models
    local: bool
    options: dict

    @property
    def has_key(self) -> bool:
        return self.local or config.api_key_configured(self.api_key)


class Providers:
    def __init__(self, profile: Profile | None = None, env: Mapping[str, str] | None = None,
                 opener: Callable[[str, str], Any] = open_client, path: Path | str | None = None) -> None:
        self.env = os.environ if env is None else env
        self.path = Path(path) if path is not None else settings_path(self.env)
        self.profile = profile if profile is not None else load_profile(self.env, self.path)
        self._listeners: list[Callable[[], None]] = []
        self._opener = opener
        self._clients: dict[str, Any] = {}
        self._failed: dict[str, str] = {}
        self._breakers: dict[str, netstate.Breaker] = {"caimex": netstate.CAIMEX}
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, path: Path | str | None = None,
                 load_env: bool = True) -> "Providers":
        if load_env and env is None:
            config.load_env()
        env = os.environ if env is None else env
        file = Path(path) if path is not None else settings_path(env)
        return cls(load_profile(env, file), env, path=file)

    # ------------------------------------------------------------------ choices
    @property
    def mode(self) -> str:
        return self.profile.mode

    def choice(self, task: Task) -> Choice:
        return self.profile.online[task]

    def spec(self, name: str) -> ProviderSpec:
        return self.profile.providers[name]

    def route(self, task: Task) -> Route:
        choice = self.choice(task)
        spec = self.spec(choice.provider)
        base = (self.env.get(spec.url_env) if spec.url_env else "") or spec.base_url
        key = (self.env.get(spec.key_env) if spec.key_env else "") or ""
        return Route(task, spec.name, choice.model, base, key, spec.router, spec.local, dict(choice.options))

    def model(self, task: Task) -> str:
        return self.choice(task).model

    def provider(self, task: Task) -> str:
        return self.choice(task).provider

    def is_router(self, task: Task) -> bool:
        return self.spec(self.provider(task)).router

    def offline_engine(self, task: Task) -> str:
        return self.profile.offline.get(task, "")

    # ------------------------------------------------------------------ connections
    def use_client(self, provider: str, client: Any) -> None:
        """Hand in a ready client for a provider (tests, or a client built elsewhere)."""
        with self._lock:
            self._clients[provider] = client
            self._failed.pop(provider, None)

    def client(self, task: Task) -> Any | None:
        """The task's client, opened once per provider. None when there's no key or the SDK is missing."""
        route = self.route(task)
        with self._lock:
            if route.provider in self._clients:
                return self._clients[route.provider]
            if route.provider in self._failed:
                return None
            if not route.has_key:
                self._failed[route.provider] = f"{route.provider} has no API key (set {self.spec(route.provider).key_env})"
                log.warning("[providers] %s", self._failed[route.provider])
                return None
            try:
                client = self._opener(route.base_url, route.api_key)
            except Exception as exc:  # never crash start-up over a provider
                self._failed[route.provider] = f"couldn't open {route.provider}: {exc}"
                log.warning("[providers] %s", self._failed[route.provider])
                return None
            self._clients[route.provider] = client
            return client

    def problem(self, task: Task) -> str:
        """Why the task's provider isn't connected ('' if it is, or hasn't been tried)."""
        return self._failed.get(self.provider(task), "")

    def breaker(self, task: Task) -> netstate.Breaker:
        name = self.provider(task)
        with self._lock:
            if name not in self._breakers:
                self._breakers[name] = netstate.Breaker(name)
            return self._breakers[name]

    def available(self, task: Task) -> bool:
        return self.client(task) is not None and not self.breaker(task).is_down

    # ------------------------------------------------------------------ changing the setup
    def on_change(self, callback: Callable[[], None]) -> None:
        """Call ``callback`` after every change, so modules pick up new models at once."""
        self._listeners.append(callback)

    def _changed(self) -> str:
        """Save and tell everyone. Returns a save problem ('' when saved)."""
        problem = save_profile(self.profile, self.path)
        for callback in list(self._listeners):
            try:
                callback()
            except Exception as exc:  # one listener failing must not stop the others
                log.warning("[providers] change listener failed: %s", exc)
        return problem

    def set_mode(self, mode: str) -> str:
        """'auto' or 'custom'. Returns '' or why not."""
        mode = (mode or "").strip().lower()
        if mode not in ("auto", "custom"):
            return f"The model mode is auto or custom, not {mode}."
        self.profile.mode = mode
        return self._changed()

    def set_online(self, task: Task, provider: str, model: str = "") -> str:
        """Use ``provider`` (and ``model``, or its default) for ``task``; turns custom mode on.
        Returns '' or why not; a refused pick changes nothing."""
        choice, why = check_online(self.profile, task, provider, model)
        if choice is None:
            return why
        spec = self.spec(choice.provider)
        key = (self.env.get(spec.key_env) if spec.key_env else "") or ""
        if not spec.local and spec.key_env and not config.api_key_configured(key):
            return (f"I don't have a key for {display_name(spec.name)} yet. Add {spec.key_env} to the .env file, "
                    "then ask me again.")
        with self._lock:
            self._failed.pop(choice.provider, None)
        self.profile.custom[task] = choice
        self.profile.mode = "custom"
        return self._changed()

    def clear_online(self, task: Task) -> str:
        """Back to CAIMEx's choice for one task."""
        self.profile.custom.pop(task, None)
        return self._changed()

    def set_offline(self, task: Task, engine_name: str, model: str = "") -> str:
        why = check_offline(task, engine_name)
        if why:
            return why
        self.profile.offline[task] = engine_name
        if model or engine_name == "ollama":
            from src.providers.catalog import OLLAMA_DEFAULT_MODEL

            self.profile.offline_models[task] = model or self.profile.offline_models.get(task) or OLLAMA_DEFAULT_MODEL
        else:
            self.profile.offline_models.pop(task, None)
        return self._changed()

    def reconnect(self, provider: str = "caimex") -> None:
        """The provider's key or address changed (an Inzwi account was made, or a key saved): drop its
        open connection and tell everyone, so the next request uses the new one. Nothing is saved."""
        with self._lock:
            self._clients.pop(provider, None)
            self._failed.pop(provider, None)
        for callback in list(self._listeners):
            try:
                callback()
            except Exception as exc:
                log.warning("[providers] change listener failed: %s", exc)

    def reset(self) -> str:
        """Everything back to the defaults: CAIMEx chooses, default offline engines."""
        self.profile.mode = "auto"
        self.profile.custom.clear()
        self.profile.offline = default_offline()
        self.profile.offline_models.clear()
        return self._changed()

    # ------------------------------------------------------------------ offline chat
    def offline_chat(self) -> tuple[Any, str, netstate.Breaker] | None:
        """(client, model, breaker) for a local chat model when the user picked one (Ollama), else None."""
        if self.profile.offline.get(Task.CHAT_FAST) != "ollama":
            return None
        spec = self.profile.providers["ollama"]
        model = self.profile.offline_models.get(Task.CHAT_FAST) or ""
        with self._lock:
            client = self._clients.get("ollama")
            if client is None and "ollama" not in self._failed:
                base = (self.env.get(spec.url_env) if spec.url_env else "") or spec.base_url
                try:
                    client = self._opener(base, "")
                    self._clients["ollama"] = client
                except Exception as exc:
                    self._failed["ollama"] = f"couldn't open ollama: {exc}"
                    log.warning("[providers] %s", self._failed["ollama"])
            if "ollama" not in self._breakers:
                self._breakers["ollama"] = netstate.Breaker("ollama")
            breaker = self._breakers["ollama"]
        return (client, model, breaker) if client is not None and model else None

    # ------------------------------------------------------------------ for people
    def summary(self) -> list[tuple[Task, str, str]]:
        return [(task, self.provider(task), self.model(task)) for task in Task]

    def describe(self) -> str:
        """A short spoken summary of the model setup, ending with what the user can say."""
        if self.mode == "auto":
            head = "Everything goes through CAIMEx, the default."
        else:
            custom = [f"{SPOKEN[t]} uses {display_name(c.provider)}"
                      + (" (CAIMEx chooses)" if c.model == "caimex/auto" else "" if c.provider != "caimex" else f" {c.model}")
                      for t, c in self.profile.custom.items()]
            head = ("Custom models: " + ", ".join(custom) + ". Everything else uses CAIMEx's choice.") if custom else (
                "You're on custom models, but you haven't picked any yet, so CAIMEx chooses.")
        offline = []
        voice = self.profile.offline.get(Task.TTS)
        if voice and voice != default_offline().get(Task.TTS):
            offline.append(f"the {VOICE_NAMES.get(voice, voice)} voice")
        if self.profile.offline.get(Task.CHAT_FAST) == "ollama":
            offline.append(f"the local model {self.profile.offline_models.get(Task.CHAT_FAST, '')} when offline")
        if offline:
            head += " I'm using " + " and ".join(offline) + "."
        tip = ("You can say: use OpenAI for seeing." if self.mode == "auto"
               else "Say let CAIMEx choose to go back to automatic.")
        return f"{head} {tip}"


VOICE_NAMES = {"kokoro": "natural", "mms": "Meta", "sapi": "Windows"}
