"""Native tool-calling mode (src/caimex_agent.py) against a scripted fake CAIMEx."""
from __future__ import annotations

import json
from types import SimpleNamespace

from src.brain.online.agent_loop import AgentLoop
from src.brain.online.client import CaimexClient
from src.core.contracts import ActionPlan, LanguageMode, ModelTier, RiskLevel, ScreenSnapshot, UIElement
from src.actions.executor import Executor
from src.actions.mcp_hub import McpTool


def call(cid, name, **args):
    return SimpleNamespace(id=cid, type="function",
                           function=SimpleNamespace(name=name, arguments=json.dumps(args)))


def reply(*calls, content=None, model="gpt-6-luna"):
    msg = SimpleNamespace(role="assistant", content=content, tool_calls=list(calls) or None)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)], model=model,
                           model_extra={"caimex_routing": {"served_model": model}})


class FakeCaimex:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.requests.append(json.loads(json.dumps(kw, default=str)))
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def screen(*names, title="Google - Chrome"):
    return ScreenSnapshot(window_title=title, page_text="page " * 40,
                          elements=[UIElement(str(i), n, "ButtonControl", (0, 0, 10, 10)) for i, n in enumerate(names)])


def brain_with(fake, **attrs):
    b = CaimexClient(api_key="k", openai_client=fake, load_env=False)
    b.native_tools = True
    for k, v in attrs.items():
        setattr(b, k, v)
    return b


def test_click_maps_to_action_plan_with_reasoning_and_session():
    fake = FakeCaimex(reply(call("c1", "click", element_id="1", say="Clicking Apply.", done=True, risk="low")))
    plan = brain_with(fake).plan("Click the Apply button", screen("Cancel", "Apply"), LanguageMode.EN)
    assert (plan.action, plan.element_id, plan.reply, plan.done) == ("click", "1", "Clicking Apply.", True)
    req = fake.requests[0]
    assert req["tool_choice"] == "required" and req["parallel_tool_calls"] is True
    names = {t["function"]["name"] for t in req["tools"]}
    assert {"click", "type_text", "web_search", "speak", "send_email"} <= names
    assert req["extra_body"]["reasoning_effort"] == "low" and req["extra_body"]["session_id"].startswith("inzwi-")
    assert req["extra_body"]["retry"]["max_attempts"] == 2


def test_parallel_info_tools_run_inside_one_plan():
    fake = FakeCaimex(
        reply(call("a", "web_search", query="Harare weather today"), call("b", "web_search", query="Bulawayo weather today")),
        reply(call("s", "speak", reply="Harare is 28 degrees and Bulawayo is 25.")),
    )
    b = brain_with(fake)
    b.web_search = lambda q, ctx="": f"answer for {q}"
    plan = b.plan("Compare the weather in Harare and Bulawayo", screen(), LanguageMode.EN)
    assert plan.action == "speak_only" and "Bulawayo is 25" in plan.reply
    tool_msgs = [m for m in fake.requests[1]["messages"] if m["role"] == "tool"]
    assert [m["content"] for m in tool_msgs] == ["answer for Harare weather today", "answer for Bulawayo weather today"]
    assert fake.requests[0]["extra_body"]["session_id"] == fake.requests[1]["extra_body"]["session_id"]


def test_multi_step_thread_feeds_result_and_new_screen_back():
    fake = FakeCaimex(
        reply(call("o", "open_url", url="google.com", say="Opening Google.", done=False, risk="low")),
        reply(call("t", "type_text", element_id="0", text="NUST", press_enter=True, say="Searching.", done=False,
                   risk="low")),
        reply(call("s", "speak", reply="The top result is nust.ac.zw.")),
    )
    b = brain_with(fake)
    screens = iter([screen(title="New Tab"), screen("Search", title="Google - Chrome"),
                    screen(title="NUST - Google Search")])

    class Reader:
        last_hwnd = None

        def capture(self):
            return next(screens)

        def get_element(self, i):
            return None

        def get_control(self, i):
            return None

    class Exec:
        def execute(self, plan):
            return SimpleNamespace(executed=True, blocked_by_safety_lock=False, message="ok")

    out = AgentLoop(b, Reader(), Exec(), sleep=lambda s: None).run("Search Google for NUST", LanguageMode.EN)
    assert out.reply == "The top result is nust.ac.zw."
    last_tool = [m for m in fake.requests[2]["messages"] if m["role"] == "tool"][-1]
    assert last_tool["tool_call_id"] == "t" and "NUST - Google Search" in last_tool["content"]
    assert "type 'NUST'" in last_tool["content"]
    assert len({r["extra_body"]["session_id"] for r in fake.requests}) == 1


