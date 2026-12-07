"""Shared test setup."""

from __future__ import annotations

import os

import pytest

# Never load a developer's real .env (and its CAIMEX_API_KEY) into tests: set before any test module
# imports src.core.config. Tests that check .env loading pass an explicit file to config.load_env().
os.environ["INZWI_NO_DOTENV"] = "1"


@pytest.fixture(autouse=True)
def _no_real_offline_tts(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """VoiceIO tests must not load the real MMS-TTS models (torch start-up takes ~15 s).
    Tests that want real offline synthesis live in test_offline_tts.py, or pass their own synth."""
    if request.module.__name__.endswith("test_offline_tts"):
        return
    monkeypatch.setattr("src.speech.offline.engines.default_offline_tts_synth", lambda text, lang: None)


@pytest.fixture(autouse=True)
def _private_reminders(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Saved reminders go to a temp file, never the developer's %APPDATA%."""
    monkeypatch.setenv("INZWI_REMINDERS_PATH", str(tmp_path / "reminders.json"))


@pytest.fixture(autouse=True)
def _no_real_mcp(monkeypatch: pytest.MonkeyPatch) -> None:
    """InzwiApp must not spawn real MCP servers (npx/uvx) in tests; test_mcp.py covers the hub."""
    monkeypatch.setenv("INZWI_MCP", "0")


@pytest.fixture(autouse=True)
def _default_providers(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Tests use the shipped model setup (auto, CAIMEx), never a personal providers.json."""
    monkeypatch.setenv("INZWI_PROVIDERS_FILE", str(tmp_path / "no-providers.json"))
    monkeypatch.delenv("INZWI_MODELS", raising=False)
    monkeypatch.setenv("INZWI_UI", "classic")  # never start the real C# window in tests (test_appui fakes it)


@pytest.fixture(autouse=True)
def _json_mode_brain(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Most brain tests script JSON-mode replies; test_tool_agent.py covers native tool mode."""
    if not request.module.__name__.endswith("test_tool_agent"):
        monkeypatch.setenv("CAIMEX_NATIVE_TOOLS", "0")


@pytest.fixture(autouse=True)
def _reset_offline_mode():
    """The offline-mode breakers are process-wide; start every test online."""
    from src.core import netstate

    netstate.reset_all()
    yield
    netstate.reset_all()


@pytest.fixture(autouse=True)
def _no_real_offline_stt(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """VoiceIO tests must not load the real Whisper models; test_offline_stt.py covers those."""
    if request.module.__name__.endswith("test_offline_stt"):
        return
    monkeypatch.setattr("src.speech.offline.engines.default_offline_stt", lambda wav, lang: None)


@pytest.fixture(autouse=True)
def _no_real_sapi(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Never call the real Windows voice from VoiceIO tests (slow, COM); test_speech_engines covers it."""
    if request.module.__name__.endswith("test_speech_engines"):
        return
    monkeypatch.setattr("src.speech.offline.engines.default_sapi_synth", lambda text, lang: None)


@pytest.fixture(autouse=True)
def _no_always_on_mic(monkeypatch: pytest.MonkeyPatch) -> None:
    """warm_up() would open the real microphone; tests opt in explicitly with a fake backend."""
    monkeypatch.setattr("src.speech.voice.ALWAYS_ON_MIC", False)


@pytest.fixture(autouse=True)
def _no_real_kokoro(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Kokoro voice is off in tests (slow ONNX load); test_speech_engines turns it on to check it."""
    monkeypatch.setenv("INZWI_KOKORO", "0")


@pytest.fixture(autouse=True)
def _no_health_ping(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch):
    """No background CAIMEx pings in tests (they would flip offline mode at random moments), and
    no mode listeners left over from earlier tests' apps."""
    from src.core import netstate

    if not request.module.__name__.endswith("test_modes"):
        monkeypatch.setattr(netstate, "start_health_ping", lambda client, interval=0: None)
    yield
    netstate.MODES.listeners.clear()
    netstate.MODES.reset()


@pytest.fixture(autouse=True)
def _no_real_screen_reader_silencing(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Never tap the real Control key from tests (test_screen_readers covers the module)."""
    monkeypatch.setattr("src.speech.voice._default_silence_screen_reader", lambda: None)


@pytest.fixture
def per_language_voice(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests of the optional per-language voices (INZWI_UNIVERSAL_VOICE=0); the default is one English voice."""
    monkeypatch.setattr("src.speech.voice.UNIVERSAL_VOICE", False)
