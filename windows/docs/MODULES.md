# Inzwi modules: how the code is organised and how to work on it

Inzwi is built as **independent modules**. Each module is one folder under `src/`, with one job,
a small public API and a strict list of modules it may use. This lets several people (and AI
agents) work at the same time without stepping on each other: you change **your** module, not
the whole system.

**Read this file before changing anything in this repository.** The rules at the end are not
suggestions: `tests/test_architecture.py` enforces the important ones and fails the build when
they are broken.

---

## 1. The map

```
                 ┌──────────────────────── src/main.py (app layer: wiring only) ────────────────────────┐
                 │   conversation: turn rules (yes/no, hands-free answers, echo, latency)               │
   mic ──► speech ──(text)──► language ──(English)──► brain ──(plans)──► actions ──► the computer                      │
             ▲                          │  │  │              ▲   ▲                                      │
             │                          │  │  └─ control ────┘   └── safety (every action asks it)      │
             └──(reply text)── talker ◄─┘  │    online: MCP > tree > keyboard > apps > vision          │
                                           │    offline: access (Voice Access + NVDA) > system helpers │
                    memory ◄───────────────┤                                                           │
                    sight (eyes) ◄─────────┤   skills (Gmail...) ◄── app     screen (what's on screen) │
                    language (words) ◄─────┘                                                           │
   appui (C# window) shows state                                  core: config, contracts, network, shared phrases
                       providers: which AI model does each job (CAIMEx by default), and the connections
```

| Module | Folder | Job | May import |
|---|---|---|---|
| **core** | `src/core/` | Foundations everyone shares: `.env` loading (`config`), shared types (`contracts`), online/offline state (`netstate`), saved settings, shared phrases and LLM prompt text (`prompts`). | nothing |
| **providers** | `src/providers/` | Which AI model does each job (quick chat, deep thinking, seeing, listening, speaking, translating, web search) and the connection to it. `auto` (default): CAIMEx with one key picks the models. `custom`: a provider and model per task in `providers.json`, online, and an engine per task offline. A bad setting falls back to CAIMEx. Nobody else reads `CAIMEX_*` settings or opens a client. | core |
| **safety** | `src/safety/` | Every rule that protects the user, in one place: the Safety Lock decision (`risk`), private fields (`privacy`), MCP tools that change things (`tools`), the lock's wording (`lock`). Other modules ask it; none keeps its own copy. | core |
| **language** | `src/language/` | Inzwi's words in English, Shona and Ndebele, as data, for native-speaker review (offline replies and command words, quick-intent replies), and the **interpreter** (`interpreter.py`): detects the language actually spoken each turn, passes English straight through, translates Shona / Ndebele to English for the brain and the reply back. | core |
| **speech** | `src/speech/` | Hearing and talking: microphone, speech-to-text, text-to-speech, earcons, quieting other screen readers while Inzwi speaks. Online and offline protocols per language. | core |
| **screen** | `src/screen/` | Reading what is on screen through the Windows accessibility tree (UIA): elements, page text, focus, headings. Never clicks anything. | core, safety |
| **actions** | `src/actions/` | The hands: click/type executor (Safety Lock enforced through `safety`), launching apps and URLs, keys and shortcuts, windows, MCP tool servers, argument validation. | core, screen, safety |
| **control** | `src/control/` | Which hands to use, as ordered channels. `online/`: the agent's control tools, best first (MCP servers, accessibility tree, keyboard, apps and windows, vision last). `offline/access/`: the Voice Access + NVDA hybrid ("show numbers", "click 4", quick navigation, headings, "where am I", announcing windows). `offline/`: device helpers (volume, battery, Wi-Fi, files, windows). | core, screen, actions, safety |
| **skills** | `src/skills/` | Whole jobs for one site or app, one file each (Gmail today). | core, screen, actions, safety |
| **sight** | `src/sight/` | Inzwi's eyes: describe, read text, find, colour, light, from the camera, the screen or a photo. `online/` (the vision model `providers` picks, CAIMEx by default) first, `offline/` (on-device; SightBuddy port) as fallback. The only module that calls a vision model. | core |
| **memory** | `src/memory/` | What Inzwi remembers: the conversation, the user profile, saved reminders. | core |
| **conversation** | `src/conversation/` | The rules of a spoken turn: yes/no answers, hands-free answers after a question, echo detection, task checks, latency. Pure logic `main.py` calls. | core |
| **brain** | `src/brain/` | Deciding what to do: the talking part (`talker`), the session notepad (`notepad`), the offline brain (instant commands, quick intents) and the online brain (the agent, on the models `providers` picks). | core, providers, screen, actions, memory, control, safety, language, sight |
| **appui** | `src/appui/` | Inzwi's window: the HUD (black and white; a launch dot that opens into the panel, minimises to a corner dot; Safety Lock, talk and type) and the App Settings window for a sighted helper, in C# (WPF, .NET 10) under `windows/`; `bridge.py` (`AppUI`) starts it and talks to it over stdin/stdout. | core |
| **ui** | `src/ui/` | The classic Qt HUD: the fallback when the C# window isn't built (`INZWI_UI=classic` forces it). | core |
| *app* | `src/main.py` | Creates every module and connects them (threads, the mic, barge-in). Wiring only. | everything |

