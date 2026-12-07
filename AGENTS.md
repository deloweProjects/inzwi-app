# Instructions for AI agents working in this repository

Inzwi ships as two apps built from the same modules:

- `windows/`: the Windows app. Rules: [`windows/AGENTS.md`](windows/AGENTS.md) and
  [`windows/docs/MODULES.md`](windows/docs/MODULES.md).
- `android/`: the Android app. Rules: [`android/AGENTS.md`](android/AGENTS.md) and
  [`android/docs/MODULES.md`](android/docs/MODULES.md).
- `presentation/`: slides and script, not code.

Before doing anything: pick the app, read its `docs/MODULES.md`, assign the request to modules and
tell the user (`Modules (android): speech, brain`), work only inside those modules, run that app's
tests, and report the results honestly.
