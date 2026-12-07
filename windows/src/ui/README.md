# ui: the classic HUD (fallback)

Inzwi's window is now `appui` (C#). This Qt HUD is used only when that window isn't built,
or with `INZWI_UI=classic`.

The small always-on-top window (status, transcript, reply, language pill, Safety Lock buttons,
quick launch) and the settings dialog, built with Qt (PySide6). The UI never decides anything:
`main.py` pushes a `HUDState` to `InzwiHUD.update()` and registers callbacks
(`on_text_submit`, `on_push_to_talk`, `on_confirm`, ...). May import: **core**.

| File | What it is |
|---|---|
| `hud.py` | `InzwiHUD`, `SettingsDialog`, and the global Ctrl+Space hotkey. |

**Public API:** `InzwiHUD`.

**AI models section** (settings): who chooses (automatic CAIMEx or your own), a provider and model per job, the offline voice and offline chat, and Save. It draws plain data from `set_models_provider(fn)` and hands changes to `on_models_change(cb)`; `main.py` connects these to `providers.settings_state` / `apply_settings`.

**Tests:** `test_hud.py`.
