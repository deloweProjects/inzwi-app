# Inzwi: Claude instructions

Inzwi has two apps that share one design (the same modules, the same words, the same safety rules):

| Folder | App | Read first |
|---|---|---|
| `windows/` | The Windows app (Python + a C# window) | [`windows/CLAUDE.md`](windows/CLAUDE.md), [`windows/docs/MODULES.md`](windows/docs/MODULES.md) |
| `android/` | The Android app (Kotlin, one Gradle module per Inzwi module) | [`android/CLAUDE.md`](android/CLAUDE.md), [`android/docs/MODULES.md`](android/docs/MODULES.md) |
| `server/` | The Inzwi account server (accounts, EcoCash top-ups, metered CAIMEx proxy; Python) | [`server/CLAUDE.md`](server/CLAUDE.md), [`server/README.md`](server/README.md) |

**For every request:** decide which app(s) it is for, read that app's `docs/MODULES.md`, assign the
request to modules, tell the user the assignment, then work module by module inside those folders
only. A change to shared behaviour (words in `language`, Safety Lock rules in `safety`, turn rules in
`conversation`) should land in both apps, or say clearly which one is behind.

- Windows tests: `cd windows; .venv\Scripts\python -m pytest tests -q`
- Server tests: `cd server; .venv\Scripts\python -m pytest tests -q`
- Android tests: `cd android; .\gradlew.bat test` (module boundaries are enforced by the Gradle
  dependencies themselves, plus `ArchitectureTest` in `:app`).
- Inzwi is for blind users: every feature must work by voice alone. Spoken replies are short,
  human, and end with what the user can do next.
