# brain

Deciding what to do: the talker, the notepad, the offline brain (commands, quick intents) and the online brain (the tool-calling agent and its loop).

| File | Public API |
|---|---|
| `Talker.kt` | One queue for everything Inzwi says, with "still working" lines in the user's language |
| `Notepad.kt` | Session tasks: `add`, `done`, `failed`, `spokenSummary`, `matchCommand` |
| `offline/Commands.kt` | `Commands.match(text, language, aiDown, numbersShowing, appExists)`, `Commands.run(cmd, ctx)` |
| `offline/Intents.kt` | Language switches and the most used apps |
| `online/ToolAgent.kt` | Native tool calling on the chat model; info tools run at once, one device action per step |
| `online/AgentLoop.kt` | Plan, act, observe, verify, speak; stops at the Safety Lock; `chooseTier` |

**Tests:** `BrainTest`.

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.

## Account desk

`AccountDesk` makes the account, checks a pasted key, reads the balance, and runs a top-up, including
the voice dialogue ("top up" -> how much -> confirm -> PIN on the EcoCash prompt).