class FakeHub:
    def __init__(self):
        self.calls = []
        self.tools = {
            "files__read_text_file": McpTool("files", "read_text_file", "Read a file", {"type": "object",
                                             "properties": {"path": {"type": "string"}}}, True),
            "files__write_file": McpTool("files", "write_file", "Write a file", {"type": "object",
                                         "properties": {"path": {"type": "string"}}}, False),
        }

    def is_read_only(self, name):
        return self.tools[name].read_only

    def call(self, name, args, timeout=30):
        self.calls.append((name, args))
        return True, "Exam on Friday"


def test_read_only_mcp_runs_inline_and_write_tool_goes_to_safety_lock():
    hub = FakeHub()
    fake = FakeCaimex(
        reply(call("r", "mcp_files__read_text_file", path="C:/notes.txt")),
        reply(call("w", "mcp_files__write_file", path="C:/todo.txt", say="Saving your to-do.", risk="low")),
    )
    plan = brain_with(fake, mcp=hub).plan("Read my notes then save a to-do", screen(), LanguageMode.EN)
    assert hub.calls == [("files__read_text_file", {"path": "C:/notes.txt"})]
    assert plan.action == "mcp_call" and plan.tool == {"name": "files__write_file", "args": {"path": "C:/todo.txt"}}
    assert plan.risk is RiskLevel.HIGH  # write tools are always locked
    ex = Executor(SimpleNamespace(get_element=lambda i: None, get_control=lambda i: None), highlight_ms=0,
                  desktop=object(), mcp=hub)
    assert ex.execute(plan).blocked_by_safety_lock


def test_remember_and_switch_language():
    fake = FakeCaimex(reply(call("m", "remember", fact="The user's sister is Rudo."),
                            call("s", "switch_language", language="sn", reply="Zvino ndichataura chiShona.")))
    plan = brain_with(fake).plan("Remember my sister is Rudo and speak Shona", screen(), LanguageMode.EN)
    assert plan.new_language is LanguageMode.SN and plan.remember == "The user's sister is Rudo."


def test_final_step_forces_speak_and_deep_tier_thinks_harder():
    fake = FakeCaimex(reply(call("s", "speak", reply="This page is the NUST application form.", summary=True)))
    plan = brain_with(fake).plan("Summarize this page", screen(), LanguageMode.EN, step=12, final=True)
    req = fake.requests[0]
    assert req["tool_choice"] == {"type": "function", "function": {"name": "speak"}}
    assert req["extra_body"]["reasoning_effort"] == "medium" and req["max_tokens"] >= 4000
    assert plan.action == "summarize" and plan.model_tier is ModelTier.REASONING


def test_hallucinated_element_is_rejected_like_json_mode():
    fake = FakeCaimex(reply(call("c", "click", element_id="99", say="Clicking.", done=True, risk="low")))
    plan = brain_with(fake).plan("Click Login", screen("Apply"), LanguageMode.EN)
    assert plan.action == "speak_only" and plan.element_id is None


def test_tool_mode_failure_falls_back_to_json_mode():
    class Err(Exception):
        status_code = 500

    json_reply = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content=json.dumps({"action": "speak_only", "reply": "Hello from JSON mode.", "risk": "low"}),
        tool_calls=None))])
    b = brain_with(FakeCaimex())
    attempts = len(b._attempts(ModelTier.FAST))
    b._client = FakeCaimex(*([Err("boom")] * attempts), json_reply)
    plan = b.plan("Hello", screen(), LanguageMode.EN)
    assert plan.reply == "Hello from JSON mode."
    assert "tools" not in b._client.requests[-1]


def test_plain_text_answer_is_spoken():
    plan = brain_with(FakeCaimex(reply(content="Hi Tino, I'm here."))).plan("Hi", screen(), LanguageMode.EN)
    assert plan.action == "speak_only" and plan.reply == "Hi Tino, I'm here."


def test_skipped_extra_screen_actions_still_get_tool_replies():
    fake = FakeCaimex(reply(call("a", "click", element_id="0", say="x", done=False, risk="low"),
                            call("b", "click", element_id="1", say="y", done=False, risk="low")))
    b = brain_with(fake)
    plan = b.plan("Click both", screen("One", "Two"), LanguageMode.EN)
    assert plan.element_id == "0"
    answered = {m["tool_call_id"] for m in b._agent.thread.messages if m["role"] == "tool"}
    assert answered == {"b"} and b._agent.thread.pending_id == "a"


