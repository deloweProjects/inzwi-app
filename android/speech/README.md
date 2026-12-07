# speech

Hearing and talking. Each language goes to a voice that speaks it: never an English voice reading Shona.

| File | Public API |
|---|---|
| `Voice.kt` | `Voice` (implements core `Speaker`): on-device TextToSpeech for English; the online native voice first for Shona / Ndebele, then an on-device voice for that language, then the English version of the sentence; earcons; audio focus ducking |
| `Ears.kt` | `Ears.listen(language, maxSeconds)`: Android's recognizer for English, the online model first for Shona / Ndebele; `record()` (16 kHz WAV with end-of-speech detection); `Wav` |

**Tests:** `WavTest`. The microphone and voices need a real phone: say so when you report results.

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.
