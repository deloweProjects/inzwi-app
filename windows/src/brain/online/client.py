"""CAIMEx OpenAI-compatible client + 2-model router + error handling. Owner: Cloud Agent.

Implements contracts.Brain.

Routing (spec §4):
  * ``ModelTier.FAST``      -> clicks, navigation, typing, scrolling, language switches.
  * ``ModelTier.REASONING`` -> summarize / explain / read the page, complex questions.

Fallback chain per request: tier primary model -> ``CAIMEX_<TIER>_FALLBACK_MODELS`` -> the other
tier's primary. Each attempt that fails (network/API error or unparseable JSON) moves to the next.
If everything fails, ``plan()`` returns a ``speak_only`` plan with a localized offline reply (or a
local language-switch confirmation, so switching works offline). It never raises.
"""

from __future__ import annotations

import base64
import concurrent.futures
import json
import logging
import os
import re
import threading
import time
from typing import Any

from src.core import config  # first: loads .env before the module-level settings below are read
from src.core import netstate, prompts
from src.core.contracts import (
    ACTIONS,
    TERMINAL_ACTIONS,
    ActionPlan,
    LanguageMode,
    ModelTier,
    RiskLevel,
    ScreenSnapshot,
)

from src.providers import Providers, Task  # noqa: E402

log = logging.getLogger("inzwi.caimex")

OFFLINE_REPLY = "I couldn't reach CAIMEx right now. Please check your connection and try again."
# Offline chat on a local model (Ollama), when the user picked one.
LOCAL_TIMEOUT_S = float(os.getenv("INZWI_LOCAL_MODEL_TIMEOUT_S", "25"))
LOCAL_MAX_TOKENS = 220
LOCAL_CHAT_RULES = (
    "You are Inzwi, a warm voice companion for a blind person, running on their own computer. We are offline: "
    "you can talk, but you cannot use the internet or control the computer right now. Answer in plain spoken "
    "text, at most 3 short sentences, no markdown, no lists, no emojis. If they ask for something that needs "
    "the internet or the computer (opening apps, email, news), say you can't do that while offline and that "
    "instant commands still work, like what time is it, read the screen, or what's in front of me.")
# Seconds before a slow translation is hedged with a second model (0 = hedge at once).
TRANSLATE_HEDGE_S = float(os.getenv("CAIMEX_TRANSLATE_HEDGE_S", "1.5"))
_TRANSLATE_POOL: concurrent.futures.ThreadPoolExecutor | None = None
_TRANSLATE_POOL_LOCK = threading.Lock()


def _translate_pool() -> concurrent.futures.ThreadPoolExecutor:
    global _TRANSLATE_POOL
    with _TRANSLATE_POOL_LOCK:
        if _TRANSLATE_POOL is None:
            _TRANSLATE_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix="inzwi-translate")
        return _TRANSLATE_POOL
DEFAULT_BASE_URL = "https://api.caimex.ai/v1"

# Words that send a request to the REASONING tier (EN / SN / ND).
_REASONING_PATTERNS: tuple[str, ...] = (
    r"summari[sz]e", r"summary", r"explain", r"describe", r"\bread\b", r"main points?",
    r"key points?", r"what (?:is|does) (?:this|the) (?:page|form|document|pdf|screen)",
    r"what(?:'s| is) on (?:this|the) (?:page|screen)", r"tell me about", r"overview",
    r"what (?:should|do) i (?:do|fill)", r"how do i", r"analy[sz]e", r"compare", r"why",
    r"deadline", r"requirements?",
    # Shona
    r"pfupikisa", r"tsanangura", r"verenga", r"ndiudze", r"chii chiri",
    # Ndebele / isiZulu
    r"fingqa", r"chaza", r"\bfunda\b", r"ngitshele", r"yini lokhu",
)
_FAST_PATTERNS: tuple[str, ...] = (
    r"\bclick\b", r"\bpress\b", r"\bopen\b", r"\bgo to\b", r"\bselect\b", r"\btype\b",
    r"\benter\b", r"\bscroll\b", r"\bfind\b", r"\bfocus\b", r"\bcheck the\b",
    r"tinya", r"baya", r"dzvanya", r"vhura", r"cofa", r"vula",
)
_LONG_QUESTION_WORDS = 18

# Actions whose argument travels in text_input.
_TEXT_ACTIONS = ("type", "open_app", "open_url", "press_key", "hotkey", "switch_window", "web_search")
from src.safety.risk import is_high_risk_text  # noqa: E402
from src.actions.inputs import normalize_hotkey, normalize_key, normalize_url  # noqa: E402,F401  (re-exported)


def parse_tasks(raw: Any) -> list[dict] | None:
    """The brain's checklist: [{"task": "open Gmail", "done": true}, ...] or None (fewer than 2 parts)."""
    if not isinstance(raw, list):
        return None
    out = []
    for item in raw[:8]:
        if isinstance(item, str):
            item = {"task": item, "done": False}
        if isinstance(item, dict) and str(item.get("task") or "").strip():
            out.append({"task": str(item["task"]).strip()[:120], "done": _as_bool(item.get("done"), False)})
    return out if len(out) >= 2 else None


def _env_list(name: str) -> list[str]:
    return [m.strip() for m in os.getenv(name, "").split(",") if m.strip()]


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    return default


BUSY_RETRY_S = 1.5


# CAIMEx reserves (prompt tokens + max_tokens) from the key's budget BEFORE answering; without
# max_tokens it reserves the model's whole output limit. When the budget can't cover that it
# answers 402 "Budget limit reached (too many concurrent requests)" - not a load problem, so
# waiting and retrying the same request never helps.
PLAN_MAX_TOKENS = int(os.getenv("CAIMEX_PLAN_MAX_TOKENS", "800"))
TEXT_MAX_TOKENS = int(os.getenv("CAIMEX_TEXT_MAX_TOKENS", "500"))
# Reasoning tokens count against max_tokens, so the tiers that think get more room.
TIER_MAX_TOKENS: dict[ModelTier, int] = {
    ModelTier.FAST: int(os.getenv("CAIMEX_FAST_MAX_TOKENS", "1500")),
    ModelTier.REASONING: int(os.getenv("CAIMEX_REASONING_MAX_TOKENS", "4000")),
}
# CAIMEx retries the same model on these before moving down the fallback chain (non-streaming only).
GATEWAY_RETRY = {"max_attempts": 2, "backoff_ms": 400, "on": [429, 500, 502, 503, 504]}


