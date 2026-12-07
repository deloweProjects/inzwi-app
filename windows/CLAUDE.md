# Inzwi for Windows: Claude instructions

This is the **Windows** app (`windows/` in the repository). The Android app is in `../android/`
and follows the same modules.

This repository is modular. **For every request, first read [`docs/MODULES.md`](docs/MODULES.md)**,
assign the request to modules, tell the user the assignment, then work module by module inside
those folders only. The full rules for agents are in [`AGENTS.md`](AGENTS.md) and section 4 of
`docs/MODULES.md`.

- Tests: `.venv\Scripts\python -m pytest tests -q` (Windows, PowerShell). Module boundaries:
  `tests/test_architecture.py`.
- Inzwi is for blind users: every feature must work by voice alone. Spoken replies are short,
  human, and end with what the user can do next.
