# screen

Reads what is on screen through Android's accessibility tree. Never taps anything.

| File | Public API |
|---|---|
| `ScreenReader.kt` | `ScreenReader(root, appLabel, ownPackage)`: `capture()`, `focused()`, `nodeFor(id)`, `elementFor(id)`, `focusedNode()`, `headings()`, `available`. Private fields are redacted through `safety` |
| `Describe.kt` | `Describe.screen / element / find(snap, spokenName) / buttons` |

**Tests:** `DescribeTest`.

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.
