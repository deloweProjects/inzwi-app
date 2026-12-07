"""Native tool-calling agent on CAIMEx: the brain's agentic mode.

Instead of one JSON blob per step, every Inzwi action is a real function tool (OpenAI ``tools`` on
CAIMEx ``/v1/chat/completions``), and one user request is one growing conversation:

    system + user(request, context, first screen)
    -> assistant tool_calls  [web_search, files__read_text_file, ...]   (run here, in parallel)
    -> tool results          -> assistant tool_call [click(element 7)]  (returned to the agent loop)
    -> tool result = what happened + the NEW screen (next plan() call)  -> ... -> speak(...)

* INFO tools (web search, read-only MCP tools, remember/forget) run inside ``plan()`` in parallel,
  so looking things up costs no screen re-capture and no agent step.
* ACT tools (click, type, open_url, ..., MCP tools that change things, send_email) become one
  ``ActionPlan`` for the agent loop; the executor's Safety Lock still gates them.
* ``speak`` / ``switch_language`` end the request.

CAIMEx features used: ``reasoning_effort`` per tier, ``session_id`` (sticky routing + prompt-cache
key for the whole request), the gateway ``retry`` block, explicit ``fallback_models``, the
``caimex_routing`` report (which model really answered), and Gemini thought signatures (assistant
messages are sent back unchanged). Any failure raises, so ``CaimexClient.plan()`` falls back to the
JSON mode.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from src.core import prompts
from src.control.online.tools import (INFO_NAMES, MCP_PREFIX, PRIORITY_RULES, SAY, TASKS, control_tools, fn_schema,  # noqa: F401
                                      mcp_tools, plan_data, run_info)
from src.core.contracts import LanguageMode, ModelTier, ScreenSnapshot

log = logging.getLogger("inzwi.caimex.agent")

INNER_ROUNDS = int(os.getenv("CAIMEX_INNER_ROUNDS", "4"))  # info-tool rounds inside one plan() call
MAX_TOOL_RESULT_CHARS = 2500

# --------------------------------------------------------------------------- tool schemas
# Device control (MCP servers, screen elements, keyboard, apps and windows, vision) lives in
# src/control/online; the brain adds its own tools: email, web search, memory, speak.
_SAY, _TASKS, _fn = SAY, TASKS, fn_schema
EMAIL_TOOLS: list[dict] = [
    _fn("send_email", "Prepare an email in Gmail. Inzwi finds the address, reads the draft back and asks the "
                      "user to confirm before sending. Never fill Gmail fields yourself.",
        {"to": {"type": "string", "description": "Who, exactly as the user said it (name, 'my mom', or address)."},
         "subject": {"type": "string"},
         "body": {"type": "string", "description": "Short natural email from the user, signed with their name if known."},
         "say": _SAY}, ("to", "subject", "body")),
]
SEE_TOOL = _fn("see", "Look with Inzwi's eyes. source: 'camera' for the world in front of the user, 'screen' "
                      "for what's on the monitor (images, scanned PDFs, apps the elements can't read), 'file' "
                      "for a photo on disk (give path). For the screen, pass the user's question: the eyes decide "
                      "whether to read the words, summarise, describe a picture, or tell them where they are and "
                      "what they can do. You get back SAY (tell the user that, it's already short and in their "
                      "terms) and NOTES (labels and layout for you to act on; never read NOTES out). task "
                      "'read_on' reads the next part of a long text after the user says read on.",
               {"task": {"type": "string", "enum": ["describe", "read_text", "find", "colour", "light", "read_on"]},
                "source": {"type": "string", "enum": ["camera", "screen", "file"]},
                "question": {"type": "string", "description": "What the user wants to know, in their words."},
                "path": {"type": "string", "description": "Only for source=file: the image file path."}},
               ("task", "source"))
INFO_TOOLS: list[dict] = [
    SEE_TOOL,
    _fn("web_search", "Live web answer: news, weather, sports, prices, exchange rates, recent facts. You get "
                      "the answer back and then tell the user. Use several in parallel for comparisons.",
        {"query": {"type": "string", "description": "A complete, self-contained question (resolve 'it', add place/date)."}},
        ("query",)),
    _fn("remember", "Save a short third-person fact about the user, ONLY when they asked or agreed. Never secrets.",
        {"fact": {"type": "string"}}, ("fact",)),
    _fn("forget", "Delete saved facts about a topic ('everything' = all), when the user asks.",
        {"topic": {"type": "string"}}, ("topic",)),
]
FINAL_TOOLS: list[dict] = [
    _fn("speak", "Answer the user and finish the request. Use for conversation, answers, and the final report "
                 "of what you did and what is on screen.",
        {"reply": {"type": "string", "description": "What Inzwi says aloud: plain spoken text, no markdown or lists."},
         "summary": {"type": "boolean", "description": "true when this is a summary/explanation of the page."},
         "tasks": _TASKS},
        ("reply",)),
    _fn("switch_language", "Switch Inzwi's language when the user asks (en, sn = Shona, nd = Ndebele). Confirm in "
                           "the NEW language.",
        {"language": {"type": "string", "enum": ["en", "sn", "nd"]}, "reply": {"type": "string"}},
        ("language", "reply")),
]
INNER_NAMES = frozenset({"web_search", "remember", "forget", "see"}) | INFO_NAMES



# --------------------------------------------------------------------------- conversation state
@dataclass
class Thread:
    goal: str
    tier: ModelTier
    language: LanguageMode
    session: str = field(default_factory=lambda: "inzwi-" + uuid.uuid4().hex[:16])
    messages: list[dict] = field(default_factory=list)
    pending_id: str | None = None  # tool_call id of the action the agent loop is running
    hist_len: int = 0  # len(history) when that action was handed out
    remember: list[str] = field(default_factory=list)
    forget: list[str] = field(default_factory=list)
    served: str = ""


def _assistant_message(msg: Any) -> dict:
    """Send the assistant turn back unchanged (keeps Gemini's extra_content thought signatures)."""
    if hasattr(msg, "model_dump"):
        data = msg.model_dump(exclude_none=True)
    elif isinstance(msg, dict):
        data = dict(msg)
    else:
        data = {"content": getattr(msg, "content", None)}
        calls = getattr(msg, "tool_calls", None)
        if calls:
            data["tool_calls"] = [{"id": c.id, "type": "function",
                                   "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                  for c in calls]
    data["role"] = "assistant"
    data.setdefault("content", None)
    for key in ("refusal", "audio", "function_call", "annotations", "reasoning", "reasoning_content",
                "reasoning_details"):
        data.pop(key, None)
    return data


def _args(call: Any) -> dict:
    try:
        data = json.loads(call.function.arguments or "{}")
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _call_name(call: Any) -> str:
    return str(getattr(getattr(call, "function", None), "name", "") or "")


def to_plan_data(name: str, a: dict, mcp_names: dict[str, Any]) -> dict:
    """Map one ACT/FINAL tool call onto the JSON-mode dict, so _parse_strict validates it the same way."""
    base = {"reply": a.get("say") or a.get("reply") or "", "risk": a.get("risk") or "low",
            "risk_reason": a.get("risk_reason"), "done": a.get("done", True), "element_id": a.get("element_id"),
            "tasks": a.get("tasks")}
    control = plan_data(name, a, mcp_names)
    if control is not None:
        return control
    if name == "send_email":
        return {**base, "action": "send_email", "element_id": None,
                "email": {k: a.get(k, "") for k in ("to", "subject", "body")}}
    if name == "switch_language":
        return {"action": "speak_only", "new_language": a.get("language"), "reply": a.get("reply", ""),
                "risk": "low", "done": True}
    # speak (and anything unknown): finish with a spoken answer
    return {"action": "summarize" if a.get("summary") else "speak_only", "reply": a.get("reply") or a.get("say") or "",
            "risk": "low", "done": True, "tasks": a.get("tasks")}


# --------------------------------------------------------------------------- the agent
def see_result(say: str, notes: str = "") -> str:
    """What the see tool hands back to the agent: the spoken part, and notes only the agent uses."""
    out = f"SAY: {say}"
    return out + f"\nNOTES (for you only, never read out): {notes}" if notes else out


class ToolAgent:
    """Runs plan() in native tool mode for a CaimexClient (``brain``). One Thread per user request."""

    def __init__(self, brain: Any) -> None:
        self.brain = brain
        self.thread: Thread | None = None
        self._title = ""  # the foreground window's real title, for the eyes
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="inzwi-tools")

    # ---------------------------------------------------------------- public
    def plan(self, user_text: str, snapshot: ScreenSnapshot, language: LanguageMode, tier: ModelTier, *,
             history: list[str], step: int, final: bool, context: dict | None) -> Any:
        history = list(history or [])
        self._title = getattr(snapshot, "window_title", "") or ""
        th = self.thread
        continuing = (th is not None and step > 1 and th.goal == user_text and th.pending_id is not None
                      and len(history) >= th.hist_len)
        if continuing:
            new_lines = history[th.hist_len:] or ["(no result recorded)"]
            th.messages.append({"role": "tool", "tool_call_id": th.pending_id, "content": (
                "\n".join(new_lines) + "\n\nSCREEN NOW:\n" + prompts.build_observation(snapshot, step, final))})
            th.pending_id = None
        else:
            th = self.thread = Thread(goal=user_text, tier=tier, language=language)
            th.messages = [
                {"role": "system", "content": prompts.build_agent_system_prompt(language, tier) + "\n\n" + PRIORITY_RULES},
                {"role": "user", "content": prompts.build_user_message(
                    user_text, snapshot, language, history=history, step=step, final=final, context=context)},
            ]

        control_schemas, mcp_names = control_tools(getattr(self.brain, "mcp", None))
        tools = control_schemas + EMAIL_TOOLS + INFO_TOOLS + FINAL_TOOLS
        speak_only = {"type": "function", "function": {"name": "speak"}}
        for round_no in range(INNER_ROUNDS + 1):
            last = final or round_no >= INNER_ROUNDS - 1
            # The extra round after INNER_ROUNDS forces a spoken answer from what was gathered.
            choice: Any = speak_only if (final or round_no == INNER_ROUNDS) else "required"
            msg = self._chat(th, tools, choice)
            th.messages.append(_assistant_message(msg))
            calls = list(getattr(msg, "tool_calls", None) or [])
            if not calls:
                th.pending_id = None
                return self._from_text(str(getattr(msg, "content", "") or ""), snapshot, language, user_text, th)

            inner = [c for c in calls if self._is_inner(c, mcp_names)]
            outward = [c for c in calls if c not in inner]
            skipped: list[Any] = []
            if inner and last and outward:
                skipped, inner = inner, []  # out of rounds: just act
            for call, result in zip(inner, self._run_inner(inner, mcp_names, th, context)):
                th.messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
            if not outward:
                if last:  # the model keeps looking things up: make it answer now
                    th.messages.append({"role": "user", "content": "Answer the user now with speak."})
                continue
            first = outward[0]
            # Every tool call needs a reply before the next request.
            for call in outward[1:] + skipped:
                th.messages.append({"role": "tool", "tool_call_id": call.id, "content":
                                    "SKIPPED: Inzwi does one screen action at a time. Call it again after "
                                    "you see the result of the first one."})
            name = _call_name(first)
            data = to_plan_data(name, _args(first), mcp_names)
            if th.remember:
                data["remember"] = "; ".join(th.remember)
            if th.forget:
                data["forget"] = "; ".join(th.forget)
            plan = self.brain._parse_strict(json.dumps(data), th.tier, snapshot, language, user_text)
            if plan.action in ("speak_only", "summarize") or plan.new_language is not None:
                th.messages.append({"role": "tool", "tool_call_id": first.id, "content": "spoken"})
                th.pending_id = None
            else:
                th.pending_id, th.hist_len = first.id, len(history)
            th.remember, th.forget = [], []
            log.info("[tools] step %d -> %s via %s", step, name, th.served or "?")
            return plan
        raise RuntimeError("tool agent produced no action")

    def reset(self) -> None:
        self.thread = None

    # ---------------------------------------------------------------- internals
    @staticmethod
    def _is_inner(call: Any, mcp_names: dict[str, Any]) -> bool:
        name = _call_name(call)
        if name in INNER_NAMES:
            return True
        tool = mcp_names.get(name)
        return bool(tool is not None and tool.read_only)

    def _run_inner(self, calls: list[Any], mcp_names: dict[str, Any], th: Thread, context: dict | None) -> list[str]:
        def run(call: Any) -> str:
            name, a = _call_name(call), _args(call)
            try:
                if name == "remember":
                    fact = str(a.get("fact") or "").strip()
                    if fact:
                        th.remember.append(fact)
                    return "saved" if fact else "nothing to save"
                if name == "forget":
                    th.forget.append(str(a.get("topic") or "everything"))
                    return "deleted"
                if name in INFO_NAMES:
                    return run_info(name, a)
                if name == "see":
                    return self._see(a, th)
                if name == "web_search":
                    answer = self._web_search(str(a.get("query") or th.goal), context)
                    return answer or "FAILED: no answer. Answer from what you know and say it may be out of date."
                tool = mcp_names[name]
                ok, text = self.brain.mcp.call(tool.full_name, a)
                return (text if ok else f"FAILED: {text}")[:MAX_TOOL_RESULT_CHARS]
            except Exception as exc:  # a tool must never kill the turn
                return f"FAILED: {type(exc).__name__}: {exc}"[:300]

        if len(calls) == 1:
            out = [run(calls[0])]
        else:
            out = list(self._pool.map(run, calls))
        for call, res in zip(calls, out):
            log.info("[tools] %s -> %s", _call_name(call), res[:100].replace("\n", " "))
        return out

    def _see(self, a: dict, th: Thread) -> str:
        sight = getattr(self.brain, "sight", None)
        if sight is None:
            return "FAILED: Inzwi's eyes (the sight module) are not connected."
        from src.sight import SightTask

        source = str(a.get("source") or "camera")
        question = str(a.get("question") or th.goal)
        if a.get("task") == "read_on":
            answer = sight.read_on()
        elif source == "screen" and hasattr(sight, "look_screen"):
            answer = sight.look_screen(question, title=self._title, language=th.language.value)
        else:
            try:
                task = SightTask(str(a.get("task") or "describe"))
            except ValueError:
                task = SightTask.DESCRIBE
            answer = sight.look(task, source, question, path=a.get("path"))
        if not answer.ok:
            return f"FAILED: {answer.text}"
        return see_result(answer.text, getattr(answer, "notes", ""))

    def _web_search(self, query: str, context: dict | None) -> str:
        turns = ((context or {}).get("conversation") or {}).get("recent_turns") or []
        conv = " | ".join(f"user: {t.get('user', '')} / inzwi: {t.get('inzwi', '')}" for t in turns[-3:])[:600]
        return self.brain.web_search(query, conv)

    def _from_text(self, text: str, snapshot: ScreenSnapshot, language: LanguageMode, user_text: str,
                   th: Thread) -> Any:
        """The model answered in plain text (or old-style JSON) instead of a tool call."""
        if "{" in text and '"action"' in text:
            return self.brain._parse_strict(text, th.tier, snapshot, language, user_text)
        data = {"action": "speak_only", "reply": text.strip(), "risk": "low", "done": True}
        if th.remember:
            data["remember"] = "; ".join(th.remember)
        if th.forget:
            data["forget"] = "; ".join(th.forget)
        if not text.strip():
            raise RuntimeError("empty answer")
        return self.brain._parse_strict(json.dumps(data), th.tier, snapshot, language, user_text)

    def _chat(self, th: Thread, tools: list[dict], tool_choice: Any) -> Any:
        """One chat completion on the tier's fallback chain. Raises when every attempt fails."""
        brain = self.brain
        errors: list[str] = []
        for attempt_tier, model, _policy in brain._attempts(th.tier):
            kwargs = brain.tool_request(attempt_tier, model, th.messages, tools, tool_choice, th.session)
            for drop_reasoning in (False, True):
                if drop_reasoning:
                    kwargs["extra_body"].pop("reasoning_effort", None)
                chat = (brain.client_for(attempt_tier) if hasattr(brain, "client_for") else None) or brain.openai
                try:
                    resp = chat.chat.completions.create(**kwargs)
                except Exception as exc:
                    text = str(exc).lower()
                    if not drop_reasoning and "reasoning" in text and getattr(exc, "status_code", 0) in (400, 422):
                        continue  # this model takes no reasoning_effort: retry without it
                    if getattr(exc, "status_code", 0) == 400 and "tool" in text and "choice" in text \
                            and kwargs.get("tool_choice") != "auto":
                        kwargs["tool_choice"] = "auto"  # some models refuse "required"
                        try:
                            resp = chat.chat.completions.create(**kwargs)
                        except Exception as exc2:
                            errors.append(f"{model}: {exc2}")
                            _note_failure(brain, model, exc2)
                            raise_if_host_down(brain, exc2)
                            break
                    else:
                        errors.append(f"{model}: {type(exc).__name__}: {exc}")
                        log.warning("CAIMEx tool call failed on %s: %s", model, exc)
                        _note_failure(brain, model, exc)
                        brain.last_busy = brain._is_busy_exc(exc)
                        brain.last_budget = brain._is_budget_exc(exc)
                        raise_if_host_down(brain, exc)
                        break
                th.served = served_model(resp) or model
                brain.note_success(attempt_tier, th.served)
                return resp.choices[0].message
        raise RuntimeError("; ".join(errors) or "no CAIMEx model answered")


def _note_failure(brain: Any, model: str, exc: BaseException) -> None:
    """Tell the brain a model failed, so it skips one the plan refuses or that is down."""
    note = getattr(brain, "note_model_failure", None)
    if callable(note):
        note(model, exc)


def raise_if_host_down(brain: Any, exc: BaseException) -> None:
    from src.core import netstate

    if netstate.CAIMEX.record_failure(exc):
        raise RuntimeError(f"CAIMEx unreachable: {exc}")


def served_model(resp: Any) -> str:
    """The model that really answered, from CAIMEx's caimex_routing report (or resp.model)."""
    extra = getattr(resp, "model_extra", None) or {}
    routing = extra.get("caimex_routing") if isinstance(extra, dict) else None
    if isinstance(routing, dict):
        for key in ("served_model", "served", "model"):
            if routing.get(key):
                return str(routing[key])
    return str(getattr(resp, "model", "") or "")
