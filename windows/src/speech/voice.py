"""VoiceIO: the speech module's facade. Implements contracts.Voice.

It owns the hardware (microphone with pre-roll, speakers, earcons, chimes, cached
acknowledgements) and routes every speech-to-text / text-to-speech call to the protocol for the
current mode and language (``src.speech.protocol.protocol_for``):

    online  (CAIMEx reachable)  -> src/speech/online/{english,shona,ndebele}.py
    offline (no internet)       -> src/speech/offline/{english,shona,ndebele}.py

The engines themselves live in ``speech/online/engines.py`` and ``speech/offline/engines.py``.

Design for headless testing: every hardware / network touch-point is lazy-imported and
injectable:
  * ``recorder_backend`` – object with ``InputStream`` (defaults to ``sounddevice``)
  * ``player``           – ``callable(audio_bytes, suffix)`` (defaults to pygame playback)
  * ``edge_tts_synth``   – ``callable(text, voice) -> bytes`` (defaults to the edge-tts package)
  * ``offline_tts_synth`` – ``callable(text, lang) -> wav bytes | None`` (defaults to MMS-TTS)
  * ``offline_stt``       – ``callable(wav, lang) -> Transcript | None`` (defaults to Whisper)
  * ``sapi_synth`` / ``kokoro_synth`` – the Windows voice and the Kokoro voice

No method raises; failures are logged and degrade gracefully (``transcribe`` returns ``""``,
``speak`` falls back down the protocol's engine chain, then to silence).
"""

from __future__ import annotations

import collections
import io
import logging
import math
import hashlib
import os
import queue
import random
import re
import struct
import tempfile
import threading
import time
import wave
from typing import Any, Callable

from src.speech import capture

from src.core import prompts
from src.core.contracts import LanguageMode
from src.speech import protocol as _protocol
from src.speech.offline import engines as offline_engines
from src.speech.offline.engines import OFFLINE_SPEECH_LANGS
from src.speech.online import engines as online_engines
from src.speech.online.engines import EDGE_VOICE_EN, EDGE_VOICE_ZU, edge_voice_for  # noqa: F401  (re-export)

log = logging.getLogger("inzwi.voice")

