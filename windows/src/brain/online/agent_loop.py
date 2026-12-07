"""NVDA-inspired multi-step agent loop: Plan -> Act -> Observe -> Verify -> Speak.

One user request runs up to MAX_AGENT_STEPS iterations of:
  observe  ScreenReader.capture() of the target window (+ screenshot/vision when UIA is sparse)
  plan     CaimexClient.plan(goal, observation, language, history=..., step=...)
  act      Executor.execute(plan) (Safety Lock still gates every acting step)
  verify   the result + the window title afterwards go into `history`; the next plan sees them
  speak    a terminal action (speak_only / summarize) or a `done` step ends the loop

Single-step commands ("click Apply") stay one LLM call because the model sets done=true.
`should_stop()` is polled between phases so speech barge-in cancels a running task.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from src.core.contracts import (
    MAX_AGENT_STEPS,
    MAX_PAGE_TEXT_CHARS,
    TERMINAL_ACTIONS,
    ActionPlan,
    LanguageMode,
    ModelTier,
    ScreenSnapshot,
)

log = logging.getLogger("inzwi.agent")

SPARSE_TEXT_CHARS = 120
SPARSE_ELEMENTS = 4
MAX_LOOKS = 2
SETTLE_SECONDS = 0.5  # after click / type / key (page loads are awaited by the executor)
# The pre-look (a screenshot described before the first plan, when the accessibility tree is
# sparse) must never hold up a general question: live, a 30 s vision timeout came before the
# answer to "why is the sky blue". In native tool mode the agent has the `see` tool and looks
# only when it needs to, so there is no pre-look; in JSON mode it gets a short timeout.
PRELOOK_TIMEOUT_S = float(os.getenv("INZWI_PRELOOK_TIMEOUT", "7"))


@dataclass
class AgentOutcome:
    reply: str = ""
    model_tier: ModelTier = ModelTier.FAST
    steps: list[str] = field(default_factory=list)
    pending: ActionPlan | None = None  # held by the Safety Lock
    pending_message: str = ""
    offer_remember: Any | None = None  # gmail.Candidate: offer to save this address after sending
    new_language: LanguageMode | None = None
    cancelled: bool = False
    succeeded: bool = True
    remember: list[str] = field(default_factory=list)  # facts the brain asked to save (user_profile)
    forget: list[str] = field(default_factory=list)


def describe_step(plan: ActionPlan, snapshot: ScreenSnapshot | None) -> str:
    """One history line, never containing sensitive text."""
    target = ""
    if plan.element_id is not None and snapshot is not None:
        el = next((e for e in snapshot.elements if e.id == plan.element_id), None)
        if el is not None:
            target = f" '{el.name}' (id {el.id})"
            if el.is_sensitive and plan.action == "type":
                return f"type [hidden text] into{target}" + (" + Enter" if plan.press_enter else "")
    if plan.action == "type":
        return f"type '{(plan.text_input or '')[:80]}' into{target}" + (" + Enter" if plan.press_enter else "")
    if plan.action == "mcp_call":
        tool = plan.tool or {}
        args = json.dumps(tool.get("args") or {}, ensure_ascii=False)[:200]
        return f"mcp_call {tool.get('name', '')} {args}"
    if plan.action in ("open_url", "open_app", "press_key"):
        return f"{plan.action} {plan.text_input}"
    return f"{plan.action}{target}"


class AgentLoop:
    def __init__(
        self,
        brain: Any,
        reader: Any,
        executor: Any,
        desktop: Any | None = None,
        max_steps: int = MAX_AGENT_STEPS,
        sleep: Callable[[float], None] = time.sleep,
        settle: float = SETTLE_SECONDS,
        email: Any | None = None,
    ) -> None:
        self.brain, self.reader, self.executor, self.desktop = brain, reader, executor, desktop
        self.email = email  # gmail.EmailSkill (send_email action)
        self.max_steps = max_steps
        self._sleep = sleep
        self.settle = settle
        # Shared by every run (the app sets one lock): two tasks running at once (one in the
        # background) take turns on the screen. A run takes it before its first click or keypress
        # and keeps it to the end, so answering a question never waits, but acting does.
        self.screen_lock: Any | None = None
        self._holding = threading.local()

    # ------------------------------------------------------------------ observe
    def _is_sparse(self, snap: ScreenSnapshot) -> bool:
        return len(snap.page_text or "") < SPARSE_TEXT_CHARS and len(snap.elements) < SPARSE_ELEMENTS

    def _pre_look_allowed(self) -> bool:
        """No pre-look when the brain plans with native tools: it has `see` to look on demand."""
        return not getattr(self.brain, "native_tools", False)

    def _look(self, goal: str, language: LanguageMode, title: str = "", timeout: float | None = None) -> str:
        if self.desktop is None or not hasattr(self.brain, "describe_image"):
            return ""
        png = self.desktop.screenshot(getattr(self.reader, "last_hwnd", None))
        if not png:
            return ""
        kwargs: dict[str, Any] = {"title": title}
        if timeout is not None:
            kwargs["timeout"] = timeout
        try:
            desc = self.brain.describe_image(png, goal, language, **kwargs)
        except TypeError:  # an older brain without the title / timeout parameters
            desc = self.brain.describe_image(png, goal, language)
        log.info("[agent] vision: %s", (desc or "")[:160].replace("\n", " | "))
        return desc

    def _observe(self, goal: str, language: LanguageMode, vision_note: str, looks: int) -> tuple[ScreenSnapshot, int]:
        snap = self.reader.capture()
        if not vision_note and looks < MAX_LOOKS and self._pre_look_allowed() and self._is_sparse(snap):
            # UIA is sparse -> fall back to pixels, briefly (a general question must not wait on it)
            vision_note = self._look(goal, language, snap.window_title, timeout=PRELOOK_TIMEOUT_S)
            looks += 1
        if vision_note:
            snap.page_text = (f"[Screenshot description]\n{vision_note}\n\n{snap.page_text}")[:MAX_PAGE_TEXT_CHARS]
        return snap, looks

    def _send_email(self, plan: ActionPlan, history: list[str], step: int, tier: ModelTier) -> AgentOutcome:
        email = plan.email or {}
        if self.email is None:
            return AgentOutcome(reply="I can't send emails on this computer yet.", model_tier=tier,
                                steps=history, succeeded=False)
        try:
            res = self.email.prepare(email.get("to", ""), email.get("subject", ""), email.get("body", ""))
        except Exception as exc:
            log.warning("email skill failed: %s", exc)
            return AgentOutcome(reply="Something went wrong while preparing the email.", model_tier=tier,
                                steps=history, succeeded=False)
        history.append(f"{step}. send_email to '{email.get('to', '')}' -> "
                       + ("draft ready, waiting for the user to confirm" if res.pending else res.reply))
        if res.pending is not None:
            return AgentOutcome(model_tier=tier, steps=history, pending=res.pending, pending_message="",
                                offer_remember=res.offer_remember)
        return AgentOutcome(reply=res.reply, model_tier=tier, steps=history)

    def _search(self, query: str, context: dict | None) -> str:
        fn = getattr(self.brain, "web_search", None)
        if not callable(fn):
            return ""
        turns = ((context or {}).get("conversation") or {}).get("recent_turns") or []
        conv = " | ".join(f"user: {t.get('user', '')} / inzwi: {t.get('inzwi', '')}" for t in turns[-3:])[:600]
        try:
            return fn(query, conv) or ""
        except Exception as exc:
            log.warning("web search failed: %s", exc)
            return ""

    def _window_title(self) -> str:
        try:
            from src.actions.desktop import window_title

            hwnd = getattr(self.reader, "last_hwnd", None)
            return window_title(hwnd) if hwnd else ""
        except Exception:
            return ""

    # ------------------------------------------------------------------ loop
    def run(self, goal: str, language: LanguageMode, on_step: Callable[[int, ActionPlan], None] | None = None,
            should_stop: Callable[[], bool] = lambda: False, context: dict | None = None,
            history: list[str] | None = None) -> AgentOutcome:
        """``history``: steps already done for this goal (e.g. resuming after a Safety Lock confirm)."""
        self._remember, self._forget = [], []
        self._holding.lock = False
        try:
            outcome = self._run(goal, language, on_step=on_step, should_stop=should_stop, context=context,
                                history=history)
        finally:
            if getattr(self._holding, "lock", False) and self.screen_lock is not None:
                self._holding.lock = False
                self.screen_lock.release()
        outcome.remember, outcome.forget = list(self._remember), list(self._forget)
        return outcome

    def _take_screen(self, should_stop: Callable[[], bool]) -> bool:
        """Wait for the screen if another task is using it. False if this run was stopped meanwhile."""
        lock = self.screen_lock
        if lock is None or getattr(self._holding, "lock", False):
            return True
        waited = False
        while not lock.acquire(timeout=0.25):
            if not waited:
                log.info("[agent] waiting for the screen: another task is using it")
                waited = True
            if should_stop():
                return False
        self._holding.lock = True
        return True

    def _run(
        self,
        goal: str,
        language: LanguageMode,
        on_step: Callable[[int, ActionPlan], None] | None = None,
        should_stop: Callable[[], bool] = lambda: False,
        context: dict | None = None,
        history: list[str] | None = None,
    ) -> AgentOutcome:
        """``context`` (conversation memory + user profile) is passed to every plan() call."""
        extra = {"context": context} if context else {}
        history = list(history or [])
        last_action, repeats, last_sig = "", 0, None
        vision_note = ""
        looks = 0
        tier = ModelTier.FAST
        for step in range(1, self.max_steps + 1):
            if should_stop():
                return AgentOutcome(cancelled=True, steps=history, model_tier=tier)
            snap, looks = self._observe(goal, language, vision_note, looks)
            vision_note = ""
            if should_stop():
                return AgentOutcome(cancelled=True, steps=history, model_tier=tier)

            plan: ActionPlan = self.brain.plan(
                goal, snap, language, history=history, step=step, final=step >= self.max_steps, **extra
            )
            tier = plan.model_tier
            if getattr(plan, "remember", None):
                self._remember.append(plan.remember)
            if getattr(plan, "forget", None):
                self._forget.append(plan.forget)
            log.info("[agent] step %d/%d: %s (done=%s) %s", step, self.max_steps,
                     describe_step(plan, snap), plan.done, plan.reply[:80])
            if should_stop():
                return AgentOutcome(cancelled=True, steps=history, model_tier=tier)
            if on_step is not None:
                try:
                    on_step(step, plan)
                except Exception:
                    pass

            if plan.new_language is not None:
                return AgentOutcome(reply=plan.reply, model_tier=tier, steps=history,
                                    new_language=plan.new_language)
            if plan.action in TERMINAL_ACTIONS:
                return AgentOutcome(reply=plan.reply, model_tier=tier, steps=history)
            if plan.action == "web_search":
                answer = self._search(plan.text_input or goal, context)
                if answer:
                    history.append(f"{step}. web_search '{plan.text_input}' -> OK")
                    return AgentOutcome(reply=answer, model_tier=tier, steps=history)
                history.append(f"{step}. web_search '{plan.text_input}' -> FAILED: no answer; answer from "
                               "what you know and say it may be out of date")
                continue
            if plan.action == "look":
                vision_note = self._look(goal, language)
                looks += 1
                history.append(f"{step}. look -> " + ("screenshot described below" if vision_note
                                                      else "FAILED: no screenshot available"))
                continue

            if plan.action == "send_email":
                if not self._take_screen(should_stop):
                    return AgentOutcome(cancelled=True, steps=history, model_tier=tier)
                return self._send_email(plan, history, step, tier)

            # Loop guard: the same action on the same target twice in a row changed nothing the
            # first time (e.g. clicking Compose again because its dialog wasn't visible).
            # Repeating is fine when the screen changed (e.g. clicking "Next" page after page).
            sig = (snap.window_title, tuple(e.name for e in snap.elements), (snap.page_text or "")[:400])
            this = describe_step(plan, snap) if plan.action in ("click", "type", "open_app", "open_url") else ""
            if this and last_action == this and sig == last_sig and repeats >= 1:
                history.append(f"{step}. {this} -> SKIPPED: already done in the previous step and it "
                               "changed nothing visible. Do something different (look, scroll, keyboard, "
                               "another element) or tell the user what is left.")
                repeats += 1
                if repeats >= 3:
                    break
                continue
            repeats = repeats + 1 if (last_action == this and sig == last_sig) else 0
            last_action, last_sig = this, sig

            if not self._take_screen(should_stop):
                return AgentOutcome(cancelled=True, steps=history, model_tier=tier)
            result = self.executor.execute(plan)
            if result.blocked_by_safety_lock:
                return AgentOutcome(model_tier=tier, steps=history, pending=plan,
                                    pending_message=result.message)
            line = f"{step}. {describe_step(plan, snap)} -> " + (
                "OK" if result.executed else f"FAILED: {result.message}")
            if plan.action == "mcp_call":  # the tool's output is the observation the brain needs
                history.append(f"{step}. {describe_step(plan, snap)} -> "
                               + (f"RESULT: {result.message}" if result.executed
                                  else f"FAILED: {result.message}"))
                continue
            if result.executed and plan.done:
                history.append(line)
                return AgentOutcome(reply=plan.reply or result.message, model_tier=tier, steps=history)
            if plan.action in ("click", "type", "press_key", "scroll_down", "scroll_up"):
                self._sleep(self.settle)
            title = self._window_title()
            history.append(line + (f" (window now: '{title}')" if title else ""))

        if repeats >= 3:
            return AgentOutcome(
                reply="I kept trying the same thing and it isn't working, so I've stopped. "
                      "Please tell me what you see, or try asking in a different way.",
                model_tier=tier, steps=history, succeeded=False)
        # Unreachable when the brain honours final=True; keep a safe spoken fallback.
        return AgentOutcome(
            reply="I tried several steps but couldn't finish that. Please try a simpler request.",
            model_tier=tier, steps=history, succeeded=False,
        )
