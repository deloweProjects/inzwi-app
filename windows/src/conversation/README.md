# conversation: how a spoken turn flows

The rules of talking with Inzwi, as pure logic the app layer calls. `main.py` keeps the wiring
(threads, the mic, the HUD); the decisions live here and are tested without any hardware.
May import: **core**. Used by: the app layer (`main.py`) and `scripts/echo_check.py`.

| File | What it decides |
|---|---|
| `replies.py` | `is_confirmation(text)` / `is_decline(text)`: "yes", "go ahead", "hongu", "yebo" / "not now", "kwete"... |
| `hands_free.py` | Hands-free answers after a question. `HandsFree`: `should_listen(spoken, enabled, can_listen)`, `is_answer(wav)`, `ended(heard, spoken, is_command=None)` -> "nothing heard" / "echo" / "stray word" / None, `reset()`. `is_echo(heard, spoken)`, `is_stray_word(heard, is_command)` (a lone word that is not yes / no, a number or a known command), `wav_seconds(wav)`, and the settings `FOLLOW_UP_ENABLED` (`INZWI_FOLLOW_UP`), `FOLLOW_UP_LIMIT`, `FOLLOW_UP_SECONDS`, `FOLLOW_UP_SETTLE_S`, `MIN_ANSWER_SECONDS`, `ECHO_SIMILARITY`. |
| `turns.py` | `task_verified(outcome)`: did the agent really finish? `TurnTimer`: per-turn latency line (`[latency] stt 0.92s · brain 1.10s ...`). |

**Still in `main.py`, to move here when someone touches it:** barge-in (interrupting Inzwi
mid-sentence), the "Shall I do it now?" offer, and task settling. Move one piece at a time with
its tests.

**Tests:** `tests/test_conversation.py` (wiring stays in `test_main.py`, `test_companion.py`,
`test_talker_notepad.py`).
