# app

Creates every module and connects them: the Android twin of `windows/src/main.py`. Wiring only.

| File | Public API |
|---|---|
| `Inzwi.kt` | The turn: talk -> Ears -> Interpreter -> Safety Lock answer -> notepad / intents / commands -> AgentLoop -> Interpreter -> Talker -> hands-free |
| `InzwiApplication.kt` | Starts Inzwi once per process |
| `Platform.kt` | `PrefsStore`, `Screenshots` (Android 11+), `watchNetwork` |

**Tests:** `ArchitectureTest` (module boundaries).

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.
