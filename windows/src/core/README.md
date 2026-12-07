# core: shared foundations

Everything here is used by every other module, so **changes here affect everyone** (see rule 7 in
`docs/MODULES.md`). core imports nothing else from `src`.

| File | What it is |
|---|---|
| `config.py` | Loads `.env` once. Import it first in entry points: `from src.core import config`. `PROJECT_ROOT`, `ENV_FILE`. |
| `contracts.py` | Shared types: `LanguageMode`, `ModelTier`, `RiskLevel`, `ActionPlan`, `UIElement`, `ScreenSnapshot`, `HUDState`, `ExecutionResult`, `ACTIONS` (including `hotkey` and `switch_window`), limits, Safety Lock keywords. |
| `netstate.py` | Online/offline state: circuit breakers `CAIMEX`, `EDGE_TTS`; modes `MODES` (FULL / BASIC / MINIMAL); `start_health_ping()`; `register_local_speech(fn)` (speech registers itself). **Out of credit:** `Breaker.mark_no_credit()` keeps offline mode on until `register_credit_check(fn)` (the app passes the brain's credit check) says the key can spend again; a model-list ping can't bring it back, because listing models is free. `prompts.BUDGET_REPLIES` is what the user hears. |
| `settings.py` | `SettingsStore` / `Settings`: saved language and microphone, first-run setup (`setup_done`) and the Inzwi account (`key_source`, `account_url`, `api_key`, `api_base_url`, `phone`, `device_id`). A settings file from before setup existed counts as set up. |
| `phrases.py` | `Phrase(pid, template, **kw)`: a str that reads as the English reply but keeps a phrase id and its values, so modules that can't import `language` (control, sight, actions) can still be spoken in Shona / Ndebele. `Phrase.join(parts)` joins sentences. Plain str values are screen data and are never translated. |
| `prompts.py` | Shared phrase tables in EN / SN / ND (`localized()`), language detection, and the LLM prompt text used by the brain. |

**Public API:** everything above that doesn't start with `_`.

**Tests:** `tests/test_config.py`, `tests/test_modes.py`.