# Said while the agent thinks (plan §3.3): Shona/Ndebele replies take 3.5-6 s longer (translation).
ACKNOWLEDGEMENTS: dict[LanguageMode, list[str]] = {
    LanguageMode.EN: ["One moment.", "Let me check.", "On it.", "Sure, just a second."],
    LanguageMode.SN: ["Mirai zvishoma.", "Regai nditarise.", "Ndiri kuzviita.", "Chimbomirai."],
    LanguageMode.ND: ["Ake ulinde.", "Ake ngikhangele.", "Ngiyakwenza.", "Linda kancane."],
}
ACK_DIR = os.getenv("INZWI_ACK_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                                                  "models", "ack"))
# Every text is spoken by a voice for ITS language (user decision, 2026-12-06): English by Kokoro,
# Shona and Ndebele by CAIMEx's African-language voice, then the on-PC MMS Shona voice. An English
# voice reading Shona words mangles them, so a Shona text never goes to an English voice while a
# Shona one can still answer. UNIVERSAL_VOICE (default on) only means: English waits for Kokoro at
# startup instead of bridging with the robotic Windows voice. INZWI_UNIVERSAL_VOICE=0 turns that off.
UNIVERSAL_VOICE = os.getenv("INZWI_UNIVERSAL_VOICE", "1") != "0"
NATIVE_LANGUAGES = (LanguageMode.SN, LanguageMode.ND)
_END = object()
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[\"'(\[]?[A-Z0-9])")
MIN_CHUNK_CHARS = 25  # merge tiny sentences ("Done.") into the next one: fewer gaps
# The first words wait for the whole first chunk to be synthesised (Kokoro: ~0.7 s per second of
# speech), so a long first sentence is split at its first clause break (, ; : —).
FIRST_CHUNK_MAX = 60
_CLAUSE_RE = re.compile(r"(?<=[,;:])\s+|\s+(?=—)")
# Fixed replies ("Google Chrome is open.") are rendered once at startup and replayed instantly.
PHRASE_CACHE_SOURCES = ("kokoro", "offline", "caimex", "edge-tts")  # never cache the robotic bridge voice


def _split_first_clause(chunk: str) -> list[str]:
    if len(chunk) <= FIRST_CHUNK_MAX:
        return [chunk]
    for m in _CLAUSE_RE.finditer(chunk):
        if MIN_CHUNK_CHARS // 2 <= m.start() <= FIRST_CHUNK_MAX and len(chunk) - m.end() >= MIN_CHUNK_CHARS // 2:
            return [chunk[: m.start()].strip(), chunk[m.end():].strip()]
    return [chunk]


def split_sentences(text: str) -> list[str]:
    """Speakable chunks for streaming: sentences, with very short ones merged forward and a long
    first sentence split at its first clause break (so the first words come out sooner)."""
    text = (text or "").strip()
    if not text:
        return []
    out: list[str] = []
    buf = ""
    for piece in _SENTENCE_RE.split(text):
        buf = f"{buf} {piece}".strip() if buf else piece.strip()
        if len(buf) >= MIN_CHUNK_CHARS:
            out.append(buf)
            buf = ""
    if buf:
        if out and len(buf) < MIN_CHUNK_CHARS // 2:
            out[-1] = f"{out[-1]} {buf}"
        else:
            out.append(buf)
    if out:
        out[:1] = _split_first_clause(out[0])
    return out


Player = Callable[[bytes, str], None]


# --------------------------------------------------------------------------- #
# Pure helpers (no hardware)
# --------------------------------------------------------------------------- #

def pcm16_to_wav(pcm: bytes, sample_rate: int = 16000, channels: int = 1) -> bytes:
    """Wrap raw little-endian int16 PCM in a WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


def make_tone_wav(
    notes: list[tuple[float, float]], sample_rate: int = 22050, volume: float = 0.35
) -> bytes:
    """Synthesize a chime: list of (frequency_hz, seconds); freq 0 = silence. Pure stdlib."""
    frames = bytearray()
    for freq, dur in notes:
        n = int(sample_rate * dur)
        fade = max(1, int(sample_rate * 0.01))
        for i in range(n):
            if freq <= 0:
                sample = 0.0
            else:
                env = min(1.0, i / fade, (n - i) / fade)
                sample = volume * env * math.sin(2 * math.pi * freq * i / sample_rate)
            frames += struct.pack("<h", int(sample * 32767))
    return pcm16_to_wav(bytes(frames), sample_rate)


CHIMES: dict[str, list[tuple[float, float]]] = {
    "startup": [(523.25, 0.12), (659.25, 0.12), (783.99, 0.22)],  # rising C-E-G
    "ok": [(880.0, 0.12)],
    "warning": [(440.0, 0.15), (0, 0.06), (440.0, 0.15), (0, 0.06), (330.0, 0.3)],
}

# Short, quiet, non-blocking earcons (played over / alongside speech).
EARCONS: dict[str, list[tuple[float, float]]] = {
    "listening": [(660.0, 0.05), (990.0, 0.07)],  # quick up-blip: mic is open
    "working": [(523.25, 0.06)],                  # single soft tick: request accepted
    "done": [(783.99, 0.05), (1046.5, 0.08)],     # bright up-blip: finished
    "error": [(392.0, 0.08), (0, 0.03), (261.6, 0.12)],  # low down-blip
}
EARCON_VOLUME = 0.18
EARCON_RATE = 22050  # make_tone_wav default
EARCON_ECHO_S = 0.25  # speaker-to-mic latency and room echo after a cue ends

# Recording devices we never offer in the mic picker (aliases, not real mics).
_DEVICE_SKIP = ("sound mapper", "primary sound capture")


_MIXER_LOCK = threading.Lock()


def _ensure_mixer() -> Any:
    import pygame  # lazy: not available / needed headless

    with _MIXER_LOCK:
        if not pygame.mixer.get_init():
            pygame.mixer.init()
    return pygame


def _default_player(audio: bytes, suffix: str, stop_event: threading.Event | None = None) -> None:
    """Blocking playback via pygame.mixer using a temp file (deleted afterwards).
    Returns early (barge-in) as soon as ``stop_event`` is set."""
    pygame = _ensure_mixer()
    fd, path = tempfile.mkstemp(suffix=suffix, prefix="inzwi_")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(audio)
        pygame.mixer.music.load(path)
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy():
            if stop_event is not None and stop_event.is_set():
                pygame.mixer.music.stop()
                break
            time.sleep(0.02)
        pygame.mixer.music.unload()
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


_default_player.interruptible = True  # type: ignore[attr-defined]


def _default_earcon_player(wav: bytes) -> None:
    """Fire-and-forget: pygame Sound on its own channel, so it never blocks or stops speech."""
    pygame = _ensure_mixer()
    pygame.mixer.Sound(file=io.BytesIO(wav)).play()


# --------------------------------------------------------------------------- #
# VoiceIO
PREROLL_S = 0.5   # audio kept from just before the push-to-talk key goes down
TAIL_S = 0.35     # audio kept after the key comes up
ALWAYS_ON_MIC = os.getenv("INZWI_ALWAYS_ON_MIC", "1") != "0"

def _default_silence_screen_reader() -> None:
    """Quiet NVDA / Narrator while Inzwi talks (src/speech/screen_readers.py). INZWI_SILENCE_SCREEN_READER=0 disables."""
    if os.getenv("INZWI_SILENCE_SCREEN_READER", "1") == "0":
        return
    from src.speech import screen_readers

    screen_readers.silence()


# --------------------------------------------------------------------------- #

class VoiceIO:
    def __init__(
        self,
        openai_client: Any,
        sample_rate: int = 16000,
        *,
        stt_model: str | None = None,
        tts_model: str | None = None,
        tts_voice: str | None = None,
        player: Player | None = None,
        edge_tts_synth: Callable[[str, str], bytes] | None = None,
        offline_tts_synth: Callable[[str, str], bytes | None] | None = None,
        offline_stt: Callable[[bytes, str], Any] | None = None,
        sapi_synth: Callable[[str, str], bytes | None] | None = None,
        kokoro_synth: Callable[[str, str], bytes | None] | None = None,
        recorder_backend: Any | None = None,
        tts_timeout: float = 15.0,
        stt_timeout: float = 20.0,
        earcon_player: Callable[[bytes], None] | None = None,
        input_device: int | str | None = None,
        tts_client: Any | None = None,
        stt_breaker: Any | None = None,
        tts_breaker: Any | None = None,
        voice_pick: str = "",
        tts_native_model: str | None = None,
    ) -> None:
        # Listening and speaking may use different providers (src/providers picks them; main passes
        # them in). Without a separate speaking client, one client does both.
        self.client = openai_client
        self.tts_client = tts_client if tts_client is not None else openai_client
        self.stt_breaker, self.tts_breaker = stt_breaker, tts_breaker  # None = CAIMEx's (core.netstate)
        self.voice_pick = voice_pick  # the user's offline voice: "kokoro", "mms", "sapi" ("" = usual order)
        self.sample_rate = sample_rate
        self.stt_model = stt_model or os.getenv("CAIMEX_STT_MODEL", "whisper-1")
        self.tts_model = tts_model or os.getenv("CAIMEX_TTS_MODEL", "tts-1")
        self.tts_voice = tts_voice or os.getenv("CAIMEX_TTS_VOICE", "alloy")
        # The speaking model for Shona / Ndebele text (providers picks it; None = tts_model).
        self.tts_native_model = tts_native_model
        self.player: Player = player or _default_player
        self.edge_tts_synth = edge_tts_synth or online_engines.default_edge_tts_synth
        self.offline_tts_synth = offline_tts_synth or offline_engines.default_offline_tts_synth
        self.offline_stt = offline_stt or offline_engines.default_offline_stt
        self.sapi_synth = sapi_synth or offline_engines.default_sapi_synth
        self.kokoro_synth = kokoro_synth or offline_engines.default_kokoro_synth
        self.last_stt_source: str | None = None  # "offline" | "caimex" | "offline-unsure" | None
        self._recorder_backend = recorder_backend
        self.tts_timeout = tts_timeout
        self.stt_timeout = stt_timeout
        self.last_tts_source: str | None = None  # "caimex" | "edge-tts" | "offline" | None
        self._frames: list[bytes] = []
        self._stream: Any | None = None       # per-press stream (legacy mode)
        self._mic: Any | None = None          # always-open stream (pre-roll mode)
        self._ring: collections.deque[bytes] = collections.deque()
        self._ring_bytes = 0
        self._recording = False
        self._hold_until = 0.0  # mic audio before this (monotonic) is our own earcon: not speech
        self._drop_held = False  # hands-free turn: also drop held audio while recording
        self._lock = threading.Lock()
        self.earcon_player = earcon_player or _default_earcon_player
        self._earcon_cache: dict[str, bytes] = {}
        self._stop_speaking = threading.Event()
        self._ack_stop = threading.Event()
        self._ack_cache: dict[LanguageMode, list[tuple[bytes, str]]] = {}
        self._ack_last: tuple[bytes, str] | None = None
        self._ack_thread: threading.Thread | None = None
        self._phrase_cache: dict[tuple[LanguageMode, str], tuple[bytes, str, str]] = {}

        self._speak_t0: float | None = None
        self.last_first_audio_s: float | None = None  # speak() call -> first sound (latency log)
        self.speaking = False
        self.input_device: int | None = None
        self.input_device_name: str = "System default"
        if input_device is not None:
            self.set_input_device(input_device)

    # ---------------------------- recording ---------------------------- #
    def set_connections(self, openai_client: Any = None, *, tts_client: Any = None, stt_model: str | None = None,
                        tts_model: str | None = None, tts_voice: str | None = None, stt_breaker: Any = None,
                        tts_breaker: Any = None, voice_pick: str | None = None,
                        tts_native_model: str | None = None) -> None:
        """Switch providers, models or the offline voice while running (after the user changes them)."""
        self.client = openai_client
        self.tts_client = tts_client if tts_client is not None else openai_client
        self.stt_model = stt_model or self.stt_model
        self.tts_model = tts_model or self.tts_model
        self.tts_voice = tts_voice or self.tts_voice
        self.stt_breaker, self.tts_breaker = stt_breaker, tts_breaker
        if tts_native_model != self.tts_native_model:
            self.tts_native_model = tts_native_model
            self._phrase_cache.clear()  # Shona / Ndebele phrases were rendered in the old voice
        if voice_pick is not None and voice_pick != self.voice_pick:
            self.voice_pick = voice_pick
            self._phrase_cache.clear()  # cached phrases were rendered in the old voice

    def _ordered_chain(self, chain: list) -> list:
        """The protocol's voices, with the user's offline pick moved to the front."""
        name = {"kokoro": "kokoro", "mms": "offline"}.get(self.voice_pick)
        if not name:
            return list(chain)
        picked = [e for e in chain if e.name == name]
        return picked + [e for e in chain if e.name != name]

    def _backend(self) -> Any:
        if self._recorder_backend is None:
            import sounddevice  # lazy: needs PortAudio, absent on headless CI

            self._recorder_backend = sounddevice
        return self._recorder_backend

    def _on_audio(self, indata: Any, frames: int, time_info: Any, status: Any) -> None:
        data = indata.tobytes() if hasattr(indata, "tobytes") else bytes(indata)
        with self._lock:
            held = time.monotonic() < self._hold_until
            if self._recording or self._mic is None:
                if not (held and self._drop_held):
                    self._frames.append(data)
                return
            if self.speaking or held:  # never pre-roll Inzwi's own voice coming out of the speakers
                self._ring.clear()
                self._ring_bytes = 0
                return
            self._ring.append(data)
            self._ring_bytes += len(data)
            limit = int(PREROLL_S * self.sample_rate) * 2
            while self._ring and self._ring_bytes - len(self._ring[0]) >= limit:
                self._ring_bytes -= len(self._ring.popleft())

    def _open_stream(self) -> Any:
        stream = self._backend().InputStream(
            samplerate=self.sample_rate, channels=1, dtype="int16", callback=self._on_audio,
            device=self.input_device,
        )
        stream.start()
        return stream

    def open_mic(self) -> bool:
        """Keep the mic stream open (plan §3.1) so push-to-talk can include ~0.5 s of pre-roll and the
        first syllable is never clipped. Called by warm_up(); INZWI_ALWAYS_ON_MIC=0 disables it."""
        if self._mic is not None:
            return True
        try:
            self._mic = self._open_stream()
            log.info("microphone open (pre-roll %.1f s)", PREROLL_S)
            return True
        except Exception as exc:
            log.warning("always-on mic unavailable, using per-press recording: %s", exc)
            self._mic = None
            return False

    def close_mic(self) -> None:
        mic, self._mic = self._mic, None
        if mic is not None:
            try:
                mic.stop()
                mic.close()
            except Exception as exc:
                log.debug("mic close failed: %s", exc)
        with self._lock:
            self._ring.clear()
            self._ring_bytes = 0

    def start_recording(self, skip_preroll: bool = False) -> None:
        """Begin capturing mic audio (called on Ctrl+Space / PTT press). ``skip_preroll`` for
        hands-free turns: the last 0.5 s is Inzwi's own cue, not the user."""
        if self._mic is not None:
            with self._lock:
                self._frames = [] if skip_preroll else list(self._ring)  # pre-roll: the first syllable
                self._ring.clear()
                self._ring_bytes = 0
                self._recording = True
            return
        if self._stream is not None:
            return
        with self._lock:
            self._frames = []
            self._recording = True
        try:
            self._stream = self._open_stream()
        except Exception as exc:
            log.warning("Mic recording failed to start: %s", exc)
            self._stream = None

    def stop_recording(self, tail: float = TAIL_S) -> bytes:
        """Stop capturing and return cleaned WAV bytes: silence trimmed, loudness normalised.
        b'' if nothing was said."""
        if self._mic is not None and self._recording and tail > 0:
            time.sleep(tail)  # keep the end of the last word
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as exc:
                log.warning("Mic stop failed: %s", exc)
        with self._lock:
            pcm, self._frames = b"".join(self._frames), []
            self._recording = False
            self._drop_held = False
        if not pcm:
            return b""
        cleaned = capture.clean(pcm, self.sample_rate)
        log.info("[mic] %.2f s captured -> %.2f s of speech", len(pcm) / 2 / self.sample_rate,
                 len(cleaned) / 2 / self.sample_rate)
        return pcm16_to_wav(cleaned, self.sample_rate) if cleaned else b""

    def listen_once(self, max_seconds: float = 5.0, silence_s: float = 0.8,
                    poll: float = 0.05, skip_preroll: bool = True) -> bytes:
        """Hands-free turn (plan §6.4): record until the user has spoken and then paused for
        ``silence_s``, or ``max_seconds`` pass. Cleaned WAV bytes, b'' if nothing was said.
        No pre-roll and no audio while our own earcon is still sounding (it would be
        transcribed as speech and Inzwi would answer itself)."""
        with self._lock:
            self._drop_held = True
        self.start_recording(skip_preroll=skip_preroll)
        deadline = time.monotonic() + max_seconds
        try:
            while time.monotonic() < deadline:
                time.sleep(poll)
                with self._lock:
                    pcm = b"".join(self._frames)
                heard, ended = capture.speech_ended(pcm, self.sample_rate, silence_s)
                if ended:
                    break
        finally:
            wav = self.stop_recording(tail=0)
        return wav

    # ---------------------------- routing ----------------------------- #
    def is_online(self) -> bool:
        """Online speech while CAIMEx (the internet) is reachable, offline speech otherwise."""
        return _protocol.is_online(self)

    def protocol(self, language_mode: LanguageMode | None, online: bool | None = None) -> _protocol.SpeechProtocol:
        """The speech protocol for ``language_mode`` in the current (or given) mode."""
        return _protocol.protocol_for(language_mode, self.is_online() if online is None else online)

    # ------------------------------- STT ------------------------------- #
    def transcribe(self, wav_bytes: bytes, language_mode: LanguageMode | None = None) -> str:
        """Speech -> text via the language's online or offline protocol. '' on failure."""
        self.last_stt_source = None
        if not wav_bytes:
            return ""
        proto = self.protocol(language_mode)
        try:
            return proto.transcribe(self, wav_bytes)
        except Exception as exc:
            log.warning("speech recognition (%s) failed: %s", proto.name, exc)
            return ""

    def can_transcribe_offline(self, language_mode: LanguageMode) -> bool:
        return self.protocol(language_mode, online=False).can_transcribe(self)

    def _caimex_stt(self, wav_bytes: bytes) -> str:
        return online_engines.caimex_stt(self, wav_bytes)

    # ------------------------------- TTS ------------------------------- #
    def synthesize(self, text: str, language_mode: LanguageMode) -> tuple[bytes, str] | None:
        """Return (audio_bytes, file_suffix) from the first engine of the protocol's chain that works.

        The voice is chosen by the text's language: English by Kokoro, Shona / Ndebele by a voice
        that speaks them (see the language's protocol). Engines that are not ready yet (a local
        model still loading at startup) are skipped on the first pass, so speech never waits ~15 s
        for torch: a ready engine speaks instead, or, for English only, the Windows built-in voice
        as a bridge. Only if nothing else works do we wait for the loading engine, and only then
        does the English Windows voice read Shona (better than silence). None if every engine fails."""
        text = (text or "").strip()
        if not text:
            return None
        language = prompts.resolve_reply_language(LanguageMode(language_mode), text)
        cached = self._phrase_cache.get((language, text))
        if cached is not None:
            self.last_tts_source = cached[2]
            return cached[0], cached[1]
        if self.voice_pick == "sapi" and language is LanguageMode.EN:  # the user chose the Windows voice
            result = offline_engines.sapi(self, text, language, any_language=True)
            if result is not None:
                return result
        if UNIVERSAL_VOICE and language is LanguageMode.EN and self.voice_pick in ("", "kokoro"):
            offline_engines.await_kokoro(self)
        deferred = []
        for engine in self._ordered_chain(self.protocol(language).tts_chain(self)):
            if not engine.ready(self, language):
                deferred.append(engine)
                continue
            result = engine.synth(self, text, language)
            if result is not None:
                return result
        sapi_tried = False
        if deferred and language is LanguageMode.EN:  # never an English voice bridging for Shona
            sapi_tried = True
            result = offline_engines.sapi(self, text, language)
            if result is not None:
                return result
        for engine in deferred:
            result = engine.synth(self, text, language)
            if result is not None:
                return result
        if not sapi_tried or language is not LanguageMode.EN:
            # last resort (MINIMAL mode). Shona/Ndebele are spelled phonetically, so the English
            # Windows voice reading them is rough but understandable: better than silence.
            result = offline_engines.sapi(self, text, language, any_language=True)
            if result is not None:
                return result
        self.last_tts_source = None
        return None

    def prerender_phrases(self, phrases: Any) -> int:
        """Render fixed replies once (blocking; run it in the background at startup) so speaking them
        later costs no synthesis at all. ``phrases``: iterable of (text, LanguageMode). Only natural
        voices are kept (never the robotic bridge voice). Returns how many are cached."""
        for text, language_mode in phrases:
            text = (text or "").strip()
            if not text:
                continue
            language = prompts.resolve_reply_language(LanguageMode(language_mode), text)
            if (language, text) in self._phrase_cache:
                continue
            try:
                result = self.synthesize(text, language)
            except Exception as exc:
                log.debug("phrase prerender failed: %s", exc)
                continue
            if result is not None and self.last_tts_source in PHRASE_CACHE_SOURCES:
                self._phrase_cache[(language, text)] = (result[0], result[1], self.last_tts_source)
        return len(self._phrase_cache)

    def _caimex_tts(self, text: str, language: LanguageMode) -> tuple[bytes, str] | None:
        return online_engines.caimex_tts(self, text, language)

    def _edge(self, text: str, language: LanguageMode) -> tuple[bytes, str] | None:
        return online_engines.edge_tts(self, text, language)

    def preload_offline_speech(self) -> bool:
        """Load the on-PC speech models (blocking; run it in a background thread at startup) so the
        first command isn't slowed by ~15 s of torch start-up. False if nothing is installed."""
        loaded = False
        if self.kokoro_synth is offline_engines.default_kokoro_synth:
            try:
                from src.speech.offline import local_voices

                loaded = local_voices.kokoro_preload()  # ~1-2 s, before torch's ~15 s
            except Exception as exc:
                log.debug("Kokoro preload skipped: %s", exc)
        for module_name, default, attr in (("mms_tts", offline_engines.default_offline_tts_synth, "offline_tts_synth"),
                                           ("whisper_stt", offline_engines.default_offline_stt, "offline_stt")):
            if getattr(self, attr) is not default:
                continue
            try:
                if module_name == "mms_tts":
                    from src.speech.offline import mms_tts as mod
                else:
                    from src.speech.offline import whisper_stt as mod  # type: ignore[no-redef]
                if any(mod.is_available(lang) for lang in OFFLINE_SPEECH_LANGS.values()):
                    mod.get_engine().preload()
                    loaded = True
            except Exception as exc:
                log.debug("%s preload skipped: %s", module_name, exc)
        if self.player is _default_player:  # the real app (tests call prerender themselves)
            try:
                log.info("acknowledgements ready: %d", self.prerender_acknowledgements())
            except Exception as exc:
                log.debug("acknowledgement prerender failed: %s", exc)
        return loaded

    preload_offline_tts = preload_offline_speech  # backwards-compatible name

    def speak(self, text: str, language_mode: LanguageMode) -> None:
        """Speak via the protocol's TTS chain (see synthesize). Never raises.
        Long replies stream sentence by sentence: sentence 2 is synthesised while sentence 1 plays,
        so the first words come out after one short synthesis instead of the whole reply's.
        Interrupted immediately by ``stop_speaking()`` (barge-in)."""
        self._stop_speaking.clear()
        stop = self._stop_speaking
        self._speak_t0, self.last_first_audio_s = time.monotonic(), None
        parts = split_sentences(text)
        try:
            if len(parts) <= 1:
                result = self.synthesize(text, language_mode)
                self._wait_for_acknowledgement()
                if result is None or stop.is_set():
                    return
                self._play(result)
                return
            chunks: queue.Queue = queue.Queue(maxsize=2)

            def produce() -> None:
                try:
                    for part in parts:
                        if stop.is_set():
                            break
                        chunks.put(self.synthesize(part, language_mode))
                finally:
                    chunks.put(_END)

            threading.Thread(target=produce, name="inzwi-tts-stream", daemon=True).start()
            self._wait_for_acknowledgement()
            while True:
                result = chunks.get()
                if result is _END or stop.is_set():
                    break
                if result is not None:
                    self._play(result)
            while not chunks.empty():  # unblock the producer after a barge-in
                chunks.get_nowait()
        except Exception as exc:
            log.warning("speak() failed: %s", exc)
        finally:
            self.speaking = False

    def _play(self, result: tuple[bytes, str], stop: threading.Event | None = None) -> None:
        if self._speak_t0 is not None:
            self.last_first_audio_s, self._speak_t0 = time.monotonic() - self._speak_t0, None
        self.speaking = True
        self._quiet_screen_reader()
        if getattr(self.player, "interruptible", False):
            self.player(*result, stop_event=stop or self._stop_speaking)  # type: ignore[call-arg]
        else:
            self.player(*result)

    # ------------------------- acknowledgements ------------------------- #
    def acknowledge(self, language_mode: LanguageMode) -> bool:
        """Say a short "one moment" right away (non-blocking) while the agent thinks. Uses only
        pre-rendered phrases (prerender_acknowledgements), never a network call on the hot path,
        and varies the phrase. False if none is cached for this language yet."""
        language = prompts.resolve_reply_language(LanguageMode(language_mode))
        cached = self._ack_cache.get(language) or []
        if not cached:
            return False
        options = [c for c in cached if c is not self._ack_last] or cached
        clip = random.choice(options)
        self._ack_last = clip
        self._ack_stop.clear()

        def run() -> None:
            try:
                self.speaking = True
                self._quiet_screen_reader()
                if getattr(self.player, "interruptible", False):
                    self.player(*clip, stop_event=self._ack_stop)  # type: ignore[call-arg]
                else:
                    self.player(*clip)
            except Exception as exc:
                log.debug("acknowledgement failed: %s", exc)
            finally:
                self.speaking = False

        self._ack_thread = threading.Thread(target=run, name="inzwi-ack", daemon=True)
        self._ack_thread.start()
        return True

    def _quiet_screen_reader(self) -> None:
        try:
            _default_silence_screen_reader()
        except Exception as exc:
            log.debug("screen reader silence failed: %s", exc)

    def _wait_for_acknowledgement(self, timeout: float = 4.0) -> None:
        th = self._ack_thread
        if th is not None and th.is_alive() and th is not threading.current_thread():
            th.join(timeout)

    def prerender_acknowledgements(self, languages: tuple[LanguageMode, ...] | None = None) -> int:
        """Render the acknowledgement phrases once (blocking; run it in the background at startup).
        Kept on disk (models/ack/, tagged with the voice that made them) so they are there offline
        too. Each language in its own voice: English by Kokoro (only Kokoro with UNIVERSAL_VOICE),
        Shona / Ndebele by a voice that speaks them (CAIMEx, MMS, edge-tts), never the Windows
        English voice. Returns how many are ready."""
        if languages is None:
            languages = (LanguageMode.EN, LanguageMode.SN, LanguageMode.ND)
        ready = 0
        for language in languages:
            english_kokoro = UNIVERSAL_VOICE and language is LanguageMode.EN
            sources = ("kokoro",) if english_kokoro else ("kokoro", "offline", "caimex", "edge-tts")
            clips: list[tuple[bytes, str]] = []
            for phrase in ACKNOWLEDGEMENTS.get(language, []):
                clip = self._ack_from_disk(language, phrase, sources)
                if clip is None:
                    if english_kokoro:
                        offline_engines.await_kokoro(self)
                        result = offline_engines.kokoro(self, phrase, LanguageMode.EN)
                    else:
                        result = self.synthesize(phrase, language)
                    source = self.last_tts_source
                    if result is None or source not in sources:
                        continue  # a different (or the robotic bridge) voice is worse than silence here
                    clip = result
                    self._ack_to_disk(language, phrase, clip, source)
                clips.append(clip)
            if clips:
                self._ack_cache[language] = clips
                ready += len(clips)
        return ready

    @staticmethod
    def _ack_path(language: LanguageMode, phrase: str, suffix: str, source: str) -> str:
        digest = hashlib.sha1(phrase.encode("utf-8")).hexdigest()[:10]
        return os.path.join(ACK_DIR, f"{language.value}-{source}-{digest}{suffix}")

    def _ack_from_disk(self, language: LanguageMode, phrase: str,
                       sources: tuple[str, ...]) -> tuple[bytes, str] | None:
        if not ACK_DIR:
            return None
        for source in sources:
            for suffix in (".wav", ".mp3"):
                path = self._ack_path(language, phrase, suffix, source)
                if os.path.exists(path):
                    with open(path, "rb") as fh:
                        return fh.read(), suffix
        return None

    def _ack_to_disk(self, language: LanguageMode, phrase: str, clip: tuple[bytes, str], source: str) -> None:
        if not ACK_DIR:
            return
        try:
            os.makedirs(ACK_DIR, exist_ok=True)
            with open(self._ack_path(language, phrase, clip[1], source), "wb") as fh:
                fh.write(clip[0])
        except OSError as exc:
            log.debug("acknowledgement cache write failed: %s", exc)

    def stop_speaking(self) -> None:
        """Barge-in: cut off current / pending speech right now (safe from any thread)."""
        self._stop_speaking.set()
        self._ack_stop.set()
        try:
            import sys

            pygame = sys.modules.get("pygame")
            if pygame is not None and pygame.mixer.get_init():
                pygame.mixer.music.stop()
        except Exception:
            pass

    # ----------------------------- earcons ----------------------------- #
    def warm_up(self) -> None:
        """Init the audio mixer and pre-render earcons at startup, so the first
        'listening' cue is instant (mixer init alone takes ~1 s on Windows)."""
        try:
            for kind in EARCONS:
                self._earcon_cache[kind] = make_tone_wav(EARCONS[kind], volume=EARCON_VOLUME)
            if self.earcon_player is _default_earcon_player:
                _ensure_mixer()
        except Exception as exc:
            log.debug("audio warm-up failed: %s", exc)
        if ALWAYS_ON_MIC:
            self.open_mic()

    def earcon(self, kind: str) -> None:
        """Short non-blocking cue: 'listening' | 'working' | 'done' | 'error'. Never raises."""
        try:
            if kind not in self._earcon_cache:
                self._earcon_cache[kind] = make_tone_wav(
                    EARCONS.get(kind, EARCONS["working"]), volume=EARCON_VOLUME
                )
            wav = self._earcon_cache[kind]
            seconds = max(0, len(wav) - 44) / 2 / EARCON_RATE
            with self._lock:  # the mic hears the cue: keep it out of pre-roll / hands-free audio
                self._hold_until = max(self._hold_until, time.monotonic() + seconds + EARCON_ECHO_S)
            self.earcon_player(wav)
        except Exception as exc:
            log.debug("earcon(%s) failed: %s", kind, exc)

    # --------------------------- mic devices --------------------------- #
    def list_input_devices(self) -> list[dict[str, Any]]:
        """Live recording devices as [{"index", "name"}] (one entry per physical mic).

        Uses the host API of the default input (MME on most PCs, which resamples to 16 kHz),
        and fills in full names from the other host APIs (MME truncates names to 31 chars)."""
        try:
            sd = self._backend()
            devices = list(sd.query_devices())
            try:
                hostapi = sd.query_devices(kind="input")["hostapi"]
            except Exception:
                hostapi = 0
        except Exception as exc:
            log.warning("listing input devices failed: %s", exc)
            return []
        long_names = [" ".join(str(d.get("name", "")).split()) for d in devices
                      if d.get("max_input_channels", 0) > 0]
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for idx, dev in enumerate(devices):
            name = str(dev.get("name", "")).strip()
            if dev.get("max_input_channels", 0) <= 0 or dev.get("hostapi") != hostapi:
                continue
            if not name or any(skip in name.lower() for skip in _DEVICE_SKIP):
                continue
            full = next((n for n in long_names if len(n) > len(name) and n.startswith(name)), name)
            full = " ".join(full.split())
            if full in seen:
                continue
            seen.add(full)
            out.append({"index": idx, "name": full})
        return out

    def set_input_device(self, device: int | str | None) -> bool:
        """Switch the mic now (no restart). ``device``: index, (partial) name, or None = default.
        If currently recording, the stream restarts on the new device. Returns False if the
        device can't record (the previous choice is kept)."""
        if device is None or device == "" or device == "System default":
            index, name = None, "System default"
        else:
            devices = self.list_input_devices()
            match = None
            if isinstance(device, int) or (isinstance(device, str) and device.isdigit()):
                match = next((d for d in devices if d["index"] == int(device)), None)
            else:
                wanted = str(device).lower()
                match = next((d for d in devices if d["name"].lower() == wanted), None) or next(
                    (d for d in devices if wanted in d["name"].lower()), None)
            if match is None:
                log.warning("input device %r not found", device)
                return False
            index, name = match["index"], match["name"]
        try:
            check = getattr(self._backend(), "check_input_settings", None)
            if check is not None:
                check(device=index, samplerate=self.sample_rate, channels=1, dtype="int16")
        except Exception as exc:
            log.warning("input device %r unusable: %s", name, exc)
            return False
        was_recording = self._stream is not None
        if was_recording:
            self.stop_recording()
        had_mic = self._mic is not None
        if had_mic:
            self.close_mic()
        self.input_device, self.input_device_name = index, name
        log.info("microphone -> %s", name)
        if had_mic:
            self.open_mic()
        if was_recording:
            self.start_recording()
        return True

    # ------------------------------ chimes ----------------------------- #
    def chime_bytes(self, kind: str) -> bytes:
        return make_tone_wav(CHIMES.get(kind, CHIMES["ok"]))

    def play_chime(self, kind: str) -> None:
        """kind: 'startup' | 'warning' | 'ok'."""
        try:
            self.player(self.chime_bytes(kind), ".wav")
        except Exception as exc:
            log.warning("play_chime(%s) failed: %s", kind, exc)
