# Inzwi — the voice-first accessibility copilot for Windows

> *Inzwi* means **"voice"** in Shona.
> Built for the **Econet E-Novate Hackathon 2026 (Tertiary)** and powered by **CAIMEx**.

Inzwi helps **blind and low-vision university students in Zimbabwe** use e-learning portals, lecture PDFs
and online application forms. The usual alternative is pressing `Tab` 50 times with a linear screen reader,
or paying $1,000+ for a JAWS licence. With Inzwi, the student holds **Ctrl + Space** and speaks
naturally in **English, Shona or Ndebele/isiZulu**:

- *"Summarize what this page is asking for."*
- *"Click the Apply button."*
- *"Switch to Ndebele."*

Inzwi reads the screen safely, explains it, and acts. It never clicks anything destructive until the user
says *Confirm*.

---

## Feature highlights

| Feature | What it does |
|---|---|
| **Voice-first, with a text fallback** | Hold `Ctrl + Space` (or the big HUD button) to talk. In a noisy room, type into the HUD's text box instead. |
| **Multilingual + live switching** | Language modes are `AUTO`, `EN`, `SN` (Shona) and `ND` (Ndebele/isiZulu). In `AUTO`, Inzwi replies in the language you spoke. Say *"Switch to Ndebele"*, *"Taura chiShona"*, *"Speak English"* or *"Auto detect"* at any time. Switching still works offline. |
| **Dual-model CAIMEx router** | **CAIMEx Fast** handles clicks and navigation. **CAIMEx Deep** handles summaries and explanations. The HUD badge shows which model is answering. |
| **Privacy masking** | Password, PIN, OTP, CVV and card fields are replaced with `[REDACTED_SENSITIVE_FIELD]` **before** anything leaves the laptop. Field values are never read. |
| **Safety Lock** | Actions that submit, delete, pay, send, remove, log out or shut down are **held**. The HUD turns amber/red, a warning chime plays, and Inzwi only acts after the user says *Confirm*. |
| **Guided clicks** | A bright yellow 4 px box flashes around the target for 500 ms before every click or keystroke, so low-vision users (and judges) can see what is about to happen. |
| **Never goes silent** | CAIMEx text-to-speech falls back to `edge-tts` (`en-ZA-LeahNeural` / `zu-ZA-ThandoNeural`). Network errors produce a spoken, localized "couldn't reach CAIMEx" message instead of a crash. |
| **Grounded actions** | The model can only pick element IDs that really exist on screen. A made-up ID is rejected and Inzwi says it couldn't find the element. |

The HUD footer always shows: *"AI can make mistakes — always verify critical forms."*

---

## Architecture

Inzwi is a single Python codebase in two halves. The **Local Windows side** is the eyes, hands and face.
The **CAIMEx brain** handles thinking, listening and speaking.

```text
            ┌──────────────────────── Windows laptop (local) ─────────────────────────┐
  Ctrl+Space│  hud.py  (PySide6 floating HUD: PTT · text box · model badge ·          │
  / typing ─┼─▶         language pill · Safety Lock bar · disclaimer)                   │
            │     │                                                                   │
            │     ▼                                                                   │
            │  speech/ ────── mic → WAV ──────────────┐                               │
            │                                          │  STT (auto-detect language)  │
            │  screen_reader.py                        │                              │
            │   Windows UI Automation tree             ▼                              │
            │   → mask passwords/PIN/OTP/CVV      brain/online/client.py ────────────┼──┐
            │   → ≤ 50 visible elements, ids "0".."49"  choose_tier()                 │  │
            │   → page text ≤ 2,500 chars  ─────────▶   prompts.py (strict JSON)      │  │
            │                                            parse + validate → ActionPlan│  │
            │                                                   │                     │  │
            │  executor.py ◀────────────────────────────────────┘                     │  │
            │   risk == HIGH or risky keyword?  ── yes ─▶ SAFETY LOCK (Confirm/Cancel)│  │
            │   no → yellow highlight 500 ms → click / type / scroll                  │  │
            │                                                                         │  │
            │  speech/  ◀── reply text ── TTS (online / offline protocol) → 🔊        │  │
            └─────────────────────────────────────────────────────────────────────────┘  │
                                                                                         │
            ┌──────────────── CAIMEx API  (https://api.caimex.ai/v1, OpenAI-compatible) ─┘
            │   ModelTier.FAST       "CAIMEx Fast"  latency-first   clicks · navigation · language
            │   ModelTier.REASONING  "CAIMEx Deep"  quality-first   summarize · explain · complex Qs
            │   /audio/transcriptions (STT)   /audio/speech (TTS)
            └──────────────────────────────────────────────────────────────────────────
```

