# VoiceGuide — Coding Agent Master Specification & Context Dump

> **Purpose of this file:** Provide complete technical, product, and hackathon context to an AI coding agent (e.g., Claude Code) to build **VoiceGuide** overnight for the **Econet E-Novate Hackathon 2026 (Tertiary Category)**.

---

## 1. Hackathon Context & Judging Rubric (Tertiary — 100 Marks)

- **Event:** Econet E-Novate Hackathon 2026 (Harare, HICC / Rainbow Towers)
- **Category:** Tertiary
- **Deadline:** Monday, December 8, 2026 at 2:00 PM CAT
- **Scope Rule:** Build a **direct-use local Windows prototype**. Do **NOT** build user accounts, VPS backends, or live EcoCash/Paynow payment gateways (worth 0 marks for the hackathon; covered verbally in the pitch).

### Rubric Priorities (Build to Maximize These)
1. **CAIMEx Integration & Prompt Design (25 marks — BIGGEST):** Must use CAIMEx meaningfully via **2-model routing** (fast model for UI navigation, reasoning model for summarization) + strict JSON outputs + documented prompt engineering.
2. **Real-World Usefulness (20 marks):** Solves a concrete Zimbabwean problem for a specific persona: *Visually impaired university students in Zimbabwe navigating e-learning portals, lecture PDFs, and online forms.*
3. **Technical Execution & Reliability (20 marks):** Must run live without crashing, handle network/API errors gracefully, and include a text-input fallback for noisy demo halls.
4. **Frontend Application (15 marks):** Clean, high-contrast floating HUD that a stranger can understand in 5 seconds, showing live status and which CAIMEx model is active.
5. **Safety & Responsible Behaviour (10 marks):** Mask password/sensitive fields before sending screen data to CAIMEx, enforce a **Safety Lock** before destructive actions, and display a 1-line AI accuracy disclaimer.
6. **Presentation & Demo (10 marks):** Must support a crisp 60-second live demo (Summarize -> Navigate/Click -> Trigger Safety Lock -> Switch Language).

---

## 2. Product Vision & End-to-End User Workflow

### What VoiceGuide Is
A **voice-first Windows desktop accessibility copilot** powered by **CAIMEx**. Instead of forcing blind or low-vision students to press `Tab` 50 times with linear screen readers (like NVDA or expensive $1,000+ JAWS licenses), they speak naturally in **English, Shona, or Ndebele/isiZulu**, and VoiceGuide reads the screen safely, summarizes content, and navigates for them.

### User Journey (From PC Off to Daily Use)
1. **Boot:** User powers on Windows laptop -> logs in -> VoiceGuide auto-launches (via Windows Startup folder in production).
2. **Wake-Up:** Plays a soft startup chime and speaks: *"VoiceGuide is ready. Hold Control-Space to talk."* A sleek, high-contrast floating HUD bar appears at the bottom-center of the screen.
3. **Command:** User holds `Ctrl + Space` (or clicks the big Push-to-Talk button, or types in the backup text box) and speaks: *"Summarize this page"*, *"Click the Apply button"*, or *"Switch to Ndebele."*
4. **Screen Reading & Routing:** Python reads the active window's **Windows Accessibility Tree**, strips password/sensitive fields, filters to ~50 visible interactive elements, and routes the request to CAIMEx:
   - **Fast Model:** Quick UI navigation, clicking, language switching.
   - **Reasoning Model:** Summarizing long pages, lecture notes, or complex forms.
5. **Guided Action:** Before clicking any button, VoiceGuide draws a **bright yellow highlight box** around the target element for ~0.5 seconds (so low-vision users and sighted judges can see what it is about to click) and speaks a short confirmation.
6. **Safety Lock:** If the requested action is high-risk (`submit`, `delete`, `pay`, `send`, `remove`, `shutdown`), VoiceGuide **refuses to click**, flashes the HUD **amber/red**, plays a warning chime, and asks: *"Safety Lock: This will [action]. Say Confirm to proceed, or Cancel to stop."*
7. **Language Switching:** User can say *"Switch to Shona"*, *"Switch to Ndebele"*, *"Speak English"*, or *"Auto detect"* at any time—or click the language pill on the HUD.

---

## 3. Technical Architecture (100% Python, Local Desktop)

Keep everything in **one clean Python codebase** (no React/Node split) for maximum reliability and speed.

