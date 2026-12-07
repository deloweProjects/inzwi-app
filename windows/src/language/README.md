# language: Inzwi's words in English, Shona and Ndebele

Every user-facing sentence and command word of the offline brain, as plain data, so a native
speaker can review and fix Shona and Ndebele **in one folder without reading any code**.
Data only. May import: **core**. Used by: brain (and any module allowed to, for new tables).

| File | What's in it |
|---|---|
| `offline_commands.py` | `PHRASES` (every offline reply: help, time, battery, folders, windows...), `WEEKDAYS`, `MONTHS`, and the command words people say offline: `SN_FIXED` / `SN_SLOTS` (Shona), `ND_FIXED` / `ND_SLOTS` (Ndebele). Also the access-mode replies (`profile_*`, `hands_on_ask`) and the Shona / Ndebele words for switching mode (`mode_*`, `show_numbers`). |
| `access_phrases.py` | Shona / Ndebele for every `Phrase` id built by the access layer (`control/offline/access/navigator.py`), the executor and the offline eyes (`sight`). `render(text, language)` gives the translation, or None for English, a plain str, or when any part has no row (never half-translated). `main._localize` calls it before the online translator, so these replies work offline. A first draft for native-speaker review; `tests/test_access_phrases.py` fails if a new id has no row. |
| `quick_intents.py` | "I've opened..." (`OPENING`), "What would you like to do?" per app (`WHAT_NEXT`), and the Gmail replies (`OPEN_FAILED`, `NO_MAIL`, `SIGN_IN`, `UNREAD_COUNT`). |
| `model_commands.py` | Words for choosing AI models by voice ("use OpenAI for seeing", "let CAIMEx choose"). English only so far. |
| `setup_phrases.py` | The words of the spoken first-run setup, the Inzwi account and top-ups (`PHRASES`, `say()`; same keys as Android's `SetupPhrases.kt`), and the words people answer with: `credit_command` ("top up", "my balance", "set up Inzwi"), `language_choice`, `credit_choice` (account / key / later), `is_not_now`, `is_stop_word`. Every setup question ends with "?", so Inzwi keeps the mic open for the answer. Shona and Ndebele are a first draft. |
| `waiting.py` | `STILL_WORKING`: what Inzwi says while a long task runs ("Still working on it.", "Ndichiri kuzviita."), per language, and `still_working(language, turn, task)`. The brain's talker speaks them in the user's language. Shona and Ndebele lines are a first draft for native review. |
| `interpreter.py` | The interpreter (code, not data): `detect(text, picked)` finds the language actually spoken (offline, instant; it also knows every word of the Shona / Ndebele command tables, so "inguva yei" is Shona even with English picked); `Interpreter.to_brain` gives the brain English (English passes through with no translation call); `Interpreter.to_user` puts the reply back in the language the user spoke. The translate function is injected by `main.py`. |

Shared replies used by speech and the HUD as well (Safety Lock wording, "I didn't catch that",
offline notices) stay in `core/prompts.py`, because core may not import other modules.

## For reviewers

- Change the words freely. Keep the **keys** (`"help"`, `"time"`...), the **{placeholders}**
  (`{label}`, `{n}`...) and the shapes (a list stays a list).
- `SN_FIXED` lists phrases people might say for one command; add more ways of saying it.
- `*_SLOTS` are verbs that come before a name ("vhura chrome"): add verbs, keep them short.
- Run `python -m pytest tests/test_offline_commands.py tests/test_voice_intents.py` after a change.

**Tests:** the brain's `test_offline_commands.py` and `test_voice_intents.py` cover these tables.