### Dual-model routing (Fast vs Reasoning)

`CaimexClient.choose_tier()` routes every request **before** calling CAIMEx:

- **`FAST`** — *click, press, open, go to, type, scroll, find*, language switches, and the Shona/Ndebele
  equivalents (*tinya, baya, cofa, vula*). This tier gets a short timeout (12 s) and the `latency-first` policy.
- **`REASONING`** — *summarize, explain, read, describe, main points, what is this page*, the Shona/Ndebele
  equivalents (*pfupikisa, tsanangura, fingqa, chaza*) and long free-form questions. This tier gets 30 s and the
  `quality-first` policy.

If a model fails, Inzwi tries the next one: the tier's model, then any backup models you configure for that
tier, then the other tier's model. The HUD badge shows the tier that actually answered. The full prompt design
is in [`docs/PROMPT_ENGINEERING_LOG.md`](docs/PROMPT_ENGINEERING_LOG.md).

### Code map

Inzwi is built as independent modules, one folder each under `src/`. **Before working on the
code, read [docs/MODULES.md](docs/MODULES.md)**: the module map, which module may use which, and
the rules for people and AI agents. Each module folder has its own `README.md`.

| Module | Role |
|---|---|
| `src/core/` | Shared foundations: `.env` config, contracts (shared types), online/offline state, settings, shared phrases and prompt text |
| `src/speech/` | Hearing and talking: mic, STT, TTS, translation to/from English, per-language online and offline protocols |
| `src/screen/` | Reading the screen through Windows UI Automation (privacy masking, element limits) |
| `src/safety/` | Every protective rule in one place: the Safety Lock decision, private fields, MCP tools that change things |
| `src/language/` | Inzwi's words in English, Shona and Ndebele, as data for native-speaker review |
| `src/actions/` | Doing things: click/type executor (Safety Lock via `safety`), apps and URLs, shortcuts, windows, MCP tools |
| `src/skills/` | Whole jobs for one site or app (Gmail) |
| `src/sight/` | Inzwi's eyes: describe, read text, find, colour, light, from the camera, screen or a photo; CAIMEx vision online, on-device offline |
| `src/providers/` | Which AI model does each job, and the connections: CAIMEx by default (auto), or your own pick per task (custom, `providers.json`) |
| `src/conversation/` | Turn rules: yes/no, hands-free answers, echo detection, task checks, latency |
| `src/memory/` | Conversation memory, user profile, reminders saved across restarts |
| `src/control/` | How the device is controlled: `online/` gives the agent its tools, best first (MCP servers, accessibility tree, keyboard, apps and windows, vision last); `offline/` has the Voice Access + NVDA hybrid (`offline/access/`: "show numbers", "click 4", quick navigation, headings, "where am I", announcing windows) and device helpers (volume, battery, Wi-Fi, files, windows) |
| `src/brain/` | Deciding what to do: talker, session notepad, offline commands and intents, online CAIMEx agent |
| `src/ui/` | The PySide6 HUD |
| `src/main.py` | App layer: wires the modules together, plus the global `Ctrl + Space` hotkey |
---|---|
| `src/core/contracts.py` | Shared types: `LanguageMode`, `ModelTier`, `RiskLevel`, `UIElement`, `ScreenSnapshot`, `ActionPlan`, `HUDState`, and the `Protocol`s |
| `src/core/prompts.py` | System prompt, JSON schema, language and safety rules, few-shot examples, simple code checks for language and risk |
| `src/speech/` | **Speech module** (hearing and talking), separate from the brain. `voice.py` (VoiceIO) owns the mic, speakers, earcons and acknowledgements and routes each call to a protocol |
| `src/speech/online/` | Used while the internet (CAIMEx) is reachable: `english.py`, `shona.py`, `ndebele.py` (each with its own STT + TTS flow), `engines.py` (CAIMEx STT/TTS, edge-tts), `translate.py` (any language → English for the brain, and back) |
| `src/speech/offline/` | Used with no internet, on-PC engines only: `english.py`, `shona.py`, `ndebele.py`, `engines.py`, plus the models `whisper_stt.py`, `mms_tts.py`, `local_voices.py` (Kokoro, Windows voice) |
| `src/brain/online/` | **Online brain** (CAIMEx): `client.py` (dual-model router, fallback chain, JSON plans, translation), `tool_agent.py` (native tool calling), `agent_loop.py` (multi-step agent) |
| `src/brain/offline/` | **Offline brain**: `commands.py` (deterministic command set, Shona phrase table), `intents.py` (quick intents) |
| `src/screen/screen_reader.py` | Windows UI Automation capture, privacy masking, 50-element / 2,500-character limits |
| `src/actions/executor.py` | Click / type / scroll, yellow highlight, Safety Lock gate |
| `src/ui/hud.py` | PySide6 floating HUD |
| `src/main.py` | Entry point: wires everything together, plus the global `Ctrl + Space` hotkey |

