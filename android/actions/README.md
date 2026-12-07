# actions

The hands: the accessibility service, tapping, typing, scrolling, system keys, opening apps and links. The Safety Lock is enforced here through `safety`.

| File | Public API |
|---|---|
| `InzwiAccessibilityService.kt` | The service (declared in this module's manifest): `rootNode()`, `tap`, `swipe`, `onTalkButton`, `onWindowChanged`, `onFocusChanged`, `onConnected` |
| `Executor.kt` | `Executor` (implements core `Actor`): `execute(plan)` holds risky plans as `pending`; `confirmPending`, `cancelPending`, `click`, `type`, `scroll`, `systemKey`, `editKey`; `handlers` for jobs other modules register (skills); `SYSTEM_KEYS`, `HOTKEYS` |
| `Apps.kt` | `Apps`: `installed`, `resolve(spokenName)`, `launch`, `openUrl`, `openAccessibilitySettings`, `start(intent)`; spoken aliases and settings pages |

**Tests:** Covered through `control` and `brain` tests; tapping needs a real phone.

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.