### Recommended Folder Structure
```text
voiceguide/
├── .env                  # CAIMEX_API_KEY=sk-or-... (NEVER commit to git)
├── .gitignore            # Includes .env, __pycache__/, *.mp3, *.wav
├── requirements.txt      # All Python dependencies
├── main.py               # Entry point: initializes HUD, hotkeys, and event loop
├── hud.py                # FRONTEND: Always-on-top high-contrast floating bar (PySide6 or CustomTkinter)
├── caimex_client.py      # AI BRAIN: OpenAI-compatible CAIMEx client + 2-model router + error handling
├── screen_reader.py      # EYES: Windows UI Automation + password masking + token-saving filter
├── executor.py           # HANDS: Element clicking, typing, yellow highlight box, Safety Lock
├── voice_io.py           # EARS & MOUTH: Mic recording + CAIMEx STT/TTS (with edge-tts fallback)
├── prompts.py            # All system prompts, JSON schemas, and language rules
└── README.md             # Setup instructions & Devpost documentation
```

### Core Python Dependencies (`requirements.txt`)
- `openai` (for CAIMEx API calls)
- `python-dotenv` (for `.env` loading)
- `uiautomation` (Windows Accessibility Tree reading & clicking)
- `PySide6` (or `customtkinter`) for the floating HUD & yellow highlight overlay
- `sounddevice` + `scipy` (or `pyaudio`) for recording microphone audio to WAV
- `pygame` or `playsound` for playing TTS audio replies and chimes
- `keyboard` or `pynput` for global `Ctrl + Space` push-to-talk hotkey
- `edge-tts` (optional free backup TTS if CAIMEx TTS endpoint has latency issues: `en-ZA-LeahNeural`, `zu-ZA-ThandoNeural`)

---

## 4. CAIMEx API Specification

CAIMEx is an **OpenAI-compatible multi-model gateway**. Use the standard `openai` Python SDK.

- **Base URL:** `https://api.caimex.ai/v1`
- **Auth:** `Authorization: Bearer <CAIMEX_API_KEY>` (stored in `.env`)
- **Model Discovery:** `GET https://api.caimex.ai/v1/models`

### Initialization Pattern
```python
import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

client = OpenAI(
    base_url="https://api.caimex.ai/v1",
    api_key=os.environ["CAIMEX_API_KEY"],
)
```

### Dual-Model Routing Strategy (Critical for 25-Mark Rubric)
Expose the active model clearly in the HUD (`CAIMEX Fast` vs `CAIMEX Deep`):
1. **Fast Navigation Mode (`fast`):**
   - Triggered for: clicking buttons, finding links, opening apps, switching languages, short commands.
   - Model config: Use a fast/lightweight model available on CAIMEx (e.g., `caimex/auto` with `extra_body={"routing_policy": "latency-first"}` or a specific fast model like `gemini-2.5-flash` / `gpt-4o-mini` with `fallback_models`).
2. **Deep Reasoning Mode (`deep`):**
   - Triggered for: *"Summarize this page"*, *"Explain this form"*, *"Read the main points"*.
   - Model config: Use a stronger reasoning model (e.g., `caimex/auto` with `extra_body={"routing_policy": "quality-first"}` or `gpt-4o` / `claude-3-5-sonnet` with `fallback_models`).

### Speech-to-Text (STT) & Text-to-Speech (TTS)
- **STT:** Call `client.audio.transcriptions.create(model="<caimex-stt-model>", file=audio_file)`. **Do NOT lock the input language** so auto-detect works even when switching between English, Shona, and Ndebele.
- **TTS:** Call `client.audio.speech.create(model="<caimex-tts-model>", voice="<voice>", input=reply_text)`.
- **Fallback:** If CAIMEx TTS fails or times out, fall back gracefully to `edge-tts` (`en-ZA-LeahNeural` for English, `zu-ZA-ThandoNeural` for Ndebele/isiZulu and Shona) so the app never goes silent.

---

## 5. Multilingual Specification (`auto`, `en`, `sn`, `nd`)

Maintain a single state variable: `language_mode` in `{"auto", "en", "sn", "nd"}` (default: `"auto"`).

