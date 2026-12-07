# memory: what Inzwi remembers

May import: **core**. Nothing here talks to the network directly: the conversation summariser is
passed in by the app layer.

| File | What it is |
|---|---|
| `conversation.py` | `ConversationMemory`: recent turns plus a rolling summary; `add`, `context()`, `last_reply`, `clear`. |
| `user_profile.py` | `UserProfile`: facts the user asked Inzwi to remember (`remember`, `forget`, `as_list`), saved to disk. |
| `reminders.py` | `ReminderStore`: open reminders and tasks that survive a restart (`save_open`, `load_open`). |

**Public API:** `ConversationMemory`, `UserProfile`, `ReminderStore`.

**Tests:** `test_memory.py`, plus the memory parts of `test_companion.py`.