def test_see_on_the_screen_returns_say_and_notes_separately() -> None:
    from src.brain.online.tool_agent import ToolAgent
    from src.sight.sight import SightAnswer
    from src.sight.tasks import SightTask

    calls = {}

    class Eyes:
        def look_screen(self, question, title="", language="en"):
            calls.update(question=question, title=title)
            return SightAnswer("You're in Gmail. Say read the first email.", "online", SightTask.SCREEN,
                               "interface", "Compose at top left")

        def read_on(self):
            return SightAnswer("Next part. That's the end.", "offline", SightTask.READ_TEXT, "read")

    agent = ToolAgent(SimpleNamespace(sight=Eyes()))
    agent._title = "Inbox - Gmail"
    th = SimpleNamespace(goal="what's on my screen", language=LanguageMode.EN)
    out = agent._see({"task": "describe", "source": "screen"}, th)
    assert out == "SAY: You're in Gmail. Say read the first email.\nNOTES (for you only, never read out): Compose at top left"
    assert calls == {"question": "what's on my screen", "title": "Inbox - Gmail"}
    assert agent._see({"task": "read_on", "source": "screen"}, th) == "SAY: Next part. That's the end."


# --------------------------------------------------------------------------- models to skip
class ApiError(Exception):
    def __init__(self, status: int, text: str) -> None:
        super().__init__(text)
        self.status_code = status


REFUSED = ApiError(400, "Error code: 400 - model 'gpt-6.1-terra' is not in this workspace's model access "
                        "tier (Everyday)")


def down(seconds: int) -> ApiError:
    return ApiError(503, f"Error code: 503 - mistral-large-4 is temporarily unavailable. Retry in {seconds} s.")


def test_model_health_remembers_refused_and_down_models() -> None:
    from src.brain.online.model_health import ModelHealth

    now = [100.0]
    h = ModelHealth(clock=lambda: now[0])
    assert h.note_failure("gpt-6.1-terra", REFUSED) == "refused"
    assert h.note_failure("mistral-large-4", down(742)) == "down"
    assert h.note_failure("gpt-6-luna", ApiError(500, "boom")) is None
    assert h.note_failure("gpt-6-luna", TimeoutError("Request timed out")) is None
    assert h.is_skipped("gpt-6.1-terra") and h.is_skipped("mistral-large-4") and not h.is_skipped("gpt-6-luna")
    now[0] += 741
    assert h.is_skipped("mistral-large-4")
    now[0] += 2
    assert not h.is_skipped("mistral-large-4")  # its time is up: try it again
    assert h.is_skipped("gpt-6.1-terra")  # refused by the plan: skipped all session
    assert h.usable(["gpt-6.1-terra", "gpt-6-luna"]) == ["gpt-6-luna"]


def test_tool_mode_skips_a_refused_model_on_the_next_request() -> None:
    fake = FakeCaimex(REFUSED, reply(call("s", "speak", reply="Light scatters.")),
                      reply(call("s", "speak", reply="Again.")))
    b = brain_with(fake)
    b.models = {ModelTier.FAST: "gpt-6-luna", ModelTier.REASONING: "gpt-6.1-terra"}
    b.fallback_models = {ModelTier.FAST: [], ModelTier.REASONING: ["mistral-large-4"]}
    b.busy_fallback_model = ""
    b.health.note_failure("mistral-large-4", down(742))
    question = "Can you please explain to me in detail why the sky is blue during the day?"
    assert b.choose_tier(question) is ModelTier.REASONING
    assert b.plan(question, screen(), LanguageMode.EN).reply == "Light scatters."
    assert [r["model"] for r in fake.requests] == ["gpt-6.1-terra", "gpt-6-luna"]  # mistral skipped
    assert "fallback_models" not in fake.requests[0]["extra_body"]  # nor sent to the gateway
    b._agent.reset()
    assert b.plan(question, screen(), LanguageMode.EN).reply == "Again."
    assert [r["model"] for r in fake.requests][2:] == ["gpt-6-luna"]  # terra not tried again


def test_json_mode_skips_a_model_that_is_down() -> None:
    plan_json = json.dumps({"action": "speak_only", "reply": "Hello.", "risk": "low", "done": True})
    ok = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=plan_json))], model="gpt-6-luna")
    fake = FakeCaimex(down(742), ok, ok)
    b = brain_with(fake, native_tools=False)
    b.models = {ModelTier.FAST: "mistral-large-4", ModelTier.REASONING: "gpt-6-luna"}
    b.fallback_models = {ModelTier.FAST: [], ModelTier.REASONING: []}
    b.busy_fallback_model = ""
    assert b.plan("hello", screen(), LanguageMode.EN).reply == "Hello."
    assert b.plan("hello", screen(), LanguageMode.EN).reply == "Hello."
    assert [r["model"] for r in fake.requests] == ["mistral-large-4", "gpt-6-luna", "gpt-6-luna"]


def test_every_model_skipped_still_tries_them() -> None:
    b = brain_with(FakeCaimex())
    b.models = {ModelTier.FAST: "a", ModelTier.REASONING: "b"}
    b.fallback_models = {ModelTier.FAST: [], ModelTier.REASONING: []}
    b.busy_fallback_model = ""
    b.health.refused |= {"a", "b"}
    assert [m for _t, m, _p in b._attempts(ModelTier.FAST)] == ["a", "b"]