### Rules
1. **Voice Switching:** If the user says *"Switch to Ndebele"*, *"Taura chiShona"*, *"Speak English"*, or *"Auto detect"*, the LLM sets `"new_language"` in its JSON output, updates `language_mode`, and confirms the switch in the **new** language.
2. **Auto-Detect Mode (`auto`):** The LLM detects whether the user spoke English, Shona, or Ndebele/isiZulu and replies in that same language.
3. **Locked Mode (`en`, `sn`, `nd`):** The LLM always replies in the locked language regardless of minor STT quirks.
4. **HUD Sync:** Clicking the language pill on the HUD (`AUTO | EN | SN | ND`) updates `language_mode` immediately and speaks a short confirmation.

---

## 6. Screen Reader & Token-Saving Filter (`screen_reader.py`)

**Problem to Avoid:** Raw Windows Accessibility Trees on web browsers can contain thousands of nodes, burning tokens and causing slow responses.

### Implementation Rules
1. Grab the currently focused foreground window (`uiautomation.GetForegroundControl()`), **ignoring VoiceGuide's own HUD window**.
2. Traverse the tree up to a safe depth (e.g., `max_depth=10`).
3. **Privacy / Password Masking (Mandatory):**
   - If `control.IsPassword` is `True`, or if the control's name/automation ID contains `password`, `pin`, `cvv`, `secret`, or `otp`, **strip its value completely** and replace with `"[REDACTED_SENSITIVE_FIELD]"`.
4. **Filter to Useful Elements Only:**
   - Keep only visible (`IsOffscreen == False`) interactive or structural elements: `ButtonControl`, `HyperlinkControl`, `EditControl`, `CheckBoxControl`, `ComboBoxControl`, `MenuItemControl`, `TabItemControl`, `TextControl` (with non-empty text).
   - Assign each kept element a short integer ID (`0`, `1`, `2`, ...) and store a local lookup map `id -> control_object` in memory so `executor.py` can click the exact element without re-searching.
   - **Cap interactive elements at ~50 items** and truncate raw page text to ~2,500 characters for summarization to keep token usage fast and cheap.

---

## 7. Strict JSON Schema & System Prompt (`prompts.py`)

Force the CAIMEx chat model to return **ONLY valid JSON** (`response_format={"type": "json_object"}`).

### JSON Output Schema
```json
{
  "new_language": "auto" | "en" | "sn" | "nd" | null,
  "mode_used": "fast" | "deep",
  "action": "click" | "type" | "summarize" | "speak_only" | "scroll_down" | "scroll_up",
  "element_id": 14,
  "text_to_type": null,
  "risk": "low" | "high",
  "risk_reason": null,
  "reply": "Short, natural spoken response (max 2 sentences) in the active language."
}
```

### Prompt Rules
- **No Hallucinated Elements:** The model may ONLY choose an `element_id` that exists in the provided accessibility list. If not found, set `action: "speak_only"` and tell the user clearly.
- **Safety Lock Classification:** Set `risk: "high"` whenever the target button/action involves: `submit`, `delete`, `remove`, `pay`, `confirm payment`, `send`, `logout`, `shutdown`, or `close without saving`. Otherwise `risk: "low"`.
- **Concise Speech:** Keep `reply` under 2 short sentences for navigation, or 3–4 crisp bullet-style sentences for page summaries.

---

## 8. Safety Lock & Action Execution (`executor.py`)

1. **Yellow Highlight Box:** Before clicking `element_id`, read its `BoundingRectangle` and draw a bright yellow 4px border overlay around it for 500ms.
2. **Safety Lock Gate:**
   - Check BOTH the LLM's `risk == "high"` flag **AND** a deterministic Python keyword check on the target element's name (`submit`, `delete`, `pay`, `remove`, `send`, `erase`, `shutdown`).
   - If high risk:
     - Do **NOT** click.
     - Store the pending action.
     - Turn the HUD **amber/red** and show giant `CONFIRM` and `CANCEL` buttons.
     - Speak: *"Safety Lock: This will [action on element]. Say Confirm to proceed, or Cancel to stop."*
     - Only execute if the user says *"Confirm"* / *"Yes"* (or clicks `CONFIRM`). If *"Cancel"* / *"No"* (or anything else), abort safely and announce cancellation.

---

## 9. Frontend Floating HUD (`hud.py`)

