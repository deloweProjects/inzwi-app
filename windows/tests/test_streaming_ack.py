"""Sentence-streaming speech and the cached "one moment" acknowledgements (plan §3.3, A4)."""

from __future__ import annotations

import os
import threading
import time
from unittest.mock import MagicMock

import pytest

from src.core import netstate
from src.speech import voice as vio
from src.core.contracts import LanguageMode
from src.speech.voice import ACKNOWLEDGEMENTS, VoiceIO, split_sentences

EN, SN, ND = LanguageMode.EN, LanguageMode.SN, LanguageMode.ND


@pytest.fixture(autouse=True)
def _ack_dir(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vio, "ACK_DIR", str(tmp_path / "ack"))
    netstate.EDGE_TTS.mark_down("test")


def test_split_sentences() -> None:
    assert split_sentences("Hello.") == ["Hello."]
    assert split_sentences("") == []
    assert split_sentences("Done. I opened Notepad for you. It has three buttons: Save and Help. Anything else?") == [
        "Done. I opened Notepad for you.", "It has three buttons: Save and Help.", "Anything else?"]
    assert split_sentences("Mr. Moyo called at 3.5 p.m. today. He wants a reply now.") == [
        "Mr. Moyo called at 3.5 p.m. today.", "He wants a reply now."]


def test_long_reply_streams_sentence_by_sentence() -> None:
    events: list = []

    def synth(text: str, lang: str) -> bytes:
        events.append(("synth", text))
        time.sleep(0.05)
        return text.encode()

    def play(audio: bytes, suffix: str) -> None:
        events.append(("play", audio.decode()))
        time.sleep(0.1)

    voice = VoiceIO(None, player=play, kokoro_synth=synth)
    voice.speak("The first sentence is right here. The second sentence follows it. And the third one ends.", EN)
    played = [e[1] for e in events if e[0] == "play"]
    assert played == ["The first sentence is right here.", "The second sentence follows it.", "And the third one ends."]
    # sentence 2 was synthesised before sentence 1 finished playing: no gap of a full synthesis
    assert events.index(("synth", "The second sentence follows it.")) < events.index(("play", played[1]))
    assert events[0] == ("synth", played[0]) and events[1][0] in ("synth", "play")


def test_barge_in_stops_the_stream() -> None:
    played: list = []
    voice = VoiceIO(None, kokoro_synth=lambda t, l: t.encode())

    def play(audio: bytes, suffix: str) -> None:
        played.append(audio)
        voice.stop_speaking()  # the user talks over the first sentence

    voice.player = play
    voice.speak("The first sentence is right here. The second sentence follows it. And a third one.", EN)
    assert len(played) == 1 and not voice.speaking


def test_acknowledgements_each_in_their_language_varied_and_cached_on_disk(tmp_path) -> None:
    rendered: list = []
    synth = lambda t, l: rendered.append((t, l)) or t.encode()  # noqa: E731
    netstate.CAIMEX.mark_down("test")  # Shona and Ndebele come from the on-PC voice here
    voice = VoiceIO(MagicMock(), player=lambda a, s: None, kokoro_synth=synth, offline_tts_synth=synth)
    assert voice.acknowledge(EN) is False  # nothing rendered yet: never synthesises on the hot path
    ready = voice.prerender_acknowledgements()
    assert ready == len(ACKNOWLEDGEMENTS[EN]) + len(ACKNOWLEDGEMENTS[SN])  # no on-PC Ndebele voice
    assert [t for t, l in rendered if l == "en"] == ACKNOWLEDGEMENTS[EN]   # English: Kokoro only
    assert [t for t, l in rendered if l == "sn"] == ACKNOWLEDGEMENTS[SN]   # Shona: a Shona voice
    names = [os.path.basename(f) for f in os.listdir(vio.ACK_DIR)]
    assert {n.split("-")[0] for n in names} == {"en", "sn"} and not any(n.startswith("en-offline") for n in names)

    played: list = []
    voice2 = VoiceIO(None, player=lambda a, s: played.append(a.decode()),
                     kokoro_synth=lambda t, l: pytest.fail("must come from the disk cache"),
                     offline_tts_synth=lambda t, l: pytest.fail("must come from the disk cache"))
    assert voice2.prerender_acknowledgements(languages=(EN, SN)) == 8
    for _ in range(6):
        assert voice2.acknowledge(SN)  # a Shona speaker hears "Mirai zvishoma", not "One moment"
        voice2._ack_thread.join()
    assert set(played) <= set(ACKNOWLEDGEMENTS[SN])
    assert all(a != b for a, b in zip(played, played[1:]))  # never the same phrase twice in a row


def test_acknowledgements_from_another_voice_are_ignored(tmp_path) -> None:
    os.makedirs(vio.ACK_DIR, exist_ok=True)
    phrase = ACKNOWLEDGEMENTS[EN][0]
    old = VoiceIO(None)._ack_path(EN, phrase, ".mp3", "caimex")
    open(old, "wb").write(b"CAIMEX")
    voice = VoiceIO(None, player=lambda a, s: None, kokoro_synth=lambda t, l: b"KOKORO")
    voice.prerender_acknowledgements()
    assert (b"CAIMEX", ".mp3") not in voice._ack_cache[EN]


