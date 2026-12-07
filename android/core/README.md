# core

Foundations every module shares. Imports nothing.

| File | Public API |
|---|---|
| `Contracts.kt` | LanguageMode, ModelTier, RiskLevel, Actions, Limits, UIElement, ScreenSnapshot, ActionPlan, HudState, ExecutionResult; the Reader / Actor / Speaker / Display interfaces |
| `NetState.kt` | Online / offline state: `aiDown`, `reason` (no network, unreachable, no credit), `listen`, `markDown`, `markUp`, `networkChanged` |
| `Settings.kt` | `KeyValueStore` (the app backs it with SharedPreferences), `MemoryStore` for tests, `InzwiSettings` (API key, base URL, language, English replies, follow-up, background tasks, access mode) |
| `Prompts.kt` | The online brain's system prompt, tier rules, translation and vision prompts, `screenBlock(snapshot)` |
| `Text.kt` | `similarity` (same number as Python's difflib ratio), `squash` |
| `Log.kt` | `Log.i/w/e`; the app points `Log.sink` at android.util.Log |

**Tests:** None of its own (covered by every other module's tests). Changing core affects everyone: update every user in the same change and title the PR `core: ...`.

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.