Design for **low-vision users AND sighted hackathon judges**:
- **Position:** Always-on-top, frameless dark high-contrast bar anchored at bottom-center of the screen (doesn't steal focus from the target app when possible, or restores previous window focus before reading/clicking).
- **Required UI Elements:**
  1. **Big Push-to-Talk Button:** `Hold to Speak (Ctrl + Space)` with clear Listening / Thinking / Ready states.
  2. **Backup Text Input Box + Send Button:** Critical for loud Expo halls and letting judges type their own test commands.
  3. **Live Transcript & Reply Display:** Large, readable high-contrast text.
  4. **Model Badge:** Visually lights up `CAIMEx Fast` (blue/green) or `CAIMEx Deep` (purple) on every request.
  5. **Language Pill:** `AUTO | EN | SN | ND` (clickable + reflects voice switches).
  6. **Safety Lock Bar:** Hidden by default; slides open in amber/red with `CONFIRM` / `CANCEL` buttons when triggered.
  7. **Footer Disclaimer:** Small, visible line: *"AI can make mistakes — always verify critical forms."*

---

## 10. Error Handling & Reliability Rules

- **Never Crash on Demo:** Wrap all CAIMEx API calls, mic recordings, and UI Automation calls in `try/except`.
- **Spoken Fallbacks:** If Wi-Fi drops or CAIMEx times out, display a clean status message and speak: *"I couldn't reach CAIMEx right now. Please check your connection and try again."*
- **Focus Management:** When the user clicks the HUD's text box or button, track the *last non-VoiceGuide window handle* (`hwnd`) so `screen_reader.py` always reads the browser/PDF window—not VoiceGuide itself.

---

## 11. Step-by-Step Build Order for the Coding Agent

Follow this exact sequence and verify each step before moving to the next:

1. **Step 1 — Setup & CAIMEx Smoke Test:** Create `.env`, `requirements.txt`, and `caimex_client.py`. Verify a live chat completion call to `https://api.caimex.ai/v1` works and returns JSON.
2. **Step 2 — Screen Reader & Privacy Filter:** Build `screen_reader.py`. Test it on an open Chrome/Edge window and confirm it prints <= 50 visible interactive elements and redacts password fields.
3. **Step 3 — Prompts & Dual-Model Router:** Build `prompts.py` and wire fast vs. deep routing + language switching (`auto`, `en`, `sn`, `nd`) in `caimex_client.py`.
4. **Step 4 — Executor & Safety Lock:** Build `executor.py` with yellow highlight box, click/type execution, and the high-risk Safety Lock gate.
5. **Step 5 — Voice I/O:** Build `voice_io.py` with mic recording (`Ctrl + Space`), CAIMEx STT (auto-detect), and CAIMEx TTS (with `edge-tts` fallback).
6. **Step 6 — Floating HUD & Integration:** Build `hud.py` and `main.py`. Wire the Push-to-Talk button, backup text box, language pill, model badge, and Safety Lock Confirm/Cancel bar.
7. **Step 7 — Golden Path Verification:** Test the exact 60-second demo flow end-to-end.

---

## 12. The 60-Second Live Demo Golden Path (Test Target)

Open a clean university portal or online application form in Chrome/Edge and verify these 4 turns work flawlessly:
1. **Summarize (Deep Model):** *"Summarize what this page is asking for."* -> HUD shows `CAIMEx Deep`, reads a 2-sentence summary.
2. **Navigate (Fast Model):** *"Find and click the Apply button."* -> HUD shows `CAIMEx Fast`, yellow box highlights `Apply`, clicks it.
3. **Safety Lock:** *"Submit the form."* -> HUD flashes amber/red, speaks Safety Lock warning -> User says *"Cancel."* -> Aborts safely.
4. **Language Switch:** *"Switch to Ndebele"* (or *"Switch to Shona"*) -> HUD pill updates to `ND`/`SN`, app confirms in Ndebele/Shona.

---

## 13. Known Limitations & 3-Phase Roadmap (For README / Devpost)

- **Current Limitations:** Windows-only; requires internet for CAIMEx; scanned image-only PDFs are not exposed in the Windows Accessibility Tree.
- **Phase 1 (Current — Hackathon):** Windows Desktop Copilot (Python + UI Automation + CAIMEx).
- **Phase 2 (Next):** Android App using native `AccessibilityService` + same CAIMEx brain + EcoCash/EcoAI Token billing proxy.
- **Phase 3 (Hardware):** Pocket-sized **Raspberry Pi VoiceGuide Puck** with a tactile push-to-talk button, USB Copilot mode for university computer labs, and a mini camera for reading printed handouts and currency.