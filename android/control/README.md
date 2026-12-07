# control

Which hands to use, as ordered channels, plus the offline access layer.

| File | Public API |
|---|---|
| `Channels.kt` | `Channel`, `ONLINE_ORDER`, `priorityRules` |
| `online/Tools.kt` | The agent's control tools as JSON schemas (`controlTools`), `plan(name, args)` (tool call -> ActionPlan), `INFO_TOOLS` |
| `offline/Device.kt` | `Device`: battery, volume, mute, connection |
| `offline/access/Grammar.kt` | Voice Access-style words: show numbers, tap N, headings, where am I, system shortcuts |
| `offline/access/Profiles.kt` | Access modes (quiet, voice access, reader, hybrid, smart): `Profiles.match`, `ProfileState` |
| `offline/access/Navigator.kt` | Runs access commands on the screen: numbers, picking, headings, where am I |

**Tests:** `ControlTest`.

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.