**Where does my feature go?** Doing something on the computer: `actions` (the hands). Choosing
how the agent or a voice command controls the computer: `control`. Deciding whether something is
allowed or needs "Confirm": `safety`. A whole job on one site: `skills`. Anything about pictures:
`sight`. New words or translations: `language`. How a turn flows: `conversation`. Adding an AI
provider, or changing which model does a job: `providers`.

Each module folder has a `README.md` with its files, its **public API** and its tests. That
README is the contract other modules code against.

### Where each test file belongs

| Module | Tests |
|---|---|
| core | `test_config.py`, `test_modes.py` |
| providers | `test_providers.py`, `test_providers_credit.py`, `test_providers_account.py` |
| safety | `test_safety.py` |
| speech | `test_capture.py`, `test_offline_stt.py`, `test_offline_tts.py`, `test_speech_engines.py`, `test_speech_protocols.py`, `test_streaming_ack.py`, `test_stt_race.py`, `test_screen_readers.py`, `test_brain_voice.py` |
| screen / actions | `test_os_automation.py`, `test_mcp.py` |
| control | `test_control.py`, `test_access.py` (the offline access layer) |
| skills | `test_gmail.py` |
| sight | `test_sight.py` |
| memory | `test_memory.py` (memory parts of `test_companion.py`) |
| conversation | `test_conversation.py` |
| language | `test_language_interpreter.py`, `test_access_phrases.py`; the word tables are covered by `test_offline_commands.py`, `test_voice_intents.py` |
| brain | `test_agent.py`, `test_tool_agent.py`, `test_offline_commands.py`, `test_offline_mode.py`, `test_voice_intents.py`, `test_talker_notepad.py`, `test_brain_account.py` |
| appui | `test_appui.py` |
| ui | `test_hud.py` |
| app (wiring) | `test_main.py`, `test_companion.py`, `test_latency.py` |
| all | `test_architecture.py` (module boundaries) |

New test files are named after their module: `tests/test_<module>_<topic>.py`.

---

## 2. How a request flows

1. **speech** records and transcribes (on the PC first, CAIMEx when needed). The **language**
   interpreter detects what was actually said: English goes straight to the brain; Shona or
   Ndebele (or a mix) is translated to English, and the reply is translated back.
2. **app** (`main.py`) hands the English text to the **brain**, following the turn rules in
   **conversation**:
   - **control.offline.access** / **brain.offline** first: deterministic commands that work
     offline and instantly ("click Send", "where am I", "what time is it", "is the light on");
   - then the **notepad** writes the task down;
   - then **brain.online** (the CAIMEx agent) plans with the tools **control** gives it (MCP
     servers first, then the accessibility tree, keyboard, apps, vision last) plus **sight**'s
     `see`; **actions** runs them after **safety** has said yes, and the agent observes the
     **screen** after each step.
3. The **talker** (brain) says the result through **speech**: what was done and what's next.
4. **memory** keeps the conversation, the profile and reminders. **appui** shows it all.

