# conversation

The rules of a spoken turn. Pure logic the app layer calls.

| File | Public API |
|---|---|
| `Conversation.kt` | `Replies.isConfirmation / isDecline`, `Echo.isEcho`, `HandsFree` (answer without pressing the button after a question), `TurnTimer`, `taskVerified` |

**Tests:** `ConversationTest`.

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.
