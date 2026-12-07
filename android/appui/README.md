# appui

Inzwi's window: one huge Talk button, what was heard and said, the Safety Lock's Confirm and Cancel, a typing box, and App Settings for a sighted helper. Black and white.

| File | Public API |
|---|---|
| `AppUi.kt` | `AppUi` (implements core `Display`): the callbacks the app sets (`onTalk`, `onText`, `onConfirm`, `onCancel`, `onLanguage`, `onSettingsSaved`, `onStarted`, `serviceRunning`, `openAccessibilitySettings`) |
| `MainActivity.kt` | The launcher screen (declared in this module's manifest); long-press volume up also starts talking |
| `SettingsActivity.kt` | AI key, gateway, language, English replies, hands-free answers, background tasks |
| `Ui.kt` | Shared look |

**Tests:** Needs a phone or an emulator.

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.

## First-run setup

`SetupActivity` walks a new user through language, permissions, screen access and AI credit, one
spoken step per screen; the path itself is plain logic in `SetupFlow` (tested in `SetupFlowTest`).
Settings opens it at the top-up step. The work (accounts, payments) is done by the app layer
through `AppUi` callbacks; appui still only imports core.
