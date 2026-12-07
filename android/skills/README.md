# skills

Whole jobs for one app. They run after the Safety Lock: the app registers them as executor handlers.

| File | Public API |
|---|---|
| `Contacts.kt` | `Contacts.find(spokenName)` |
| `Skills.kt` | `Phone.call / sms`, `Gmail.send` (draft through the share intent, then tap Send), `Executor.registerSkills` |

**Tests:** Needs contacts and Gmail on a real phone.

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.
