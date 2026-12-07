# sight

Inzwi's eyes: describe, read, find, colour, light, from the camera or the screen. The vision model is injected (`providers.vision`).

| File | Public API |
|---|---|
| `Camera.kt` | `Camera.takePhoto()`: one photo from the back camera with Camera2, no preview |
| `Sight.kt` | `Sight.look(task, source, question)`, `Offline.light / colour / colourName` |

**Tests:** `SightTest`.

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.