@pytest.mark.usefixtures("per_language_voice")
def test_per_language_acknowledgements_when_universal_voice_is_off(tmp_path) -> None:
    synth = lambda t, l: t.encode()  # noqa: E731
    netstate.CAIMEX.mark_down("test")
    voice = VoiceIO(None, player=lambda a, s: None, kokoro_synth=synth, offline_tts_synth=synth)
    assert voice.prerender_acknowledgements() == len(ACKNOWLEDGEMENTS[EN]) + len(ACKNOWLEDGEMENTS[SN])


def test_each_language_gets_a_voice_that_speaks_it() -> None:
    """Shona read by the English voice sounded like English letters: Shona text goes to the
    Shona speaking model, English to Kokoro."""
    calls: list = []
    client = MagicMock()
    client.audio.speech.create.return_value.read.return_value = b"SHONA-AUDIO"
    voice = VoiceIO(client, player=lambda a, s: None, kokoro_synth=lambda t, l: calls.append(l) or b"K",
                    offline_tts_synth=lambda t, l: pytest.fail("CAIMEx answered first"),
                    tts_native_model="languages-lab-tts-large-1.3")
    voice.speak("I opened Gmail.", EN)
    assert calls == ["en"] and voice.last_tts_source == "kokoro"
    for mode in (SN, ND):
        voice.speak("Ndavhura Gmail.", mode)
        assert voice.last_tts_source == "caimex"
    models = [c.kwargs["model"] for c in client.audio.speech.create.call_args_list]
    assert models == ["languages-lab-tts-large-1.3"] * 2 and calls == ["en"]


def test_shona_never_bridges_with_the_english_windows_voice() -> None:
    """While the Shona model loads, Shona waits for it rather than the Windows voice mangling it."""
    netstate.CAIMEX.mark_down("test")
    sapi: list = []
    voice = VoiceIO(None, player=lambda a, s: None, sapi_synth=lambda t, l: sapi.append(l) or b"S",
                    offline_tts_synth=lambda t, l: b"MMS")
    voice.speak("Mirai zvishoma.", SN)
    assert sapi == [] and voice.last_tts_source == "offline"


def test_startup_waits_for_kokoro_instead_of_switching_voices(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.speech.offline import local_voices as se

    state = {"loaded": False}
    waits: list = []

    def wait(timeout: float) -> bool:
        waits.append(timeout)
        state["loaded"] = True
        return True

    monkeypatch.setattr(se, "kokoro_available", lambda: True)
    monkeypatch.setattr(se, "kokoro_is_loaded", lambda: state["loaded"])
    monkeypatch.setattr(se, "kokoro_wait", wait)
    monkeypatch.setattr(se, "kokoro_synth", lambda t, l="en": b"KOKORO")
    played: list = []
    voice = VoiceIO(None, player=lambda a, s: played.append(a), sapi_synth=lambda t, l: pytest.fail("no bridge voice"))
    voice.speak("Inzwi is ready.", EN)
    assert waits == [__import__("src.speech.offline.engines", fromlist=["x"]).KOKORO_WAIT_S] and played == [b"KOKORO"]


def test_kokoro_missing_falls_back_to_another_voice() -> None:
    netstate.CAIMEX.mark_down("test")
    played: list = []
    voice = VoiceIO(None, player=lambda a, s: played.append(a), offline_tts_synth=lambda t, l: b"MMS")
    voice.speak("Hello.", SN)  # INZWI_KOKORO=0 in tests: not installed
    assert played == [b"MMS"] and voice.last_tts_source == "offline"


def test_robotic_bridge_voice_is_never_used_for_acknowledgements() -> None:
    netstate.CAIMEX.mark_down("test")
    voice = VoiceIO(None, player=lambda a, s: None, offline_tts_synth=lambda t, l: None,
                    sapi_synth=lambda t, l: b"SAPI")
    assert voice.prerender_acknowledgements((EN,)) == 0 and voice.acknowledge(EN) is False


def test_reply_waits_for_the_acknowledgement_and_barge_in_cuts_it() -> None:
    order: list = []
    release = threading.Event()

    def play(audio: bytes, suffix: str) -> None:
        if audio == b"ACK":
            release.wait(2)
        order.append(audio)

    voice = VoiceIO(None, player=play, kokoro_synth=lambda t, l: b"REPLY")
    voice._ack_cache[EN] = [(b"ACK", ".wav")]
    t0 = time.monotonic()
    assert voice.acknowledge(EN)
    assert time.monotonic() - t0 < 0.2  # non-blocking
    threading.Timer(0.2, release.set).start()
    voice.speak("Here you go.", EN)
    assert order == [b"ACK", b"REPLY"]

    voice.player = lambda a, s, stop_event=None: stop_event.wait(2)
    voice.player.interruptible = True  # type: ignore[attr-defined]
    voice.acknowledge(EN)
    voice.stop_speaking()
    voice._ack_thread.join(1)
    assert not voice._ack_thread.is_alive()
