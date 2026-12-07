"""Configuration: .env loading, API-key validation, and that every CAIMEx / Edge setting reaches the
request that uses it. No network, no real key: CAIMEx is mocked; tests run with INZWI_NO_DOTENV=1."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.core import config
from src.brain.online.client import CaimexClient
from src.core.contracts import LanguageMode, ModelTier, ScreenSnapshot
from src.speech.voice import VoiceIO, edge_voice_for

ROOT = Path(__file__).resolve().parent.parent

# Distinct probe values, so a test can tell "read from the environment" from "hard-coded default".
PROBE = {
    "CAIMEX_BASE_URL": "https://probe.caimex.test/v1",
    "CAIMEX_FAST_MODEL": "probe-fast",
    "CAIMEX_FAST_ROUTING_POLICY": "probe-latency",
    "CAIMEX_REASONING_MODEL": "probe-deep",
    "CAIMEX_REASONING_ROUTING_POLICY": "probe-quality",
    "CAIMEX_TRANSLATE_MODEL": "probe-translate",
    "CAIMEX_STT_MODEL": "probe-stt",
    "CAIMEX_TTS_MODEL": "probe-tts",
    "CAIMEX_TTS_VOICE": "probe-voice",
    "EDGE_TTS_VOICE_EN": "probe-edge-en",
    "EDGE_TTS_VOICE_ZU": "probe-edge-zu",
}


@pytest.fixture
def probe_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for k, v in PROBE.items():
        monkeypatch.setenv(k, v)


def _completion(content: str) -> SimpleNamespace:
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def _reply(reply: str = "ok") -> str:
    return json.dumps({"action": "speak_only", "element_id": None, "reply": reply, "risk": "low"})


# --------------------------------------------------------------------------- .env loading
def test_load_env_reads_file_but_never_overrides_real_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = tmp_path / ".env"
    env.write_text("CAIMEX_FAST_MODEL=from-file\nCAIMEX_TRANSLATE_MODEL=from-file\n", encoding="utf-8")
    monkeypatch.delenv("INZWI_NO_DOTENV")
    monkeypatch.delenv("CAIMEX_FAST_MODEL", raising=False)
    monkeypatch.setenv("CAIMEX_TRANSLATE_MODEL", "from-real-env")
    monkeypatch.setattr(config, "_loaded", None)
    assert config.load_env(env) is True
    import os
    assert os.environ["CAIMEX_FAST_MODEL"] == "from-file"
    assert os.environ["CAIMEX_TRANSLATE_MODEL"] == "from-real-env"
    monkeypatch.delenv("CAIMEX_FAST_MODEL")  # don't leak into other tests


def test_load_env_is_disabled_in_tests_and_tolerates_a_missing_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = tmp_path / ".env"
    env.write_text("INZWI_PROBE_X=1\n", encoding="utf-8")
    monkeypatch.setattr(config, "_loaded", None)
    assert config.load_env(env) is False  # INZWI_NO_DOTENV=1 (conftest)
    monkeypatch.delenv("INZWI_NO_DOTENV")
    assert config.load_env(tmp_path / "missing.env") is False


def test_settings_read_at_import_time_come_from_dotenv(tmp_path: Path) -> None:
    """Regression: .env used to be loaded inside CaimexClient(), after main.py / caimex_client.py had
    already read INZWI_SPEAK_LANGUAGE, CAIMEX_PLAN_MAX_TOKENS, ... at import time."""
    shutil.copytree(ROOT / "src", tmp_path / "src", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / ".env").write_text("INZWI_SPEAK_LANGUAGE=native\nCAIMEX_PLAN_MAX_TOKENS=123\n", encoding="utf-8")
    code = ("import src.main as m, src.brain.online.client as c; "
            "print(m.ENGLISH_VOICE_ONLY, c.PLAN_MAX_TOKENS)")
    import os
    env = {k: v for k, v in os.environ.items()
           if k not in ("INZWI_NO_DOTENV", "INZWI_SPEAK_LANGUAGE", "CAIMEX_PLAN_MAX_TOKENS")}
    env["QT_QPA_PLATFORM"] = "offscreen"
    out = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, env=env,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    assert out.stdout.split()[-2:] == ["False", "123"]


@pytest.mark.parametrize("module", ["main.py", "brain/online/client.py"])
def test_config_is_the_first_src_import(module: str) -> None:
    lines = (ROOT / "src" / module).read_text(encoding="utf-8").splitlines()
    src_imports = [ln for ln in lines if ln.startswith(("from src", "import src"))]
    assert src_imports[0].startswith("from src.core import config")


# --------------------------------------------------------------------------- API key validation
@pytest.mark.parametrize("key,ok", [("", False), ("   ", False), (None, False),
                                    ("your-caimex-api-key-here", False), ("sk-real-looking", True)])
def test_api_key_configured(key: str | None, ok: bool) -> None:
    assert config.api_key_configured(key) is ok


@pytest.mark.parametrize("key", ["", "your-caimex-api-key-here"])
def test_missing_or_placeholder_key_says_add_the_key(key: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAIMEX_API_KEY", key)
    client = CaimexClient(load_env=False)
    assert client.openai is None and client.missing_key is True
    reply = client.plan("hello", ScreenSnapshot(window_title="x"), LanguageMode.EN).reply
    assert "No CAIMEx API key" in reply and "connection" not in reply


def test_key_is_never_in_the_client_repr_or_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "sk-secret-value-12345"
    mock = MagicMock()
    mock.chat.completions.create.side_effect = RuntimeError("boom")
    client = CaimexClient(api_key=secret, openai_client=mock, load_env=False)
    client.plan("hello", ScreenSnapshot(window_title="x"), LanguageMode.EN)
    assert secret not in repr(client) and secret not in (client.last_error or "")


# --------------------------------------------------------------------------- each setting is wired
def test_key_and_base_url_reach_the_openai_client(probe_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAIMEX_API_KEY", "sk-probe")
    client = CaimexClient(load_env=False)
    assert client.openai is not None
    assert client.openai.api_key == "sk-probe"
    assert str(client.openai.base_url).rstrip("/") == PROBE["CAIMEX_BASE_URL"]


def test_fast_and_reasoning_models_and_policies(probe_env: None) -> None:
    mock = MagicMock()
    mock.chat.completions.create.side_effect = [_completion(_reply()), _completion(_reply())]
    client = CaimexClient(openai_client=mock, load_env=False)
    snap = ScreenSnapshot(window_title="x")
    client.plan("click the apply button", snap, LanguageMode.EN)
    client.plan("summarize this page", snap, LanguageMode.EN)
    fast, deep = (c.kwargs for c in mock.chat.completions.create.call_args_list)
    assert client.last_tier is ModelTier.REASONING
    assert fast["model"] == "probe-fast"
    assert deep["model"] == "probe-deep"
    # routing_policy is only sent for caimex/* models; with probe names check what the client holds
    assert client.routing_policies == {ModelTier.FAST: "probe-latency", ModelTier.REASONING: "probe-quality"}


def test_routing_policy_is_sent_for_caimex_models(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAIMEX_FAST_MODEL", "caimex/auto")
    monkeypatch.setenv("CAIMEX_FAST_ROUTING_POLICY", "latency-first")
    monkeypatch.setenv("CAIMEX_REASONING_MODEL", "caimex/auto")
    monkeypatch.setenv("CAIMEX_REASONING_ROUTING_POLICY", "quality-first")
    mock = MagicMock()
    mock.chat.completions.create.side_effect = [_completion(_reply()), _completion(_reply())]
    client = CaimexClient(openai_client=mock, load_env=False)
    snap = ScreenSnapshot(window_title="x")
    client.plan("click the apply button", snap, LanguageMode.EN)
    client.plan("summarize this page", snap, LanguageMode.EN)
    fast, deep = (c.kwargs for c in mock.chat.completions.create.call_args_list)
    assert fast["extra_body"]["routing_policy"] == "latency-first"
    assert deep["extra_body"]["routing_policy"] == "quality-first"


def test_translation_uses_the_translate_model(probe_env: None) -> None:
    mock = MagicMock()
    mock.chat.completions.create.return_value = _completion("Ndinoda kutumira email")
    client = CaimexClient(openai_client=mock, load_env=False)
    assert client.translate("I want to send an email", "en", "sn", kind="reply")
    assert mock.chat.completions.create.call_args.kwargs["model"] == "probe-translate"


def test_stt_and_tts_use_the_configured_models_and_voice(probe_env: None) -> None:
    mock = MagicMock()
    mock.audio.transcriptions.create.return_value = SimpleNamespace(text="hello")
    mock.audio.speech.create.return_value = SimpleNamespace(read=lambda: b"MP3")
    voice = VoiceIO(mock, player=lambda *a: None)
    assert voice._caimex_stt(b"RIFF....") == "hello"
    assert mock.audio.transcriptions.create.call_args.kwargs["model"] == "probe-stt"
    assert voice._caimex_tts("Hello", LanguageMode.EN) is not None
    kw = mock.audio.speech.create.call_args.kwargs
    assert (kw["model"], kw["voice"]) == ("probe-tts", "probe-voice")


def test_edge_tts_fallback_voices(probe_env: None) -> None:
    assert edge_voice_for(LanguageMode.EN) == "probe-edge-en"
    assert edge_voice_for(LanguageMode.SN) == "probe-edge-zu"
    assert edge_voice_for(LanguageMode.ND) == "probe-edge-zu"
    synth = MagicMock(return_value=b"MP3")
    voice = VoiceIO(None, player=lambda *a: None, edge_tts_synth=synth)
    assert voice._edge("Hello", LanguageMode.EN) is not None
    assert synth.call_args.args[1] == "probe-edge-en"


def test_shipped_defaults_match_env_example(monkeypatch: pytest.MonkeyPatch) -> None:
    """.env.example documents the real values; the code's defaults for routing must agree."""
    values = dict(ln.split("=", 1) for ln in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
                  if "=" in ln and not ln.startswith("#"))
    for k in ("CAIMEX_BASE_URL", "CAIMEX_FAST_MODEL", "CAIMEX_FAST_ROUTING_POLICY", "CAIMEX_REASONING_MODEL",
              "CAIMEX_REASONING_ROUTING_POLICY", "CAIMEX_TRANSLATE_MODEL"):
        monkeypatch.delenv(k, raising=False)
    client = CaimexClient(openai_client=MagicMock(), load_env=False)
    assert client.base_url == values["CAIMEX_BASE_URL"]
    assert client.models[ModelTier.FAST] == values["CAIMEX_FAST_MODEL"]
    assert client.routing_policies[ModelTier.FAST] == values["CAIMEX_FAST_ROUTING_POLICY"]
    assert client.models[ModelTier.REASONING] == values["CAIMEX_REASONING_MODEL"]
    assert client.routing_policies[ModelTier.REASONING] == values["CAIMEX_REASONING_ROUTING_POLICY"]
    assert client.translate_model == values["CAIMEX_TRANSLATE_MODEL"]
    assert values["CAIMEX_API_KEY"] == "your-caimex-api-key-here"  # placeholder only, never a real key


# --------------------------------------------------------------------------- git protection
def test_dotenv_is_git_ignored_and_never_tracked() -> None:
    if shutil.which("git") is None or not (ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    for name in (".env", ".env.local"):
        assert subprocess.run(["git", "check-ignore", "-q", name], cwd=ROOT).returncode == 0, name
    assert subprocess.run(["git", "check-ignore", "-q", ".env.example"], cwd=ROOT).returncode == 1
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    assert ".env" not in tracked
