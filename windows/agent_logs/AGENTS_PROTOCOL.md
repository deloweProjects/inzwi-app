# Inzwi Multi-Agent Protocol

Two agents build Inzwi **concurrently**, each on its own branch cut from `main`:

| Agent | Branch | Scope |
|---|---|---|
| **Cloud Agent** | `feat/cloud-brain` | AI brain & voice: CAIMEx client, 2-model router, prompts, STT/TTS |
| **Local Agent** | `feat/local-windows` | Windows side: UI Automation reader, executor + Safety Lock, HUD |

The source of truth for product and technical requirements is `INZWI_AGENT_SPEC.md`.

## 1. Strict file ownership

**Cloud Agent (`feat/cloud-brain`) may ONLY edit:**
- `src/prompts.py`
- `src/caimex_client.py`
- `src/voice_io.py`
- `tests/test_brain_voice.py`
- `agent_logs/TASKS.md` and `agent_logs/CHANGELOG.md`

**Local Agent (`feat/local-windows`) may ONLY edit:**
- `src/screen_reader.py`
- `src/executor.py`
- `src/hud.py`
- `tests/test_os_automation.py`
- `tests/test_hud.py`
- `agent_logs/TASKS.md` and `agent_logs/CHANGELOG.md`

Everything else (`src/contracts.py`, `src/main.py`, `requirements.txt`, `.env.example`, `.gitignore`,
`INZWI_AGENT_SPEC.md`, this file) is changed **only on `main`** during integration.

## 2. `src/contracts.py` is LOCKED

- NEVER edit `src/contracts.py` on a feature branch.
- Import shared types from it; do not redefine them locally.
- Implement the class/method names stubbed in your owned `src/*.py` files (they match the
  `Protocol`s in `contracts.py`). You may add private helpers, but do not rename or remove the public API.
- Need a contract change (new field, new dependency)? Append a `CONTRACT CHANGE REQUEST` entry to
  `CHANGELOG.md` describing the change and why, and work around it until integration.

## 3. Before every push

1. Update `agent_logs/TASKS.md` (tick finished items, add discovered tasks under your section only).
2. Append a timestamped entry to `agent_logs/CHANGELOG.md` (never edit or delete earlier entries):
   ```
   ## YYYY-MM-DD HH:MM CAT — <Cloud Agent|Local Agent> — <branch>
   - What changed
   - Handoff notes / blockers / contract change requests
   ```
3. Run `pytest` and make sure your test files pass (or are explicitly skipped with a reason).
4. Commit with a conventional message (`feat:`, `fix:`, `test:`, `docs:`, `chore:`) and push your branch only.

## 4. Coordination rules

- Do not merge, rebase onto, or push to the other agent's branch or to `main`.
- `TASKS.md` / `CHANGELOG.md` may conflict at merge time: resolve by keeping both sides
  (CHANGELOG is append-only; TASKS takes the union of ticked items).
- Never commit `.env`, API keys, or recorded audio (`*.wav`, `*.mp3`).
- All CAIMEx, mic and UI Automation calls must be wrapped in `try/except` — the demo must never crash.

## 5. Integration (on `main`)

Merge order: `feat/local-windows`, then `feat/cloud-brain`. Then wire `src/main.py`,
apply any approved contract changes, and run the 60-second golden-path demo (spec §12).