Also:
- **Background tasks.** When the user asks something new while the agent is still doing a task,
  the task carries on in the background. The new request is answered at once, and both take turns
  on the screen (`AgentLoop.screen_lock`). The finished task is spoken with its name ("About opening
  Gmail: ..."). "Stop" ends everything.
- **First run and AI credit** (`brain/account_desk.py`). The first time Inzwi starts, it asks the setup
  questions out loud instead of greeting: language, then how to get AI credit (an Inzwi account from
  the user's phone number and an EcoCash / OneMoney top-up, a key a helper pastes in App Settings, or
  later). "Top up", "my balance" and "set up Inzwi" work any time. Same design as Android
  (`android/docs/ACCOUNTS.md`); the account server is `INZWI_ACCOUNT_URL`.
- **Out of credit.** A 402 / quota error is checked against the provider's key endpoint
  (`providers/credit.py`). If the credit is really gone, Inzwi switches to offline mode, says what
  still works, and goes back online by itself once the credit is topped up.
- **Access modes** (`control/offline/access/profiles.py`): quiet, voice access, reader (NVDA),
  hybrid and smart, switched by voice ("let me use the computer", "you take over"). They change
  what Inzwi does unasked and whether the AI drives the computer. The conversation never stops.

---

## 3. Rules for everyone (people and AI agents)

1. **Assign every request to modules first.** Before writing code, decide which module(s) the
   request belongs to, using the table above. Write the assignment down at the top of your plan,
   PR description or reply, for example: `Modules: control (new access commands), brain (wire them in)`.
2. **Work only inside the assigned modules**: their folder under `src/`, their tests, their
   README. If you find you need to change another module, stop and add that module to the
   assignment explicitly. Don't make drive-by edits elsewhere.
3. **Respect the import rules** in the table. A module never imports a module that isn't in
   its "May import" column. `tests/test_architecture.py` checks this, lazy imports inside
   functions included. If a lower module needs something from a higher one, invert it: the
   higher module registers a callback (see `netstate.register_local_speech`), or the app layer
   passes it in.
4. **Use other modules only through their public API**, as listed in their README. Never import a
   name starting with `_` from another module, and never patch another module's internals in
   production code.
5. **No new files directly in `src/`.** Every file lives in a module folder. Only `main.py` (the
   app layer) sits in `src/`. A new module needs a new row in this file, a `README.md`, and an
   entry in `ALLOWED` in `tests/test_architecture.py`, agreed with the maintainers.
6. **`main.py` is wiring, not logic.** New behaviour goes into a module, and `main.py` calls it.
   `main.py` is already large: don't grow it. When you touch a piece of it, move that logic into
   the right module if you can.
7. **`core` changes affect everyone.** Changing `contracts.py`, `config.py`, `netstate.py`,
   `settings.py` or shared phrases in `prompts.py` means updating every user in the same change.
   Say so in the PR title (`core: ...`).
8. **Update the module README** when you change a module's public API, files or behaviour.
9. **Test before you finish:**
   - your module's tests (see the table above);
   - `python -m pytest tests/test_architecture.py` (module boundaries);
   - the full suite `python -m pytest tests -q` before merging.

   Never delete or weaken a test to make it pass. If a test is wrong, fix it and say why.
10. **One module per branch and PR where possible.** Name branches `<module>/<topic>`, for
    example `control/show-numbers` or `speech/shona-tts`. Cross-module work: one PR, every module
    listed in the description.
11. **Accessibility is the product.** Every user-facing change must work by voice alone with no
    screen. Spoken text is short, plain and human, and ends with what the user can do next.
    Anything irreversible goes through the Safety Lock: the rules are in `safety`, `actions` enforces them.

---

## 4. Instructions for AI agents (Claude, Codex, Copilot, ...)

When a user asks for anything in this repository:

1. **Read this file first** (`docs/MODULES.md`), then the `README.md` of every module you might
   touch.
2. **Assign the request to modules.** Split it into parts and map each part to one module. State
   the assignment to the user before you start, for example:
   > Modules: **control** (the new "show numbers" command in `offline/access`), **brain** (route it from offline
   > commands), **app** (no change).
3. **Work module by module.** Finish and test one module's part before moving to the next. Keep
   each change inside its module's folder and tests. If two parts are independent, they can be
   done in parallel by separate agents or sessions, one module each.
4. **Never break the boundaries** to make something work quickly. If you need a dependency the
   table doesn't allow, use an inversion (a callback registered by the higher module, or
   injection from `main.py`) and explain it.
5. **Run the tests** in rule 9, and report honestly what passed, what failed and what you couldn't
   check (for example, real microphone tests).
6. **Update the docs**: the module's README, and this file if you added files, a module or a test
   file.
7. **Leave other people's modules alone.** If the request needs a change in a module you weren't
   asked to touch, say so and ask rather than editing it silently.
