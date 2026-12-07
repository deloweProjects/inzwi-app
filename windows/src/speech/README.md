# speech: hearing and talking

Microphone in, voice out. Speech never decides *what* to do; it hands English text to the
brain and speaks the brain's replies. May import: **core**.

| Path | What it is |
|---|---|
| `voice.py` | `VoiceIO`: mic (push-to-talk, `listen_once` for hands-free answers), `transcribe`, `speak` (streams sentence by sentence), `synthesize`, earcons, chimes, cached acknowledgements and pre-rendered phrases, `stop_speaking` (barge-in). |
| `protocol.py` | The protocol contract: `SpeechProtocol`, `protocol_for(language, online)`, `is_online(voice)`. |
| `online/` | Internet up. One protocol per language (`english.py`, `shona.py`, `ndebele.py`, `auto.py`), CAIMEx and edge-tts engines. Translation lives in `language` (the interpreter). |
| `offline/` | No internet. Protocols per language plus the on-PC models: Whisper STT, Kokoro, MMS-TTS, Windows SAPI. |
| `capture.py` | Audio cleanup before STT: silence trimming, normalising, end-of-speech detection. |
| `screen_readers.py` | Quiets NVDA / Narrator while Inzwi talks, so two voices don't overlap. |

**Public API** (`from src.speech import ...`): `VoiceIO`, `SpeechProtocol`,
`protocol_for`, `is_online`, `local_speech_available`, `edge_voice_for`.

## Which voice speaks

Every text is spoken by a voice for **its own language**. The language comes with the text (the
brain's reply language: the language the user actually spoke, or English with
`INZWI_SPEAK_LANGUAGE=en`).

| Text | Online | Offline |
|---|---|---|
| English | Kokoro (on the PC) → edge-tts → MMS → CAIMEx | Kokoro → MMS → Windows voice |
| Shona | CAIMEx Shona voice → MMS Shona (on the PC) | MMS Shona |
| Ndebele | CAIMEx Shona/Ndebele voice → edge-tts isiZulu | (none: Windows voice as a last resort) |

- **The CAIMEx voice for Shona and Ndebele** is `VoiceIO.tts_native_model`
  (`languages-lab-tts-large-1.3`, made for African languages, ~1.3-2.8 s). `providers` picks it
  (`CAIMEX_TTS_NATIVE_MODEL`, the TTS choice's `native_model` option); `online/engines.speaking_model`
  uses it for Shona / Ndebele text and `tts_model` for English. Without it, `tts_model` speaks both.
- **Never an English voice for Shona while a Shona voice can answer.** Before 2026-12-06 every reply
  went to Kokoro (English): Shona words came out with English sounds. Now a Shona text never uses the
  Windows English voice as a startup bridge; it waits for the Shona model. Only when every Shona
  voice has failed does the Windows voice read it (better than silence).
- **"One moment" (acknowledgements)** are recorded in English, Shona and Ndebele at startup, each by
  its own language's voice, kept on disk in `models/ack/`, and played in the language of the turn.
- `INZWI_UNIVERSAL_VOICE=1` (default) now only means: **English** waits for Kokoro at startup
  instead of bridging with the robotic Windows voice.

**Adding a language:** add `online/<language>.py` and `offline/<language>.py` protocols and
register them in each package's `PROTOCOLS`.

**Models:** speech never chooses a provider itself. `main.py` passes the listening and speaking clients, models and breakers that **providers** picked (`VoiceIO(..., tts_client=, stt_breaker=, tts_breaker=, voice_pick=)`), and calls `VoiceIO.set_connections(...)` when the user changes them. `voice_pick` ("kokoro", "mms", "sapi") moves the user's offline voice to the front of each language's voice list. `tts_native_model` is the speaking model for Shona and Ndebele text.

**Tests:** `test_capture.py`, `test_offline_stt.py`, `test_offline_tts.py`,
`test_speech_engines.py`, `test_speech_protocols.py`, `test_streaming_ack.py`,
`test_stt_race.py`, `test_screen_readers.py`, `test_brain_voice.py`.