def _is_budget(exc: BaseException) -> bool:
    return "budget" in str(exc).lower()


def _is_auth(exc: BaseException) -> bool:
    """CAIMEx answered but rejected the API key (HTTP 401 / 403): a setup problem, not the network."""
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    return status in (401, 403)


def _is_busy(exc: BaseException) -> bool:
    """CAIMEx answered but refused for load / concurrency (HTTP 402 'too many concurrent requests', 429)."""
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    return status in (402, 429) or "concurrent" in str(exc).lower() or "rate limit" in str(exc).lower()


def speakable(text: str) -> str:
    """Strip markdown, links, URLs and list markers so text reads naturally aloud."""
    t = re.sub(r"\(\s*\[([^\]]+)\]\([^)]*\)\s*\)", r"(\1)", text or "")  # ([site](url)) -> (site)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)  # [text](url) -> text
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"\s*\(\s*(?:www\.)?[\w-]+(?:\.[\w-]+)+[^()\s]*\s*\)", "", t)  # (dailynews.co.zw)
    t = re.sub(r"[*_#`>]+", "", t)
    t = re.sub(r"^\s*(?:[-•]|\d+[.)])\s+", "", t, flags=re.M)
    t = re.sub(r"\(\s*\)", "", t)
    t = re.sub(r"\s*\n+\s*", " ", t)
    return re.sub(r"\s{2,}", " ", t).strip()


class CaimexError(Exception):
    """Raised for unrecoverable CAIMEx failures (callers should still never crash)."""


class CaimexClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        *,
        openai_client: Any | None = None,
        load_env: bool = True,
        providers: Any | None = None,
    ) -> None:
        """Load config from .env (CAIMEX_*), build the openai.OpenAI client.

        ``openai_client`` lets tests (or main.py) inject a pre-built / mocked client.
        A missing API key does not raise: ``plan()`` will just return offline replies.
        """
        if load_env:
            config.load_env()  # the project's .env (already loaded on import; idempotent)
        # Which provider and model does each job (src/providers): CAIMEx by default.
        self.providers = providers if providers is not None else Providers.from_env(load_env=False)
        fast = self.providers.route(Task.CHAT_FAST)
        self.api_key = api_key or fast.api_key
        self.base_url = base_url or fast.base_url
        self.models: dict[ModelTier, str] = {
            ModelTier.FAST: self.providers.model(Task.CHAT_FAST),
            ModelTier.REASONING: self.providers.model(Task.CHAT_DEEP),
        }
        self.routing_policies: dict[ModelTier, str] = {
            ModelTier.FAST: os.getenv("CAIMEX_FAST_ROUTING_POLICY", "latency-first"),
            ModelTier.REASONING: os.getenv("CAIMEX_REASONING_ROUTING_POLICY", "quality-first"),
        }
        self.fallback_models: dict[ModelTier, list[str]] = {
            ModelTier.FAST: _env_list("CAIMEX_FAST_FALLBACK_MODELS"),
            ModelTier.REASONING: _env_list("CAIMEX_REASONING_FALLBACK_MODELS"),
        }
        self.vision_model = self.providers.model(Task.VISION)
        # Measured 2026-12-05 on SN/ND requests: glm-5.3-flash 1.28 s median, mistral-small 1.47 s,
        # gpt-6-luna 2.17 s, gemini-3.6-flash 2.73 s; all four translated correctly.
        self.translate_model = self.providers.model(Task.TRANSLATE)
        # The hedge and busy-fallback models below are CAIMEx model names: only used on CAIMEx.
        self.translate_hedge_model = (os.getenv("CAIMEX_TRANSLATE_HEDGE_MODEL", "deepseek-v4-flash").strip()
                                      if self.providers.is_router(Task.TRANSLATE) else "")
        # CAIMEx's "402 Budget limit reached (too many concurrent requests)" hits one route at a time:
        # live logs show caimex/auto refused while gemini-3.6-flash answered the same second. So a
        # busy router falls straight through to this direct model instead of waiting on the router.
        self.busy_fallback_model = (os.getenv("CAIMEX_BUSY_FALLBACK_MODEL", "gemini-3.6-flash").strip()
                                    if self.providers.is_router(Task.CHAT_FAST) else "")
        self.search_model = self.providers.model(Task.SEARCH)
        self.timeouts: dict[ModelTier, float] = {
            ModelTier.FAST: float(os.getenv("CAIMEX_FAST_TIMEOUT", "12")),
            ModelTier.REASONING: float(os.getenv("CAIMEX_REASONING_TIMEOUT", "30")),
        }
        self.last_tier: ModelTier = ModelTier.FAST
        self.last_busy = self.last_budget = self.last_auth = False
        self.missing_key = False
        self._busy_sleep = __import__("time").sleep
        self.last_model: str | None = None
        self.last_error: str | None = None
        # McpHub.catalog (set by main): MCP tools the brain may call with "mcp_call".
        self.tools_catalog: Any | None = None
        self.mcp: Any | None = None  # McpHub (set by main): native MCP function tools in tool mode
        # Agentic mode (src/caimex_agent.py): native function calling + reasoning effort per tier.
        self.native_tools = os.getenv("CAIMEX_NATIVE_TOOLS", "1").strip().lower() not in ("0", "false", "off")
        self.reasoning_effort: dict[ModelTier, str] = {
            ModelTier.FAST: os.getenv("CAIMEX_FAST_REASONING", "low").strip(),
            ModelTier.REASONING: os.getenv("CAIMEX_REASONING_REASONING", "medium").strip(),
        }
        self._agent: Any | None = None
        # Models refused by the plan (all session) or down with "Retry in N s" (for N s): skipped.
        from src.brain.online.model_health import ModelHealth

        self.health = ModelHealth()
        # Out of credit or just busy? CAIMEx's 402 says "Budget limit reached" for both; its free
        # /v1/key endpoint tells them apart (providers/credit.py). Out of credit -> offline mode.
        from src.providers import CreditCheck

        self.credit = CreditCheck(fetch=lambda _client: self.budget_status())

        # One client per task. An injected client, or an explicit key / URL, serves every task.
        self._clients: dict[Task, Any | None] = {}
        shared: Any | None = openai_client
        if shared is None and (api_key or base_url):
            if config.api_key_configured(self.api_key):
                try:
                    from src.providers.connect import open_client

                    shared = open_client(self.base_url, self.api_key)
                except Exception as exc:  # never crash on init
                    self.last_error = f"openai init failed: {exc}"
                    log.warning(self.last_error)
        if shared is not None or api_key or base_url:
            self._clients = {}  # every task follows self._client (which callers may swap)
            self._client: Any | None = shared
        else:
            self._clients = {task: self.providers.client(task) for task in Task}
            self._client = self._clients[Task.CHAT_FAST]
            # A model change (by voice or in the settings) takes effect on the next request.
            self.providers.on_change(self.refresh_models)
        if self._client is None and not fast.has_key and not (api_key and config.api_key_configured(api_key)):
            self.last_error = "CAIMEX_API_KEY is not set" if fast.provider == "caimex" else (
                f"no API key for {fast.provider}")
            self.missing_key = True
            log.warning("%s: add it to %s", self.last_error, config.ENV_FILE)
        elif self._client is None and not self.last_error:
            self.last_error = self.providers.problem(Task.CHAT_FAST) or None

    def refresh_models(self) -> None:
        """Re-read every model and client from providers (called after the user changes them)."""
        pv = self.providers
        self.models = {ModelTier.FAST: pv.model(Task.CHAT_FAST), ModelTier.REASONING: pv.model(Task.CHAT_DEEP)}
        self.vision_model = pv.model(Task.VISION)
        self.translate_model = pv.model(Task.TRANSLATE)
        self.search_model = pv.model(Task.SEARCH)
        self.translate_hedge_model = (os.getenv("CAIMEX_TRANSLATE_HEDGE_MODEL", "deepseek-v4-flash").strip()
                                      if pv.is_router(Task.TRANSLATE) else "")
        self.busy_fallback_model = (os.getenv("CAIMEX_BUSY_FALLBACK_MODEL", "gemini-3.6-flash").strip()
                                    if pv.is_router(Task.CHAT_FAST) else "")
        if self._clients:  # per-provider clients (not one injected client)
            self._clients = {task: pv.client(task) for task in Task}
            self._client = self._clients[Task.CHAT_FAST]
            if self._client is not None:  # a key arrived (an Inzwi account was made): no longer missing
                self.missing_key = False
                self.last_error = None
        log.info("[providers] models now: %s", ", ".join(f"{t.value}={p}/{m}" for t, p, m in pv.summary()))

    # ------------------------------------------------------------------ #
    @property
    def openai(self) -> Any:
        """The quick-chat client (kept for older callers). May be None. Use client_for / client_task."""
        return self._client

    _TIER_TASK = {ModelTier.FAST: Task.CHAT_FAST, ModelTier.REASONING: Task.CHAT_DEEP}

    def client_task(self, task: Task) -> Any | None:
        """The client for a job (providers decides which provider serves it)."""
        return self._clients.get(task, self._client)

    def client_for(self, tier: ModelTier) -> Any | None:
        return self.client_task(self._TIER_TASK[tier])

    def is_router(self, tier: ModelTier) -> bool:
        """True when this tier's provider is a CAIMEx-style router that takes routing / retry fields."""
        return self.providers.is_router(self._TIER_TASK[tier])

    # ------------------------------------------------------------------ #
    def choose_tier(self, user_text: str) -> ModelTier:
        """FAST for navigation/clicks/language switches; REASONING for summarize/explain."""
        text = (user_text or "").lower().strip()
        if not text or prompts.detect_language_switch(text) is not None:
            return ModelTier.FAST
        if any(re.search(p, text) for p in _REASONING_PATTERNS):
            return ModelTier.REASONING
        if any(re.search(p, text) for p in _FAST_PATTERNS):
            return ModelTier.FAST
        # Long free-form questions benefit from the reasoning model.
        if len(text.split()) >= _LONG_QUESTION_WORDS or (
            text.endswith("?") and len(text.split()) >= 8
        ):
            return ModelTier.REASONING
        return ModelTier.FAST

    # ------------------------------------------------------------------ #
    def _attempts(self, tier: ModelTier) -> list[tuple[ModelTier, str, str | None]]:
        """Ordered, de-duplicated (tier, model, routing_policy) attempts."""
        other = ModelTier.REASONING if tier is ModelTier.FAST else ModelTier.FAST
        raw = [(tier, self.models[tier], self.routing_policies[tier])]
        raw += [(tier, m, None) for m in self.fallback_models[tier]]
        raw.append((other, self.models[other], self.routing_policies[other]))
        if getattr(self, "busy_fallback_model", ""):
            raw.append((tier, self.busy_fallback_model, None))
        seen: set[tuple[str, str | None]] = set()
        out = []
        for t, model, policy in raw:
            key = (model, policy if model.startswith("caimex/") else None)
            if key in seen:
                continue
            seen.add(key)
            out.append((t, model, policy))
        health = getattr(self, "health", None)
        if health is not None:
            usable = [a for a in out if not health.is_skipped(a[1])]
            if usable:  # every model skipped: try them all anyway rather than not at all
                skipped = [a[1] for a in out if a not in usable]
                if skipped:
                    log.info("[models] skipping %s", ", ".join(skipped))
                return usable
        return out

    def note_model_failure(self, model: str, exc: BaseException) -> None:
        """Remember a model the plan refuses, or one that is down for a while (see model_health)."""
        health = getattr(self, "health", None)
        if health is not None:
            health.note_failure(model, exc)

    def _gateway_fallbacks(self, tier: ModelTier) -> list[str]:
        """The tier's fallback models for CAIMEx's own fallback_models field, minus skipped ones."""
        health = getattr(self, "health", None)
        models = self.fallback_models[tier]
        return health.usable(models) if health is not None else list(models)

    def _complete(
        self, tier: ModelTier, model: str, policy: str | None, messages: list[dict]
    ) -> str:
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "timeout": self.timeouts[tier],
            "max_tokens": PLAN_MAX_TOKENS,
        }
        extra: dict[str, Any] = {}
        if self.is_router(tier):  # CAIMEx's own request fields; other providers reject them
            extra["retry"] = dict(GATEWAY_RETRY)
            if model.startswith("caimex/") and policy:
                extra["routing_policy"] = policy  # NOTE: CAIMEx ignores this for caimex/auto (docs)
            fallbacks = self._gateway_fallbacks(tier)
            if fallbacks and model == self.models[tier]:
                extra["fallback_models"] = fallbacks
        if extra:
            kwargs["extra_body"] = extra
        resp = self.client_for(tier).chat.completions.create(**kwargs)
        content = resp.choices[0].message.content
        if not content or not str(content).strip():
            raise CaimexError("empty completion")
        return str(content)

    def plan(
        self,
        user_text: str,
        snapshot: ScreenSnapshot,
        language_mode: LanguageMode,
        *,
        history: list[str] | None = None,
        step: int = 1,
        final: bool = False,
        context: dict | None = None,
    ) -> ActionPlan:
        """Route to the right tier, call chat completions (JSON mode), validate, return ActionPlan.

        Multi-step: the agent loop passes ``history`` (one line per finished step) and ``step``;
        ``final=True`` forces a spoken answer. On any network/API/parse error, return a
        speak_only ActionPlan with OFFLINE_REPLY. Never raises.
        """
        try:
            language_mode = LanguageMode(language_mode)
        except Exception:
            language_mode = LanguageMode.EN
        tier = self.choose_tier(user_text)
        self.last_tier = tier
        switch = prompts.detect_language_switch(user_text) if step <= 1 else None

        if self._client is None:
            return self._local_fallback(user_text, language_mode, tier, switch)
        if netstate.CAIMEX.is_down:  # offline mode: answer locally at once
            self.last_error = f"offline mode ({netstate.CAIMEX.seconds_left:.0f} s left)"
            return self._local_fallback(user_text, language_mode, tier, switch)

        if self.native_tools:
            plan = self._plan_with_tools(user_text, snapshot, language_mode, tier, history=history,
                                         step=step, final=final, context=context)
            if plan is not None:
                return self._apply_switch_backstop(plan, switch)
            if netstate.CAIMEX.is_down or self.last_budget:
                return self._local_fallback(user_text, language_mode, tier, switch)

        user_msg = prompts.build_user_message(
            user_text, snapshot, language_mode, history=history, step=step, final=final, context=context
        )
        errors: list[str] = []
        self.last_busy = self.last_budget = self.last_auth = False
        attempts = self._attempts(tier)
        catalog = self._catalog()
        for index, (attempt_tier, model, policy) in enumerate(attempts):
            messages = [
                {"role": "system", "content": prompts.build_system_prompt(language_mode, attempt_tier, catalog)},
                {"role": "user", "content": user_msg},
            ]
            try:
                try:
                    raw = self._complete(attempt_tier, model, policy, messages)
                except Exception as exc:
                    if not _is_busy(exc) or _is_budget(exc)                             or any(m != model for _t, m, _p in attempts[index + 1:]):
                        raise  # busy: a different model has its own budget, try it at once
                    # 402/429 "too many concurrent requests": CAIMEx is reachable but busy. A short
                    # back-off almost always clears it; the user hears the acknowledgement meanwhile.
                    log.warning("CAIMEx busy (%s); retrying in %.1f s", type(exc).__name__, BUSY_RETRY_S)
                    self._busy_sleep(BUSY_RETRY_S)
                    raw = self._complete(attempt_tier, model, policy, messages)
                plan = self._parse_strict(raw, attempt_tier, snapshot, language_mode, user_text)
                if final and plan.action not in TERMINAL_ACTIONS:
                    plan.action, plan.element_id, plan.text_input = "speak_only", None, None
                    plan.done = True
            except Exception as exc:  # network, API, timeout, bad JSON — try next
                self.last_busy = _is_busy(exc)
                self.last_auth = _is_auth(exc)
                self.note_model_failure(model, exc)
                errors.append(f"{model}[{attempt_tier.value}]: {type(exc).__name__}: {exc}")
                log.warning("CAIMEx attempt failed: %s", errors[-1])
                if self._out_of_credit(exc):
                    break  # no credit: another model costs money too
                if netstate.CAIMEX.record_failure(exc):
                    break  # host unreachable: another model on the same host won't help
                continue
            netstate.CAIMEX.mark_up()
            self.last_tier, self.last_model, self.last_error = attempt_tier, model, None
            return self._apply_switch_backstop(plan, switch)

        self.last_error = "; ".join(errors) or "unknown error"
        return self._local_fallback(user_text, language_mode, tier, switch)

    # ------------------------------------------------------------------ #
    # ------------------------------------------------------------------ agentic (tool) mode
    def _plan_with_tools(self, user_text: str, snapshot: ScreenSnapshot, language_mode: LanguageMode,
                         tier: ModelTier, *, history: list[str] | None, step: int, final: bool,
                         context: dict | None) -> ActionPlan | None:
        """Native tool-calling plan (src/caimex_agent.py). None = fall back to JSON mode."""
        from src.brain.online.tool_agent import ToolAgent

        if self._agent is None:
            self._agent = ToolAgent(self)
        self.last_busy = self.last_budget = False
        try:
            plan = self._agent.plan(user_text, snapshot, language_mode, tier, history=list(history or []),
                                    step=step, final=final, context=context)
        except Exception as exc:
            self._agent.reset()
            self.last_error = f"tool mode: {exc}"
            log.warning("CAIMEx tool mode failed, using JSON mode: %s", exc)
            return None
        if final and plan.action not in TERMINAL_ACTIONS and plan.new_language is None:
            plan.action, plan.element_id, plan.text_input, plan.done = "speak_only", None, None, True
        self.last_error = None
        return plan

    def tool_request(self, tier: ModelTier, model: str, messages: list[dict], tools: list[dict],
                     tool_choice: Any, session: str) -> dict:
        """chat.completions kwargs for tool mode, using CAIMEx's agentic request fields."""
        extra: dict[str, Any] = {}
        if self.is_router(tier):  # CAIMEx's agentic request fields
            extra = {"session_id": session, "retry": dict(GATEWAY_RETRY)}
            fallbacks = self._gateway_fallbacks(tier)
            if fallbacks and model == self.models[tier] and not model.startswith("caimex/"):
                extra["fallback_models"] = fallbacks
        effort = self.reasoning_effort.get(tier)
        if effort and effort.lower() not in ("", "off", "none"):
            extra["reasoning_effort"] = effort
        return {
            "model": model,
            "messages": messages,
            "tools": tools,
            "tool_choice": tool_choice,
            "parallel_tool_calls": True,
            "max_tokens": TIER_MAX_TOKENS[tier],
            "timeout": self.timeouts[tier] + (10 if tier is ModelTier.REASONING else 5),
            "extra_body": extra,
        }

    def note_success(self, tier: ModelTier, served_model: str) -> None:
        netstate.CAIMEX.mark_up()
        self.last_tier, self.last_model, self.last_error = tier, served_model, None

    @staticmethod
    def _is_busy_exc(exc: BaseException) -> bool:
        return _is_busy(exc)

    def _is_budget_exc(self, exc: BaseException) -> bool:
        return self._out_of_credit(exc)

    def _out_of_credit(self, exc: BaseException) -> bool:
        """True if ``exc`` means the AI credit is really gone (asked the provider, see
        providers/credit.py). Then offline mode starts and stays until the credit check passes."""
        credit = getattr(self, "credit", None)
        if credit is None or not credit.out_of_credit(exc, self._client):
            self.last_budget = False
            return False
        self.last_budget = True
        netstate.CAIMEX.mark_no_credit(f"{type(exc).__name__}: {exc}")
        return True

    def can_spend(self) -> bool | None:
        """For the health check: can the key spend again? (True / False / None = can't tell)."""
        credit = getattr(self, "credit", None)
        return credit.can_spend(self._client, fresh=True) if credit is not None else None

    def budget_status(self) -> dict | None:
        """CAIMEx GET /v1/key (free, not rate-limited): can_spend, remaining. None on failure."""
        if self._client is None:
            return None
        try:
            resp = self._client.get("/key", cast_to=object)
            return resp if isinstance(resp, dict) else None
        except Exception as exc:
            log.info("budget check failed: %s", exc)
            return None

    def _catalog(self) -> str:
        try:
            return self.tools_catalog() if callable(self.tools_catalog) else ""
        except Exception:
            return ""

    def _local_fallback(
        self,
        user_text: str,
        language_mode: LanguageMode,
        tier: ModelTier,
        switch: LanguageMode | None,
    ) -> ActionPlan:
        if switch is not None:
            # Language switching must work even with no network.
            return ActionPlan(
                action="speak_only", element_id=None, text_input=None,
                reply=prompts.localized(prompts.SWITCH_CONFIRMATIONS, switch),
                new_language=switch, risk=RiskLevel.LOW, model_tier=ModelTier.FAST,
                reason="Local language switch (CAIMEx unavailable).",
            )
        lang = prompts.resolve_reply_language(language_mode, user_text)
        local = self._ask_local_model(user_text, lang)
        if local:
            return ActionPlan(
                action="speak_only", element_id=None, text_input=None, reply=local,
                new_language=None, risk=RiskLevel.LOW, model_tier=tier,
                reason=f"Answered by the local model (CAIMEx unavailable: {self.last_error or 'no client'})",
            )
        if getattr(self, "missing_key", False):
            reply = prompts.localized(prompts.MISSING_KEY_REPLIES, lang)
        elif getattr(self, "last_auth", False):
            reply = prompts.localized(prompts.AUTH_REPLIES, lang)
        elif getattr(self, "last_budget", False):
            reply = prompts.localized(prompts.BUDGET_REPLIES, lang)
        elif getattr(self, "last_busy", False):
            reply = prompts.localized(prompts.BUSY_REPLIES, lang)
        else:
            reply = OFFLINE_REPLY if lang is LanguageMode.EN else prompts.localized(prompts.OFFLINE_REPLIES, lang)
        return ActionPlan(
            action="speak_only", element_id=None, text_input=None, reply=reply,
            new_language=None, risk=RiskLevel.LOW, model_tier=tier,
            reason=f"CAIMEx unavailable: {self.last_error or 'no client'}",
        )

    def _ask_local_model(self, user_text: str, lang: LanguageMode) -> str:
        """Offline chat on the user's local model (providers: offline chat = ollama). '' if none or it fails.
        It only talks: it can't control the computer or use the internet."""
        pv = getattr(self, "providers", None)
        found = pv.offline_chat() if pv is not None and hasattr(pv, "offline_chat") else None
        if not found or not (user_text or "").strip():
            return ""
        client, model, breaker = found
        if breaker.is_down:
            return ""
        try:
            resp = client.chat.completions.create(
                model=model, temperature=0.4, max_tokens=LOCAL_MAX_TOKENS, timeout=LOCAL_TIMEOUT_S,
                messages=[{"role": "system", "content": LOCAL_CHAT_RULES + " " + prompts.LANGUAGE_RULES[lang]},
                          {"role": "user", "content": user_text}])
            breaker.mark_up()
            return speakable(str(resp.choices[0].message.content or "")).strip()
        except Exception as exc:
            breaker.record_failure(exc)
            log.warning("local model failed: %s", exc)
            return ""

    @staticmethod
    def _apply_switch_backstop(plan: ActionPlan, switch: LanguageMode | None) -> ActionPlan:
        """If the user clearly asked to switch language but the LLM missed it, enforce it."""
        if switch is not None and plan.new_language is None:
            plan.new_language = switch
            plan.action, plan.element_id, plan.text_input = "speak_only", None, None
            plan.reply = prompts.localized(prompts.SWITCH_CONFIRMATIONS, switch)
        return plan

    # ------------------------------------------------------------------ #
    @staticmethod
    def extract_json(raw: str) -> dict:
        """Recover a JSON object from messy LLM output (fences, prose, trailing commas, quotes)."""
        if raw is None:
            raise ValueError("no content")
        text = str(raw).strip()
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
        candidates = [text]
        start = text.find("{")
        if start != -1:
            depth, in_str, esc = 0, False, False
            for i in range(start, len(text)):
                ch = text[i]
                if in_str:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == '"':
                        in_str = False
                    continue
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        candidates.append(text[start : i + 1])
                        break
            else:
                # Truncated object: close it.
                candidates.append(text[start:] + "}" * max(depth, 1))
        for cand in candidates:
            for fixed in (
                cand,
                re.sub(r",\s*([}\]])", r"\1", cand),
                re.sub(r",\s*([}\]])", r"\1", cand)
                .replace("'", '"')
                .replace(": None", ": null")
                .replace(": True", ": true")
                .replace(": False", ": false"),
            ):
                try:
                    data = json.loads(fixed)
                except Exception:
                    continue
                if isinstance(data, dict):
                    return data
        raise ValueError(f"unparseable JSON: {text[:120]!r}")

    def _parse_strict(
        self,
        raw_json: str,
        tier: ModelTier,
        snapshot: ScreenSnapshot,
        language_mode: LanguageMode = LanguageMode.EN,
        user_text: str = "",
    ) -> ActionPlan:
        """Parse + validate; raises ValueError only if no JSON object can be recovered."""
        data = self.extract_json(raw_json)
        reply_lang = prompts.resolve_reply_language(language_mode, user_text)

        action = str(data.get("action") or "speak_only").strip().lower()
        if action not in ACTIONS:
            action = "speak_only"

        element_id = data.get("element_id")
        if isinstance(element_id, float) and element_id.is_integer():
            element_id = int(element_id)
        element_id = None if element_id in (None, "", "null") else str(element_id).strip()
        elements = {str(e.id): e for e in (snapshot.elements or [])}

        text_input = data.get("text_to_type", data.get("text_input"))
        text_input = None if text_input in (None, "") else str(text_input)

        reply = str(data.get("reply") or "").strip()
        reason = data.get("risk_reason") or data.get("reason") or ""
        email: dict | None = None
        tool: dict | None = None

        new_language = data.get("new_language")
        try:
            new_language = LanguageMode(str(new_language).lower()) if new_language else None
        except ValueError:
            new_language = None

        # Grounding: no hallucinated / missing element ids.
        if action in ("click", "type"):
            if element_id is None or element_id not in elements:
                log.info("Rejected element_id %r (not on screen)", element_id)
                action, element_id, text_input = "speak_only", None, None
                reply = prompts.localized(prompts.NOT_FOUND_REPLIES, reply_lang)
                reason = "Requested element not found on screen."
            elif action == "type" and not text_input:
                action, element_id = "speak_only", None
                reply = reply or prompts.localized(prompts.UNCLEAR_REPLIES, reply_lang)
        elif action == "send_email":
            element_id, text_input = None, None
            raw_email = data.get("email") if isinstance(data.get("email"), dict) else {}
            email = {k: str(raw_email.get(k) or "").strip() for k in ("to", "subject", "body")}
            if not email["to"]:
                action = "speak_only"
                reply = reply or "Who should I send it to?"
        elif action == "mcp_call":
            element_id, text_input = None, None
            raw_tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}
            name = str(raw_tool.get("name") or "").strip()
            args = raw_tool.get("args") if isinstance(raw_tool.get("args"), dict) else {}
            if not name:
                action = "speak_only"
                reply = reply or prompts.localized(prompts.UNCLEAR_REPLIES, reply_lang)
            else:
                tool = {"name": name, "args": args}
        elif action == "web_search":
            element_id = None
            text_input = (text_input or user_text or "").strip()[:300] or None
            if not text_input:
                action = "speak_only"
                reply = prompts.localized(prompts.UNCLEAR_REPLIES, reply_lang)
        elif action in ("open_app", "open_url", "press_key", "hotkey", "switch_window"):
            if action == "open_url":
                text_input = normalize_url(text_input)
            elif action == "press_key":
                text_input = normalize_key(text_input)
            elif action == "hotkey":
                text_input = normalize_hotkey(text_input)
            if action != "press_key" or (element_id is not None and element_id not in elements):
                element_id = None
            if not text_input:
                log.info("Rejected %s without a valid argument", action)
                action, element_id = "speak_only", None
                reply = prompts.localized(prompts.UNCLEAR_REPLIES, reply_lang)
        elif element_id is not None and element_id not in elements:
            element_id = None
        if action not in _TEXT_ACTIONS:
            text_input = None
        if action in ("wait", "look"):
            element_id = None

        # Safety Lock: LLM may raise risk; deterministic keywords can only raise it further.
        risk_raw = str(data.get("risk") or "low").strip().lower()
        risk = RiskLevel.HIGH if risk_raw == RiskLevel.HIGH.value else RiskLevel.LOW
        if action in ("click", "type", "press_key"):
            el = elements.get(element_id or "")
            el_name = None if (el is None or el.is_sensitive) else el.name
            # The element's own name always counts. The user's intent ("send an email to Brandon")
            # only counts for the step that finishes the task: the intermediate "Compose" click of a
            # send-task is harmless; the final "Send" click is locked by its name or by this rule.
            finishing = action in TERMINAL_ACTIONS or _as_bool(data.get("done"), default=True)
            if is_high_risk_text(el_name) or (finishing and is_high_risk_text(user_text)):
                if risk is RiskLevel.LOW:
                    reason = reason or f"Sensitive action on '{el_name or user_text}'."
                risk = RiskLevel.HIGH
        elif risk is RiskLevel.HIGH and action == "speak_only" and not reason:
            reason = "Model flagged as high risk."
        if risk is RiskLevel.HIGH and not reason:
            reason = "Potentially irreversible action."

        if not reply:
            reply = (
                prompts.localized(prompts.SWITCH_CONFIRMATIONS, new_language)
                if new_language is not None
                else prompts.localized(prompts.UNCLEAR_REPLIES, reply_lang)
            )

        done = action in TERMINAL_ACTIONS or _as_bool(data.get("done"), default=True)
        if action == "mcp_call":
            done = False  # the brain must see the tool's result before it answers
        remember = str(data.get("remember") or "").strip() or None
        email = email if action == "send_email" else None
        forget = str(data.get("forget") or "").strip() or None
        press_enter = action == "type" and _as_bool(data.get("press_enter"), default=False)

        return ActionPlan(
            action=action,
            element_id=element_id,
            text_input=text_input,
            reply=reply,
            new_language=new_language,
            risk=risk,
            model_tier=tier,
            reason=str(reason or ""),
            done=done,
            press_enter=press_enter,
            remember=remember,
            forget=forget,
            email=email,
            tool=tool if action == "mcp_call" else None,
            tasks=parse_tasks(data.get("tasks")),
        )

    def parse_plan(self, raw_json: str, tier: ModelTier, snapshot: ScreenSnapshot) -> ActionPlan:
        """Parse + validate LLM JSON. Reject element_ids not in the snapshot (-> speak_only).

        Never raises: unrecoverable JSON yields a speak_only "didn't understand" plan.
        """
        try:
            return self._parse_strict(raw_json, tier, snapshot)
        except Exception as exc:
            return ActionPlan(
                action="speak_only", element_id=None, text_input=None,
                reply=prompts.UNCLEAR_REPLIES[LanguageMode.EN], new_language=None,
                risk=RiskLevel.LOW, model_tier=tier, reason=f"Malformed model output: {exc}",
            )

    # ------------------------------------------------------------------ #
    def describe_image(self, image_bytes: bytes, question: str, language_mode: LanguageMode,
                       mime: str = "image/png", title: str = "", timeout: float | None = None) -> str:
        """Vision fallback: describe a screenshot (used when UIA text is sparse). '' on failure.
        ``timeout``: seconds for the vision call (default: the deep-thinking timeout).

        The vision call itself lives in the sight module (one path for every picture)."""
        eyes_client = self.client_task(Task.VISION)
        if eyes_client is None or not image_bytes or self.providers.breaker(Task.VISION).is_down:
            return ""
        from src.sight.online import OnlineSight
        from src.sight.tasks import SightTask

        lang = prompts.resolve_reply_language(language_mode)
        eyes = OnlineSight(eyes_client, self.vision_model, breaker=self.providers.breaker(Task.VISION),
                           timeout=timeout or self.timeouts[ModelTier.REASONING],
                           max_tokens=TEXT_MAX_TOKENS)
        out = eyes.see(SightTask.SCREEN, image_bytes, question, mime=mime, language=lang.value, shrink=False,
                       title=title)
        if not out and eyes.last_error:
            self.last_error = eyes.last_error
        return out

    def ask_text(self, instruction: str, content: str, language_mode: LanguageMode,
                 tier: ModelTier = ModelTier.REASONING) -> str:
        """Plain-text completion for spoken summaries (e.g. unread mail). '' on failure."""
        if self.client_for(tier) is None or netstate.CAIMEX.is_down:
            return ""
        lang = prompts.resolve_reply_language(language_mode)
        system = (
            "You are Inzwi, a calm voice assistant for a blind user. Answer in plain spoken text "
            "(no markdown, no lists, no emojis), at most 4 short sentences. "
            + prompts.LANGUAGE_RULES[lang]
        )
        try:
            resp = self.client_for(tier).chat.completions.create(
                model=self.models[tier],
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": f"{instruction}\n\n{content}"}],
                temperature=0.2,
                timeout=self.timeouts[tier],
                max_tokens=TEXT_MAX_TOKENS,
                **({"extra_body": {"routing_policy": self.routing_policies[tier]}}
                   if self.models[tier].startswith("caimex/") and self.is_router(tier) else {}),
            )
            netstate.CAIMEX.mark_up()
            return str(resp.choices[0].message.content or "").strip()
        except Exception as exc:
            netstate.CAIMEX.record_failure(exc)
            self.last_error = f"ask_text failed: {exc}"
            log.warning(self.last_error)
            return ""

    # ------------------------------------------------------------------ #
    def _plain(self, system: str, user: str, tier: ModelTier = ModelTier.FAST,
               timeout: float | None = None, max_tokens: int | None = None) -> str:
        """Plain-text completion on ``tier``; '' on any failure (never raises)."""
        if self.client_for(tier) is None or netstate.CAIMEX.is_down:
            return ""
        kwargs: dict[str, Any] = {
            "model": self.models[tier],
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0.1,
            "timeout": timeout or self.timeouts[tier],
        }
        if max_tokens:
            kwargs["max_tokens"] = max_tokens
        if self.models[tier].startswith("caimex/") and self.is_router(tier):
            kwargs["extra_body"] = {"routing_policy": self.routing_policies[tier]}
        try:
            resp = self.client_for(tier).chat.completions.create(**kwargs)
            netstate.CAIMEX.mark_up()
            return str(resp.choices[0].message.content or "").strip()
        except Exception as exc:
            if not self._out_of_credit(exc):
                netstate.CAIMEX.record_failure(exc)
            self.last_error = f"plain completion failed: {exc}"
            log.warning(self.last_error)
            return ""

    def translate(self, text: str, source: str, target: str, *, kind: str = "request") -> str:
        """Translate with the FAST model. ``kind`` = "request" (what the user said, to English) or
        "reply" (Inzwi's spoken answer, from English). '' on failure, so callers can fall back."""
        text = (text or "").strip()
        if not text:
            return ""
        names = {"en": "English", "sn": "Shona (chiShona)", "nd": "Ndebele (isiNdebele; isiZulu is acceptable)"}
        src, dst = names.get(source, source), names.get(target, target)
        system = prompts.TRANSLATE_REQUEST_RULES if kind == "request" else prompts.TRANSLATE_REPLY_RULES
        system = system.format(source=src, target=dst)
        user = "Translate this text. Do not answer it.\n<text>\n" + text + "\n</text>"
        timeout = float(os.getenv("CAIMEX_TRANSLATE_TIMEOUT", "8"))
        out = ""
        if self.client_task(Task.TRANSLATE) is not None and not netstate.CAIMEX.is_down and self.translate_model:
            # A fast direct model: this call sits between speech and the brain on every SN/ND turn.
            out, offline = self._hedged_translate(system, user, timeout)
            if offline:
                return ""
        if not out:
            # Last resort: the quick chat model (the deep one may be slow, or not in the plan).
            out = self._plain(system, user, ModelTier.FAST, timeout=timeout, max_tokens=600)
        out = re.sub(r"</?text>", "", out)
        out = re.sub(r"^```\w*\s*|\s*```$", "", out).strip().strip('"').strip()
        return out

    def _translate_once(self, model: str, system: str, user: str, timeout: float) -> str:
        resp = self.client_task(Task.TRANSLATE).chat.completions.create(  # type: ignore[union-attr]
            model=model, temperature=0.1, timeout=timeout, max_tokens=600,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
        netstate.CAIMEX.mark_up()
        return str(resp.choices[0].message.content or "").strip()

    def _hedged_translate(self, system: str, user: str, timeout: float) -> tuple[str, bool]:
        """Ask the translate model; if it hasn't answered within TRANSLATE_HEDGE_S, also ask the hedge
        model and take whichever answers first (CAIMEx latency varies 0.8-3.5 s call to call).
        Returns (text, offline): offline=True when a connection error says CAIMEx is unreachable."""
        models = [self.translate_model]
        if self.translate_hedge_model and self.translate_hedge_model != self.translate_model:
            models.append(self.translate_hedge_model)
        pool = _translate_pool()
        futures = {pool.submit(self._translate_once, models[0], system, user, timeout): models[0]}
        pending = set(futures)
        hedged = len(models) == 1
        deadline = time.monotonic() + timeout
        while pending:
            wait_s = TRANSLATE_HEDGE_S if not hedged else max(0.0, deadline - time.monotonic())
            done, pending = concurrent.futures.wait(pending, timeout=wait_s,
                                                    return_when=concurrent.futures.FIRST_COMPLETED)
            for fut in done:
                try:
                    text = fut.result()
                except Exception as exc:
                    log.warning("translate model %s failed: %s", futures[fut], exc)
                    if netstate.CAIMEX.record_failure(exc):
                        return "", True
                    continue
                if text:
                    if futures[fut] != models[0]:
                        log.info("[translate] hedge model %s answered first", futures[fut])
                    return text, False
            if not hedged and (not done or not pending):
                hedged = True  # primary slow (or failed): start the hedge model alongside it
                fut = pool.submit(self._translate_once, models[1], system, user, timeout)
                futures[fut] = models[1]
                pending.add(fut)
            elif not done and hedged:
                break  # overall timeout
        return "", False

    def web_search(self, query: str, context: str = "") -> str:
        """Live web answer for news / weather / recent facts, already shaped for speech. '' on failure."""
        query = (query or "").strip()
        if not query or self.client_task(Task.SEARCH) is None or netstate.CAIMEX.is_down or not self.search_model:
            return ""
        # The search model follows instructions in the user turn far better than a system message.
        user = f"{prompts.WEB_SEARCH_RULES}\n\nQuestion: {query}"
        if context:
            user += f"\n(Conversation so far, for context only: {context})"
        try:
            resp = self.client_task(Task.SEARCH).chat.completions.create(
                model=self.search_model, timeout=float(os.getenv("CAIMEX_SEARCH_TIMEOUT", "30")),
                messages=[{"role": "user", "content": user}], max_tokens=TEXT_MAX_TOKENS)
            netstate.CAIMEX.mark_up()
            return speakable(str(resp.choices[0].message.content or ""))
        except Exception as exc:
            netstate.CAIMEX.record_failure(exc)
            self.last_error = f"web search failed: {exc}"
            log.warning(self.last_error)
            return ""

    def summarize_conversation(self, previous_summary: str, old_turns: str) -> str:
        """Fold old conversation turns into a short running summary (memory.ConversationMemory)."""
        user = f"Previous summary:\n{previous_summary or '(none)'}\n\nOlder turns to fold in:\n{old_turns}"
        return self._plain(prompts.SUMMARIZE_CONVERSATION_RULES, user, ModelTier.FAST, max_tokens=300)

    # ------------------------------------------------------------------ #
    def smoke_test(self) -> bool:
        """Live check that a JSON chat completion works."""
        if self._client is None:
            return False
        try:
            raw = self._complete(
                ModelTier.FAST,
                self.models[ModelTier.FAST],
                self.routing_policies[ModelTier.FAST],
                [
                    {"role": "system", "content": "Reply ONLY with a JSON object."},
                    {"role": "user", "content": 'Return {"ok": true}.'},
                ],
            )
            return bool(self.extract_json(raw).get("ok"))
        except Exception as exc:
            self.last_error = f"smoke test failed: {exc}"
            log.warning(self.last_error)
            return False


if __name__ == "__main__":  # python -m src.brain.online.client  -> live smoke test
    logging.basicConfig(level=logging.INFO)
    c = CaimexClient()
    print("CAIMEx smoke test:", "OK" if c.smoke_test() else f"FAILED ({c.last_error})")