---

## Setup (Windows 10/11, Python 3.11+)

```powershell
git clone https://github.com/deloweProjects/inzwi.git
cd inzwi\windows      # the Windows app lives here; the Android app is in ..ndroid

python -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt

copy .env.example .env
notepad .env        # set CAIMEX_API_KEY and the real CAIMEx STT/TTS model names
```

Main `.env` settings:

| Variable | Purpose | Default |
|---|---|---|
| `INZWI_ACCOUNT_URL` | The Inzwi account server (`../server`): first-run setup offers an account from the user's phone number with EcoCash top-ups, and no key is needed here | none (no accounts) |
| `CAIMEX_API_KEY` | Your CAIMEx key, for developers and helpers who have one (**never commit `.env`**). An Inzwi account or a key pasted in App Settings wins over it | — |
| `CAIMEX_BASE_URL` | CAIMEx gateway | `https://api.caimex.ai/v1` |
| `CAIMEX_FAST_MODEL` / `CAIMEX_FAST_ROUTING_POLICY` | Fast tier | `caimex/auto` / `latency-first` |
| `CAIMEX_REASONING_MODEL` / `CAIMEX_REASONING_ROUTING_POLICY` | Deep tier | `caimex/auto` / `quality-first` |
| `CAIMEX_FAST_FALLBACK_MODELS`, `CAIMEX_REASONING_FALLBACK_MODELS` | Optional comma-separated backup models | none |
| `CAIMEX_STT_MODEL`, `CAIMEX_TTS_MODEL`, `CAIMEX_TTS_VOICE` | Speech models | `whisper-1`, `tts-1`, `alloy` |
| `EDGE_TTS_VOICE_EN`, `EDGE_TTS_VOICE_ZU` | Backup voices | `en-ZA-LeahNeural`, `zu-ZA-ThandoNeural` |

### Check the CAIMEx connection

```powershell
.venv\Scripts\python -m src.brain.online.client     # prints "CAIMEx smoke test: OK"
```

### Run Inzwi

```powershell
.venv\Scripts\python -m src.main
```

You will hear a chime and *"Inzwi is ready. Hold Control-Space to talk."* The HUD appears at the bottom
centre of the screen. Open a portal or form in Chrome or Edge, hold **Ctrl + Space**, and speak.

### Run the tests (any OS, no hardware or network needed)

```powershell
.venv\Scripts\python -m pytest
```

All CAIMEx, microphone, speaker and UI Automation calls are mocked, so the suite also runs headless on Linux CI.

---

## Responsible AI

- **Privacy first.** Sensitive fields are masked on the device. Their values are never read or sent, and the
  prompt forbids the model from guessing or typing them.
- **Two-layer Safety Lock.** The model flags `risk: "high"`, and plain code keyword checks run in **both** the
  brain and the executor. A model can raise the risk level but can never lower it.
- **No invisible actions.** Every click is highlighted and announced first.
- **Honest limits.** A disclaimer is always on screen, and failures are spoken out loud rather than hidden.

## Known limitations

- Windows only. Needs internet for CAIMEx (language switching and chimes still work offline).
- Scanned, image-only PDFs are not exposed in the Windows Accessibility Tree, so Inzwi cannot read them yet.
- Shona and Ndebele language detection uses CAIMEx plus a keyword heuristic, so very short mixed-language
  phrases can be misread. Locking a language (`SN` / `ND`) avoids this.

## Roadmap

1. **Phase 1 (now):** Windows desktop copilot (Python + UI Automation + CAIMEx).
2. **Phase 2:** Android app on `AccessibilityService` with the same CAIMEx brain, plus EcoCash / EcoAI token billing.
3. **Phase 3:** The **Inzwi Puck**, a Raspberry Pi device with a tactile push-to-talk button. It adds USB copilot
   mode for university computer labs and a camera for reading printed handouts and currency.

---

*Team Inzwi — Econet E-Novate Hackathon 2026.*
