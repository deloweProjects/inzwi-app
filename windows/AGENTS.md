# Instructions for AI agents working on Inzwi for Windows

This is the **Windows** app (`windows/` in the repository). The Android app is in `../android/`
and follows the same modules.

Inzwi is built as independent modules (`src/core`, `src/speech`, `src/screen`, `src/actions`,
`src/memory`, `src/control`, `src/brain`, `src/ui`, plus the wiring in `src/main.py`).

**Before doing anything a user asks in this repo:**

1. Read [`docs/MODULES.md`](docs/MODULES.md): the module map, the import rules and the working
   rules. Then read the `README.md` of each module you will touch.
2. Assign the request to modules, and tell the user the assignment before you start
   (`Modules: access, brain`).
3. Work only inside those modules: their folders, their tests, their READMEs. Finish and test one
   module before the next.
4. Never import across modules against the rules. `tests/test_architecture.py` enforces them.
5. Run that module's tests, `tests/test_architecture.py`, and the full suite
   (`python -m pytest tests -q`). Report results honestly.
6. Update the module README (and `docs/MODULES.md` if you add files or tests).

Environment: Windows, Python 3.13 venv in `.venv` (`.venv\Scripts\python -m pytest tests -q`).
Run the app with `python -m src.main`.
