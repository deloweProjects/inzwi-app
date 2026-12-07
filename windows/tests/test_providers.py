"""providers: auto (CAIMEx) and custom per-task model choices, bad settings, connections, breakers,
and the brain / speech / sight wiring that uses them."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from src.core import netstate
from src.core.contracts import ModelTier
from src.providers import Providers, Task, load_profile, parse_task

KEY = "sk-" + "x" * 32


def _profile(tmp_path, data: dict | None = None, **env):
    path = tmp_path / "providers.json"
    if data is not None:
        path.write_text(json.dumps(data), encoding="utf-8")
    return load_profile({"CAIMEX_API_KEY": KEY, **env}, path)


def test_auto_sends_every_task_to_caimex_and_honours_env_pins(tmp_path):
    p = _profile(tmp_path, CAIMEX_FAST_MODEL="glm-5.3-flash", CAIMEX_TTS_VOICE="nova")
    assert p.mode == "auto" and not p.problems
    assert {c.provider for c in p.online.values()} == {"caimex"}
    assert p.online[Task.CHAT_FAST].model == "glm-5.3-flash"
    assert p.online[Task.CHAT_DEEP].model == "caimex/auto" and p.online[Task.VISION].model == "caimex/auto"
    assert p.online[Task.TTS].options == {"voice": "nova", "native_model": "languages-lab-tts-large-1.3"}
    assert p.offline[Task.STT] == "whisper" and p.offline[Task.TTS] == "kokoro"


def test_custom_picks_a_model_per_task_and_keeps_caimex_for_the_rest(tmp_path):
    p = _profile(tmp_path, {"mode": "custom", "online": {
        "vision": {"provider": "openai", "model": "gpt-4.1-mini"},
        "deep thinking": {"provider": "openrouter", "model": "anthropic/claude-sonnet-4.5"},
        "translate": "ollama"}})  # shorthand without a model: ollama has no default -> rejected
    assert p.online[Task.VISION].provider == "openai" and p.online[Task.VISION].model == "gpt-4.1-mini"
    assert p.online[Task.CHAT_DEEP].model == "anthropic/claude-sonnet-4.5"
    assert p.online[Task.CHAT_FAST].provider == "caimex"
    assert p.online[Task.TRANSLATE].provider == "caimex" and any("ollama" in x.lower() for x in p.problems)


def test_a_bad_setting_never_breaks_inzwi(tmp_path):
    p = _profile(tmp_path, {"mode": "custom", "online": {
        "stt": {"provider": "openrouter", "model": "x"},     # OpenRouter has no speech
        "vision": {"provider": "nobody", "model": "y"},      # unknown provider
        "dreams": {"provider": "openai", "model": "z"}},     # unknown task
        "offline": {"tts": "robot"}})
    assert {c.provider for c in p.online.values()} == {"caimex"} and len(p.problems) == 4
    assert p.offline[Task.TTS] == "kokoro"
    (tmp_path / "providers.json").write_text("{not json", encoding="utf-8")
    broken = load_profile({}, tmp_path / "providers.json")
    assert broken.mode == "auto" and broken.problems


def test_env_mode_overrides_the_file_and_custom_providers_can_be_added(tmp_path):
    data = {"mode": "custom", "online": {"chat_fast": {"provider": "mylab", "model": "lab-1"}},
            "providers": {"mylab": {"base_url": "https://lab.example/v1", "key_env": "MYLAB_KEY", "tasks": ["chat_fast"]}}}
    assert _profile(tmp_path, data).online[Task.CHAT_FAST].provider == "mylab"
    assert _profile(tmp_path, data, INZWI_MODELS="auto").online[Task.CHAT_FAST].provider == "caimex"
    assert parse_task("seeing") is Task.VISION and parse_task("chat-deep") is Task.CHAT_DEEP


def _hub(tmp_path, data=None, **env):
    opened = []

    def opener(base_url, key):
        opened.append(base_url)
        return SimpleNamespace(base_url=base_url, key=key)

    env = {"CAIMEX_API_KEY": KEY, **env}
    return Providers(_profile(tmp_path, data, **env), env, opener=opener, path=tmp_path / "providers.json"), opened


def test_one_client_per_provider_and_missing_keys_only_disable_that_provider(tmp_path):
    hub, opened = _hub(tmp_path, {"mode": "custom", "online": {
        "vision": {"provider": "openai", "model": "gpt-4.1-mini"},
        "translate": {"provider": "ollama", "model": "llama3.2"}}})
    assert hub.client(Task.CHAT_FAST) is hub.client(Task.SEARCH)          # CAIMEx opened once
    assert hub.client(Task.VISION) is None and "OPENAI_API_KEY" in hub.problem(Task.VISION)
    assert hub.client(Task.TRANSLATE).base_url == "http://localhost:11434/v1"  # local: no key needed
    assert opened == ["https://api.caimex.ai/v1", "http://localhost:11434/v1"]
    assert hub.route(Task.CHAT_FAST).router and not hub.route(Task.TRANSLATE).router


def test_each_provider_has_its_own_breaker(tmp_path):
    hub, _ = _hub(tmp_path, {"mode": "custom", "online": {"vision": {"provider": "openai", "model": "m"}}},
                  OPENAI_API_KEY=KEY)
    assert hub.breaker(Task.CHAT_FAST) is netstate.CAIMEX
    assert hub.breaker(Task.VISION) is not netstate.CAIMEX and hub.breaker(Task.VISION).name == "openai"


def test_describe_is_short_and_spoken(tmp_path):
    hub, _ = _hub(tmp_path)
    assert hub.describe().startswith("Everything goes through CAIMEx")
    hub, _ = _hub(tmp_path, {"mode": "custom", "online": {"vision": {"provider": "openai", "model": "m"}}})
    assert hub.describe() == ("Custom models: seeing uses OpenAI. Everything else uses CAIMEx's choice. "
                              "Say let CAIMEx choose to go back to automatic.")


# ---------------------------------------------------------------- the brain on mixed providers

class Fake:
    def __init__(self, name):
        self.name, self.requests = name, []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.requests.append(kw)
        msg = SimpleNamespace(content='{"action": "speak_only", "reply": "Hi.", "risk": "low"}', tool_calls=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


def test_the_brain_uses_each_tasks_provider_and_sends_caimex_fields_only_to_caimex(tmp_path):
    from src.brain.online.client import CaimexClient

    fakes = {"https://api.caimex.ai/v1": Fake("caimex"), "https://api.openai.com/v1": Fake("openai")}
    env = {"CAIMEX_API_KEY": KEY, "OPENAI_API_KEY": KEY, "CAIMEX_REASONING_FALLBACK_MODELS": "backup"}
    profile = _profile(tmp_path, {"mode": "custom", "online": {
        "chat_deep": {"provider": "openai", "model": "gpt-4.1"}, "vision": {"provider": "openai", "model": "gpt-4.1-mini"}}},
        **env)
    brain = CaimexClient(load_env=False, providers=Providers(profile, env, opener=lambda url, key: fakes[url]))
    assert brain.client_for(ModelTier.FAST).name == "caimex" and brain.client_for(ModelTier.REASONING).name == "openai"
    assert brain.models[ModelTier.REASONING] == "gpt-4.1" and brain.vision_model == "gpt-4.1-mini"
    brain._complete(ModelTier.REASONING, "gpt-4.1", None, [{"role": "user", "content": "x"}])
    assert "extra_body" not in fakes["https://api.openai.com/v1"].requests[-1]   # OpenAI rejects unknown fields
    brain._complete(ModelTier.FAST, "glm-5.3-flash", None, [{"role": "user", "content": "x"}])
    assert "retry" in fakes["https://api.caimex.ai/v1"].requests[-1]["extra_body"]
    agentic = brain.tool_request(ModelTier.REASONING, "gpt-4.1", [], [], "auto", "s1")
    assert "session_id" not in agentic["extra_body"] and "retry" not in agentic["extra_body"]


def test_app_hands_speech_its_listening_and_speaking_connections(tmp_path):
    from src.main import InzwiApp

    env = {"CAIMEX_API_KEY": KEY, "OPENAI_API_KEY": KEY, "CAIMEX_STT_MODEL": "stt-x"}
    profile = _profile(tmp_path, {"mode": "custom", "online": {"tts": {"provider": "openai", "model": "tts-1", "voice": "nova"}}},
                       **env)
    providers = Providers(profile, env, opener=lambda url, key: SimpleNamespace(url=url))
    brain = SimpleNamespace(providers=providers, client_task=providers.client)
    args = InzwiApp._voice_connections(brain)
    assert args["openai_client"].url == "https://api.caimex.ai/v1" and args["stt_model"] == "stt-x"
    assert args["tts_client"].url == "https://api.openai.com/v1" and (args["tts_model"], args["tts_voice"]) == ("tts-1", "nova")
    assert InzwiApp._voice_connections(SimpleNamespace(openai="c")) == {"openai_client": "c"}


@pytest.mark.parametrize("task", list(Task))
def test_every_task_has_a_caimex_default(task, tmp_path):
    assert _profile(tmp_path).online[task].model


# ---------------------------------------------------------------- changing the setup (by voice or settings)

def test_changes_are_checked_saved_and_announced(tmp_path):
    hub, _ = _hub(tmp_path, OPENAI_API_KEY=KEY)
    heard = []
    hub.on_change(lambda: heard.append(hub.provider(Task.VISION)))
    assert hub.set_online(Task.VISION, "openai") == ""                    # default model filled in
    assert (hub.mode, hub.model(Task.VISION), heard) == ("custom", "gpt-4.1-mini", ["openai"])
    saved = json.loads((tmp_path / "providers.json").read_text())
    assert saved["mode"] == "custom" and saved["online"]["vision"]["provider"] == "openai"
    assert KEY not in (tmp_path / "providers.json").read_text()           # keys are never saved
    assert "can't do" in hub.set_online(Task.STT, "openrouter", "x")     # refused: nothing changes
    assert hub.provider(Task.STT) == "caimex" and len(heard) == 1


def test_switching_to_auto_keeps_the_custom_picks_for_later(tmp_path):
    hub, _ = _hub(tmp_path, OPENAI_API_KEY=KEY)
    hub.set_online(Task.VISION, "openai", "gpt-4.1")
    hub.set_mode("auto")
    assert hub.provider(Task.VISION) == "caimex"
    hub.set_mode("custom")
    assert hub.model(Task.VISION) == "gpt-4.1"
    reloaded = load_profile({"CAIMEX_API_KEY": KEY}, tmp_path / "providers.json")
    assert reloaded.mode == "custom" and reloaded.online[Task.VISION].model == "gpt-4.1"
    hub.reset()
    assert hub.mode == "auto" and not hub.profile.custom


def test_a_provider_without_a_key_is_refused_with_how_to_fix_it(tmp_path):
    hub, _ = _hub(tmp_path)
    why = hub.set_online(Task.VISION, "openai")
    assert "OPENAI_API_KEY" in why and hub.provider(Task.VISION) == "caimex"
    assert "don't know a provider" in hub.set_online(Task.VISION, "skynet")
    assert hub.set_online(Task.TRANSLATE, "ollama", "llama3.2") == ""     # local: no key needed


def test_offline_picks_and_the_local_chat_model(tmp_path):
    hub, opened = _hub(tmp_path)
    assert hub.offline_chat() is None                                     # default: commands only
    assert hub.set_offline(Task.TTS, "sapi") == "" and hub.offline_engine(Task.TTS) == "sapi"
    assert "no offline" in hub.set_offline(Task.TTS, "robot")
    assert hub.set_offline(Task.CHAT_FAST, "ollama") == ""
    client, model, breaker = hub.offline_chat()
    assert model == "llama3.2" and client.base_url == "http://localhost:11434/v1" and breaker.name == "ollama"
    assert "the Windows voice" in hub.describe() and "llama3.2" in hub.describe()
    saved = json.loads((tmp_path / "providers.json").read_text())
    assert saved["offline"] == {"tts": "sapi", "chat": {"engine": "ollama", "model": "llama3.2"}}
    assert load_profile({}, tmp_path / "providers.json").offline_models[Task.CHAT_FAST] == "llama3.2"


def test_the_brain_and_app_pick_up_a_change_at_once(tmp_path):
    from src.brain.online.client import CaimexClient
    from src.main import InzwiApp

    fakes = {"https://api.caimex.ai/v1": Fake("caimex"), "https://api.openai.com/v1": Fake("openai")}
    env = {"CAIMEX_API_KEY": KEY, "OPENAI_API_KEY": KEY}
    providers = Providers(_profile(tmp_path, **env), env, opener=lambda url, key: fakes[url],
                          path=tmp_path / "providers.json")
    brain = CaimexClient(load_env=False, providers=providers)
    voice_calls, sight = [], SimpleNamespace(online=None)
    app = SimpleNamespace(brain=brain, sight=sight, voice=SimpleNamespace(set_connections=lambda **kw: voice_calls.append(kw)),
                          _voice_connections=InzwiApp._voice_connections)
    providers.on_change(lambda: InzwiApp._apply_models(app))
    assert providers.set_online(Task.CHAT_DEEP, "openai", "gpt-4.1") == ""
    providers.set_online(Task.VISION, "openai", "gpt-4.1-mini")
    providers.set_offline(Task.TTS, "sapi")
    assert brain.models[ModelTier.REASONING] == "gpt-4.1" and brain.client_for(ModelTier.REASONING).name == "openai"
    assert sight.online.model == "gpt-4.1-mini" and sight.online.client.name == "openai"
    assert voice_calls[-1]["voice_pick"] == "sapi" and voice_calls[-1]["tts_breaker"] is netstate.CAIMEX


def test_offline_the_local_model_answers_free_questions(tmp_path):
    from src.brain.online.client import CaimexClient
    from src.core.contracts import LanguageMode, ScreenSnapshot

    class Local:
        def __init__(self, fail=False):
            self.fail, self.requests = fail, []
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

        def _create(self, **kw):
            self.requests.append(kw)
            if self.fail:
                raise ConnectionError("ollama not running")
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
                content="**Sure.** A haiku is a short poem of three lines."))])

    snap = ScreenSnapshot(window_title="", page_text="", elements=[])
    for fail, expected in ((False, "Sure. A haiku is a short poem of three lines."), (True, "CAIMEX_API_KEY")):
        local = Local(fail)
        env = {}  # no CAIMEx key at all: offline
        providers = Providers(_profile(tmp_path), env, opener=lambda url, key: local, path=tmp_path / "providers.json")
        providers.set_offline(Task.CHAT_FAST, "ollama", "llama3.2")
        brain = CaimexClient(api_key="", load_env=False, providers=providers)
        brain._client = None
        plan = brain.plan("what is a haiku", snap, LanguageMode.EN)
        assert plan.action == "speak_only" and (plan.reply == expected if not fail else expected in plan.reply)
        assert local.requests[0]["model"] == "llama3.2" and "cannot use the internet" in local.requests[0]["messages"][0]["content"]


def test_without_a_local_model_offline_replies_are_unchanged(tmp_path):
    from src.brain.online.client import CaimexClient
    from src.core.contracts import LanguageMode, ScreenSnapshot

    providers = Providers(_profile(tmp_path), {}, opener=lambda url, key: None, path=tmp_path / "providers.json")
    brain = CaimexClient(api_key="", load_env=False, providers=providers)
    brain._client = None
    plan = brain.plan("what is a haiku", ScreenSnapshot(window_title="", page_text="", elements=[]), LanguageMode.EN)
    assert "Answered by the local model" not in plan.reason


def test_settings_screen_state_and_save(tmp_path):
    from src.providers import apply_settings, settings_state

    hub, _ = _hub(tmp_path, OPENAI_API_KEY=KEY)
    state = settings_state(hub)
    vision = next(t for t in state["tasks"] if t["key"] == "vision")
    assert state["mode"] == "auto" and vision["provider"] == "caimex" and "openrouter" in vision["providers"]
    stt = next(t for t in state["tasks"] if t["key"] == "stt")
    assert "openrouter" not in stt["providers"]                      # it can't listen
    msg = apply_settings(hub, {"mode": "custom", "voice": "sapi",
                               "tasks": {"vision": {"provider": "openai", "model": ""},
                                         "search": {"provider": "openrouter", "model": "x"},
                                         "stt": {"provider": "caimex", "model": "whisper-1"}},
                               "chat": {"engine": "ollama", "model": "qwen2.5"}})
    assert hub.provider(Task.VISION) == "openai" and hub.model(Task.VISION) == "gpt-4.1-mini"
    assert hub.offline_engine(Task.TTS) == "sapi" and hub.profile.offline_models[Task.CHAT_FAST] == "qwen2.5"
    assert msg.startswith("Saved.") and "web search" in msg and "can't do" in msg
    apply_settings(hub, {"mode": "auto", "tasks": {"vision": {"provider": "caimex", "model": "caimex/auto"}}})
    assert hub.mode == "auto" and Task.VISION not in hub.profile.custom
