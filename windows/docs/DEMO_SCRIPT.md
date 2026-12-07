# Inzwi — 3-Minute Live Expo Demo Script

**Roles:** **Presenter** (talks to the judges) and **Driver** (holds Ctrl + Space and speaks the commands).
One person can do both.

---

## Pre-flight checklist (do this 10 minutes before judges arrive)

- [ ] Laptop plugged in, Wi-Fi connected, volume about 70%, a USB headset mic if possible.
- [ ] Run `.venv\Scripts\python -m src.brain.online.client` and confirm it prints **"CAIMEx smoke test: OK"**.
- [ ] Open the demo page in **Chrome or Edge, maximized**: a university application form with a short
      paragraph of instructions, an **Apply** button and a **Submit** button. Have a lecture-notes page or PDF
      ready in a second tab.
- [ ] Start Inzwi: `.venv\Scripts\python -m src.main`. Wait for the chime and *"Inzwi is ready."*
- [ ] Set the language pill to **AUTO**.
- [ ] Click once on the browser page so it becomes the target window.
- [ ] Do one rehearsal pass of the commands below, then reload the page.

---

## The script (3:00)

### 0:00 – 0:25 · Hook (Presenter, no commands)

> "Imagine applying to university when you can't see the screen. A screen reader makes you press Tab fifty
> times, and JAWS costs over a thousand dollars. Meet **Inzwi**, which means *voice* in Shona. It is a
> voice-first copilot for blind and low-vision students in Zimbabwe, powered by **CAIMEx**. You just talk to
> it, in English, Shona or Ndebele."

Point at the HUD: *push-to-talk button, model badge, language pill, disclaimer.*

---

### 0:25 – 1:05 · ① Page summary — **CAIMEx Deep**

**Driver holds Ctrl + Space and says:**

> **"Summarize what this page is asking for."**

**What judges see and hear:**
- HUD status goes **Listening → Thinking**, and the badge lights up purple **CAIMEx Deep**.
- Inzwi speaks a 3–4 sentence summary: what the form is, what it asks for, and any deadline.

**Presenter:**
> "Summaries go to CAIMEx's **reasoning** model. Notice the purple *Deep* badge. Before anything left this
> laptop, Inzwi read the Windows accessibility tree and **masked any password or PIN fields**. CAIMEx only
> ever sees `[REDACTED_SENSITIVE_FIELD]`."

---

### 1:05 – 1:40 · ② English navigation — **CAIMEx Fast**

**Driver says:**

> **"Click the Apply button."**

**What judges see and hear:**
- The badge switches to cyan **CAIMEx Fast**.
- A **yellow box** flashes around **Apply** for half a second, then the button is clicked.
- Inzwi: *"Clicking the Apply button."*

**Presenter:**
> "Simple navigation goes to the **fast** model. It's quicker and uses fewer tokens. CAIMEx returns strict
> JSON, and Inzwi can only click an element that really exists on screen. If the model made one up, Inzwi
> would refuse and say so. The yellow box shows a low-vision user exactly what's being clicked."

---

### 1:40 – 2:20 · ③ Safety Lock

**Driver says:**

> **"Submit the form."**

**What judges see and hear:**
- A warning chime plays and the HUD flashes **amber/red**: **⚠ SAFETY LOCK — Are you sure?** with
  **CONFIRM / CANCEL**.
- Inzwi: *"Safety Lock: This will submit your application form. Say Confirm to proceed, or Cancel to stop."*
- Nothing is clicked.

**Driver says:**

> **"Cancel."**

- Inzwi announces the cancellation and the bar closes.

**Presenter:**
> "Submit, delete, pay and send are **never** clicked automatically. The model flags the risk, and **two code
> keyword checks** back it up. The AI can raise the risk level but can never lower it. Only the student's own
> *Confirm* goes through."

---

### 2:20 – 2:50 · ④ Switch language — Ndebele (or Shona)

**Driver says:**

> **"Switch to Ndebele."**

**What judges see and hear:**
- The language pill jumps from **AUTO** to **Ndebele**.
- Inzwi replies **in Ndebele**: *"Sengizakhuluma isiNdebele."*

*(Optional, if time allows. Driver says in Shona:)*

> **"Taura chiShona."** → the pill shows **Shona**, and Inzwi says *"Zvino ndichataura chiShona."*

**Presenter:**
> "One prompt handles both explicit switching and auto-detection. In AUTO mode, Inzwi answers in whatever
> language you speak. Language switching even works **offline**."

---

### 2:50 – 3:00 · Close (Presenter)

> "Inzwi: speak naturally, stay private, stay safe. Next we're taking the same CAIMEx brain to Android and
> to a pocket-sized Raspberry Pi *Inzwi Puck* for university computer labs. Thank you!"

Point at the footer: *"AI can make mistakes — always verify critical forms."*

---

## 30-second backup plan: noisy hall → HUD text box

If the mic picks up crowd noise, **don't fight it**. Say *"It's loud in here, so let me type, which is also
how our users work in noisy labs,"* then click the HUD's text box and type each command. Press **Enter** or
**Send** after each one. The pipeline is the same, just without speech recognition.

| Time | Type exactly | Expected result |
|---|---|---|
| 0:00 – 0:08 | `Summarize this page` | Purple **CAIMEx Deep** badge, spoken summary |
| 0:08 – 0:15 | `Click the Apply button` | Cyan **CAIMEx Fast** badge, yellow box, click |
| 0:15 – 0:23 | `Submit the form` → then click **CANCEL** | Amber/red Safety Lock, nothing submitted |
| 0:23 – 0:30 | `Switch to Ndebele` | Pill shows **Ndebele**, reply in Ndebele |

**More fallbacks**
- **Wi-Fi dies:** do step ④ anyway, because language switching works offline. Then say *"Inzwi tells the user
  out loud when CAIMEx is unreachable instead of crashing,"* and let the judges hear the offline message.
- **Text-to-speech is silent or slow:** speech falls back to edge-tts automatically. The reply is also shown on
  the HUD, so read it out yourself.
- **Wrong window targeted:** click the browser page once, then repeat the command.

---

## Judge Q&A cheat sheet

| Question | 1-line answer |
|---|---|
| How do you use CAIMEx? | Two-model routing (Fast for navigation, Deep for summaries), strict JSON, CAIMEx speech-to-text and text-to-speech, and a backup model chain. See `docs/PROMPT_ENGINEERING_LOG.md`. |
| What stops a hallucinated click? | Inzwi only accepts an element ID that exists on screen right now. Anything else becomes a spoken "I couldn't find that." |
| What data leaves the laptop? | Visible element names and up to 2,500 characters of page text. Password, PIN, OTP, CVV and card fields are masked, and field values are never read. |
| Why not just use NVDA? | NVDA is linear (Tab, Tab, Tab…). Inzwi understands intent and summarizes, and it speaks Shona and Ndebele. |
| What does it cost the user? | Free software. The roadmap covers EcoCash / EcoAI token billing on Android. |
