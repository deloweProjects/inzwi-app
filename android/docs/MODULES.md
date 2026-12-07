# Inzwi for Android: modules and how to work on them

Inzwi for Android is the Windows app (`../windows/`) rebuilt for a phone, with **the same modules**:
same names, same jobs, same import rules. Each module is one Gradle module (one folder here), with
one job, a small public API (its `README.md`) and a strict list of modules it may use. That list
**is** the module's `dependencies { }` block, so Gradle refuses to compile a forbidden import, and
`app/src/test/.../ArchitectureTest.kt` keeps the build files equal to the table below.

**Read this file before changing anything in `android/`.**

---

## 1. The map

```
                  ┌──────────────── app (Inzwi.kt: wiring only) ────────────────┐
                  │   conversation: turn rules (yes/no, hands-free, echo)      │
 mic ─► speech ──(text)──► language ──(English)──► brain ──(plans)──► actions ─► the phone
          ▲                         │  │  │            ▲   ▲        (accessibility service)
          └──(reply)── talker ◄─────┘  │  └─ control ──┘   └── safety (every action asks it)
                                       │    tree > system keys > apps > vision
                memory ◄───────────────┤    offline: access layer (show numbers, modes)
                sight (camera) ◄───────┤
                screen (what's on screen) ◄── skills (phone, SMS, Gmail) ◄── app
 appui (big Talk button, Safety Lock)       core: contracts, settings, net state, prompts
                     providers: which AI model does each job (CAIMEx by default)
```

