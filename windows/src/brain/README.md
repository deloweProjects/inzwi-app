# brain: deciding what to do

The brain gets the user's words (in English, from `speech`) and decides what happens. It has a
**talking part** and an **acting part** that run side by side. May import: **core**, **screen**,
**actions**, **memory**, **control**, **safety**, **language**, **sight**. Device control (which tools the agent gets, in
what order, and the offline device helpers) comes from **control**; the brain adds its own tools
(email, web search, memory, speak, and `see` from **sight**). Its Shona / Ndebele words live in **language**.

| Path | What it is |
|---|---|
| `talker.py` | The talking part: the one voice the user hears. `Talker.say()` (queue), `speak()` (wait), `cancel()` (barge-in), plus short "still working on it" lines during long waits, in the user's language (the words are in `language/waiting.py`). Reports results like a person ("I've opened Chrome. What would you like to do?"), never a running commentary of steps. |
| `notepad.py` | The session notepad: every task written down and ticked off only when verified. "X, then Y" requests are split into steps; the brain's own checklist (`ActionPlan.tasks`) becomes parts under a task (`sync_checklist`); reminders are saved through `memory.ReminderStore` and come back after a restart. Voice commands: `match_note_command` ("what's on my list", "remind me to ...", "carry on", "clear my list"). |
| `account_desk.py` | AI credit. `AccountDesk`: make an Inzwi account, save a pasted key (only if it works), the balance, and voice top-ups ("top up" -> how much? -> "Shall I send a payment request for $2 through EcoCash to the number ending 4 5 6 7?" -> yes -> the user enters their PIN). Money moves only after that yes and the user's own PIN. `SetupGuide`: the spoken first-run setup (language, then AI credit: account, own key or later; the phone number said digit by digit and read back; a top-up). `apply_saved_key()` makes a saved account token or key win over `.env`. Same design as Android's `AccountDesk.kt`. |
| `offline/commands.py` | Instant, deterministic commands that also work offline (time, battery, volume, apps, folders, files, reading the screen, clicking by name...). Tries the `access` layer first. Remembers the yes/no question its last reply asked ("Shall I read out what's in it?") and answers it. |
| `offline/intents.py` | Quick intents: open Chrome / Gmail / YouTube / WhatsApp / Settings, language switch, "any new mail?". Replies say it's open and ask what's next. |
| `online/client.py` | `CaimexClient`: model routing, JSON plans (`plan`), translation, web search, summaries. On a 402 / quota error it asks `providers.CreditCheck`: out of credit means offline mode (`netstate.CAIMEX.mark_no_credit`) and a reply that says what still works; still able to spend means busy. `can_spend()` for the health check. |
| `online/tool_agent.py` | Native tool-calling mode (MCP tools, parallel lookups). |
| `online/agent_loop.py` | `AgentLoop.run()`: observe -> plan -> act -> verify, up to 12 steps per request. `screen_lock` (set by the app): a task carrying on in the background and a new one take turns on the screen; a run takes it before its first click and keeps it to the end, so answers never wait. No screenshot pre-look in native tool mode (the agent has `see`); in JSON mode the pre-look times out after `INZWI_PRELOOK_TIMEOUT` (7 s). |
| `online/model_health.py` | `ModelHealth`: models the plan refuses (400 "model access tier") are skipped for the session; a 503 "Retry in N s" skips the model for N s. `CaimexClient.health`, used by `_attempts` and the tool agent. |

**Public API:** `Talker`, `SessionNotepad`, `split_tasks`, `match_note_command`,
`offline.commands.match/run`, `offline.intents.match_intent`, `online.client.CaimexClient`,
`online.agent_loop.AgentLoop`.

**Prompt text** lives in `core/prompts.py` (shared with speech). Changes there are core changes.

**Models** come from **providers**: the online brain uses each job's client and model, sends CAIMEx-only request fields only to CAIMEx, and re-reads everything when the user changes models (`refresh_models`). The offline commands include choosing models by voice ("what models are you using", "use OpenAI for seeing", "let CAIMEx choose", "use the Windows voice", "use a local model when offline"). Offline, a local model (if picked) answers free questions instead of the "couldn't reach CAIMEx" reply.

**Tests:** `test_agent.py`, `test_tool_agent.py`, `test_offline_commands.py`,
`test_offline_mode.py`, `test_voice_intents.py`, `test_talker_notepad.py`, `test_brain_account.py`.