| Module | Folder | Job | May import |
|---|---|---|---|
| **core** | `core/` | Shared types (`Contracts.kt`), settings store, online/offline state, prompt text, logging, text helpers. | nothing |
| **providers** | `providers/` | Which AI model does each job (quick chat, deep thinking, seeing, listening, speaking, translating, web search) and the connection to it. `auto`: CAIMEx with one key. `custom`: a provider and model per task. Out-of-credit detection. The Inzwi account client (sign-up by phone number, balance, EcoCash top-ups; `Account.kt`, design in `docs/ACCOUNTS.md`). | core |
| **safety** | `safety/` | The Safety Lock decision, private fields, the lock's wording. | core |
| **language** | `language/` | Inzwi's words in English, Shona and Ndebele (including setup and top-up lines, `SetupPhrases.kt`), and the interpreter (detects what was spoken, translates to English for the brain and back). | core |
| **speech** | `speech/` | Hearing and talking: Android's recognizer and voices, the online models for Shona and Ndebele, earcons. | core |
| **screen** | `screen/` | Reading the screen through the accessibility tree. Never taps. | core, safety |
| **actions** | `actions/` | The hands: the accessibility service, tap / type / scroll / system keys, opening apps and links. Enforces the Safety Lock. | core, screen, safety |
| **control** | `control/` | Which hands to use (the agent's control tools, best channel first), device helpers (battery, volume, connection), and the offline access layer (show numbers, headings, access modes). | core, screen, actions, safety |
| **skills** | `skills/` | Whole jobs for one app: phone calls, SMS, Gmail. | core, screen, actions, safety |
| **sight** | `sight/` | Inzwi's eyes: camera and screen pictures, described by the vision model (injected); light and colour offline. | core |
| **memory** | `memory/` | The conversation, the user's facts, open tasks. | core |
| **conversation** | `conversation/` | The rules of a spoken turn: yes / no, hands-free answers, echo. Pure logic. | core |
| **brain** | `brain/` | The talker, the notepad, the account desk (account, key, balance, voice top-up dialogue), the offline brain (commands, quick intents) and the online brain (tool-calling agent and its loop). | core, providers, screen, actions, memory, control, safety, language, sight |
| **appui** | `appui/` | The window: first-run setup (language, permissions, screen access, AI credit, top-up), big Talk button, what was heard and said, Safety Lock buttons, typing, App Settings with balance and Top up. | core |
| *app* | `app/` | Creates every module and connects them. Wiring only. | everything |

**Where does my feature go?** Doing something on the phone: `actions`. Choosing how the agent or a
voice command controls the phone: `control`. Allowed or needs "Confirm": `safety`. A whole job in one
app: `skills`. Pictures: `sight`. Words or translations: `language`. How a turn flows:
`conversation`. Another AI provider: `providers`.

### Windows and Android, side by side

| Job | Windows | Android |
|---|---|---|
| Read the screen | UI Automation (`screen/screen_reader.py`) | Accessibility tree (`screen/ScreenReader.kt`) |
| Act | pywinauto, keyboard, MCP servers | Accessibility service actions and gestures, intents |
| Talk button | Ctrl + Space | The accessibility button / shortcut, the big on-screen button, long-press volume up |
| Screen reader beside Inzwi | NVDA | TalkBack (Inzwi ducks audio while it talks, and stays quiet about screens TalkBack already announces) |
| English voice | Kokoro on the PC | Android's on-device voice |
| Shona / Ndebele voice | CAIMEx native voice, then MMS on the PC | CAIMEx native voice, then an on-device voice for that language, then the English sentence |
| Offline brain | Commands, quick intents | The same tables, phone words ("go back", "go home", "notifications") |
| Not ported (yet) | MCP servers, offline Whisper / MMS models, offline OCR and object detection | — |

### Where each test file belongs

| Module | Tests |
|---|---|
| safety | `safety/src/test/.../SafetyTest.kt` |
| language | `LanguageTest.kt` |
| conversation | `ConversationTest.kt` |
| memory | `MemoryTest.kt` |
| providers | `ProvidersTest.kt` |
| screen | `DescribeTest.kt` |
| control | `ControlTest.kt` |
| speech | `WavTest.kt` |
| sight | `SightTest.kt` |
| brain | `BrainTest.kt` |
| all | `app/src/test/.../ArchitectureTest.kt` (module boundaries) |

---

## 2. How a request flows

1. **speech** listens (Android's recognizer for English; CAIMEx first for Shona and Ndebele). The
   **language** interpreter detects what was actually said and translates Shona / Ndebele to English.
2. **app** (`Inzwi.kt`), following the turn rules in **conversation**:
   - an answer to a held Safety Lock ("yes" / "hongu" / "yebo" confirms; anything else cancels);
   - "stop" always works at once;
   - the **notepad** ("what's left?"), quick **intents** (language switch, the most used apps);
   - **brain.offline** commands and **control**'s access layer: instant, work offline;
   - then **brain.online**: the agent plans with **control**'s tools plus its own (see, web search,
     remember, email, call, SMS); **actions** runs each step after **safety** said yes, and the
     agent observes the **screen** after each step.
3. The **talker** says the result in the user's language, by a voice for that language, and ends
   with what the user can do next. If it asked a question, the mic opens by itself (hands-free).
4. **memory** keeps the conversation, the user's facts and open tasks. **appui** shows it all.

Also: background tasks (a new request doesn't cancel a running task unless background tasks are off),
going offline when the network or the credit is gone and back online by itself, and five access
modes switched by voice ("let me use the phone", "you take over").

---

## 3. Rules for everyone (people and AI agents)

The rules of `windows/docs/MODULES.md` section 3 apply here unchanged, with these Android specifics:

1. **Assign every request to modules first** and say so (`Modules (android): control, brain`).
2. **Work only inside the assigned modules.** Need another one? Stop and add it to the assignment.
3. **The import rules are the build files.** Don't add a `project(":x")` dependency to make
   something compile: invert it (the app passes a function in, like `Sight(vision = ...)` or
   `Executor.handlers`). Changing a dependency list means changing the table above and
   `ArchitectureTest` in the same change, agreed with the maintainers. Never use `api(project(...))`.
4. **Use other modules only through their README's public API.** Prefer `internal` for anything else.
5. **`app` is wiring, not logic.** New behaviour goes into a module.
6. **`core` changes affect everyone**: update every user in the same change; PR title `core: ...`.
7. **Update the module README** when its public API, files or behaviour change.
8. **Test before you finish:** your module's tests, `ArchitectureTest`, then everything:
   `.\gradlew.bat test` and `.\gradlew.bat :app:assembleDebug`. Report honestly what you couldn't
   check (microphone, voices, tapping in real apps need a phone).
9. **Shared behaviour lands in both apps.** New words, Safety Lock rules or turn rules: change
   `windows/` too, or say clearly which app is behind.
10. **Accessibility is the product.** Everything works by voice alone; spoken text is short, plain,
    human, in the user's language, and ends with what they can do next. Anything irreversible goes
    through the Safety Lock.

## 4. Building

- Android Studio (it brings the JDK), or a JDK 17+ in `JAVA_HOME`, plus the Android SDK (platform 35).
  `local.properties` holds `sdk.dir` (not committed).
- `.\gradlew.bat test`: every unit test. `.\gradlew.bat :app:assembleDebug`: the APK in
  `app/build/outputs/apk/debug/`.
- On the phone: install, open Inzwi, allow the microphone (and camera, contacts, phone, SMS if you
  want those), then turn on **Settings > Accessibility > Inzwi**. Add the CAIMEx key in Inzwi's
  Settings. Then press the accessibility button (or the big Talk button) and speak.
