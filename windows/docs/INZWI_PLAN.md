# Inzwi — Recommendation Plan

> Status: proposal, 2026-12-05. No code has been written from this plan yet.
> Deadline: Econet E-Novate Hackathon, **Mon 2026-12-08 14:00 CAT**.
> Machine this is sized for: Ryzen 7 5825U (8 cores), 16 GB RAM, **no CUDA GPU** — everything local runs on CPU.

---

## 0. Why Inzwi feels robotic today (diagnosis)

These are the causes found in the code, roughly in order of how much they hurt:

| # | Cause | Where |
|---|---|---|
| 1 | **It forgets you between requests.** Every utterance starts from zero, so "open it", "send it", "read that again", "no, the other one" can't work. Nothing feels like a conversation. | `main.handle_command` → `AgentLoop.run` builds a new empty `history` each time |
| 2 | **Every reply is a form-filled JSON action.** Even "how are you?" goes through the click/type schema, with a 2-sentence cap. Replies come out the same shape every time. | `prompts.SYSTEM_PROMPT`, `TIER_RULES` |
| 3 | **The English offline voice is the robotic one.** MMS-TTS (VITS) is built for language coverage, not naturalness; it's the default first choice for English. | `voice_io.synthesize` order: offline → CAIMEx → edge |
| 4 | **Silence while it works.** The whole reply is synthesized before any sound plays; a long reply = several seconds of nothing. | `voice_io.speak` |
| 5 | **The first and last words get clipped.** The mic stream is opened *when the key goes down* and closed *when it comes up*, so the first syllable and the tail are often lost. This alone makes STT look much worse than it is. | `voice_io.start_recording` / `stop_recording` |
| 6 | **Shona STT on the PC is inherently weak** (~37 % word error for the best public fine-tune, worse for the base-size one now in `models/stt/`). Free-form Shona transcription offline will never be reliable; that's a data problem, not a bug. | `offline_stt.py` |
| 7 | **Online fallback is sequential.** Local STT runs first; only if it's "unsure" does CAIMEx start. In the unsure case you pay both latencies back to back. | `voice_io.transcribe` |
| 8 | **The model is asked to think and speak in Shona/Ndebele at once.** Reasoning quality drops and replies get stiff. | `LANGUAGE_RULES[SN/ND]` |

The fix isn't one big feature. It's a set of clear objectives, each with a measurable target, built in a sensible order.

---

## 1. Objectives (what "done" means)

**North star:** *You talk to Inzwi the way you'd talk to a helpful friend sitting next to you at the computer. It understands, remembers what you just said, does the task, and tells you what happened. When the internet drops, it gets simpler but it never goes dead.*

### Must-have before the deadline (frozen scope)

| ID | Objective | Measurable target (on this laptop, with the user's own mic) |
|---|---|---|
| **O1** | Reliable English speech in | ≥ 90 % of a fixed 20-command test set transcribed correctly enough to act on; no clipped first word |
| **O2** | Reliable Shona speech in (online) | ≥ 80 % of a 20-command Shona test set understood correctly online |
| **O3** | Natural, fast speech out | First sound ≤ 1.5 s after the reply text is ready; English voice judged "not robotic" by the team |
| **O4** | English brain, Shona/Ndebele at the edges | The brain only ever sees English; dictated content (email body, document text) is never translated |
| **O5** | Never goes dead offline | With Wi-Fi off: the core offline command set (§5) works, and Inzwi says once, clearly, that it's in basic mode |
| **O6** | Remembers the conversation | Follow-ups like "open it", "read that again", "no, the second one" work across at least the last 10 turns |
| **O7** | Sounds like a companion | Chat questions get a conversational answer (not an action JSON); it uses the user's name and doesn't repeat stock phrases |

### Should-have (only if must-haves are green by Sun night)
- **O8** User profile memory across restarts ("remember that…", "what do you remember about me?", "forget that").
- **O9** Follow-up listening: after Inzwi asks a question, the mic re-opens for ~5 s without pressing the key.

### Not before the deadline (keep a list, say it in the pitch)
Web search/news, file management, Word dictation flows, Gmail compose, a local offline LLM, wake word, Ndebele offline speech. These are in §8.

**Rule for every session/agent working on Inzwi:** pick an objective ID, hit its target, show the measurement, and only then start the next one. No objective, no work.

---

## 2. Target architecture (one picture)

```
 mic ──► [Capture: always-on ring buffer + VAD trim] ──► WAV
                                                          │
                     ┌────────── Speech-in router (per language, per net state) ──────────┐
                     │ EN: faster-whisper (local)   ▸ CAIMEx STT only if local fails        │
                     │ SN: CAIMEx STT ∥ local Whisper-sna (race; online wins, local backup) │
                     │ ND: CAIMEx STT (online only)                                          │
                     └───────────────────────────────┬──────────────────────────────────────┘
                                         user text (in user's language)
                                                     │
                              [Language bridge IN: SN/ND → EN]  (skip for EN)
                                                     │  English text
                        ┌──────── Instant intents (deterministic, work offline too) ────────┐
                        │ stop / repeat / confirm / cancel / language / open app / read ... │
                        └──────────────────────┬────────────────────────────────────────────┘
                                               │ no match
                              online? ──yes──► Brain (CAIMEx): chat route OR action route
                                 │               + conversation memory + user profile
                                 no──► Offline helper: "I can't do that offline; here's what I can do"
                                               │ English reply
                              [Language bridge OUT: EN → SN/ND]  (skip for EN; fixed phrases come pre-translated)
                                               │
                     ┌───────── Speech-out router: sentence-by-sentence streaming ──────────┐
                     │ EN: Kokoro (local) ▸ edge-tts ▸ MMS-eng                               │
                     │ SN: CAIMEx TTS (online) ▸ MMS-sna (local)                              │
                     │ ND: CAIMEx TTS ▸ edge zu-ZA ▸ English fallback with an apology         │
                     └──────────────────────────────────────────────────────────────────────┘
```

Two design rules that make this work:
1. **Choose the best engine for each job, not offline-first everywhere.** Local is best for English (fast, private, good). Online is clearly better for Shona speech recognition. So the routing is per language, decided by measured numbers (§3.4), not by a blanket rule.
2. **Everything is a fallback chain that never raises.** Each stage returns a value or "I don't have one", and the next engine is tried. That part is already the house style in `voice_io.py`; keep it.

---

## 3. Workstream A — Speech you can trust (O1, O2, O3)

This is what the user is fighting with now, so it goes first.

### 3.1 Fix capture before changing any model
The biggest cheap win. Do this before judging any STT model.
- **Keep the mic stream open all the time** (it's cheap) and write into a **~0.5 s ring buffer**. When the push-to-talk key goes down, start the recording *from the ring buffer*, so the first syllable is already captured.
- **Record a short tail (~0.3–0.4 s) after the key is released** before closing the clip.
- **Trim silence with a VAD** (Silero VAD, MIT, tiny, CPU). Send only the speech to STT. That also stops Whisper from making up text from silence.
- **Normalise loudness** (peak-normalise to ~-3 dBFS) so a quiet laptop mic doesn't wreck confidence scores.
- Optional, later: a "tap to talk" mode (press once, VAD ends the turn) as well as hold-to-talk. It's less tiring to use.

### 3.2 English speech-in: switch to faster-whisper
- Replace the Transformers Whisper path for English with **faster-whisper** (CTranslate2, MIT, int8 on CPU). On this CPU, `small.en` int8 should transcribe a 3–5 s command in roughly a second, and `base.en` in well under that. It's noticeably more accurate than `base.en` on Transformers.
- Use its built-in VAD filter, and pass a **short `initial_prompt` with app and command words** ("Inzwi, Gmail, Chrome, Word, Notepad, open, click, read, summarize…"). This is the single best accuracy boost for a command vocabulary.
- Keep the confidence score you already compute. If the local result is confident, act on it. If it isn't and you're online, use CAIMEx.

### 3.3 Shona speech-in: online-first, with a local safety net
Honest assessment: **no offline Shona model will be reliable for free-form speech by Monday.** So:
- **Online:** send to CAIMEx `languages-lab-stt-large-1.3` (already measured as the best Shona accuracy) **in parallel** with the local Whisper-sna. Use CAIMEx if it answers within ~3 s, otherwise use the local text.
- **Offline:** don't trust free-form Shona transcription. Instead, **fuzzy-match the local transcript against a closed list of Shona command phrases** (the same command set as §5, written in Shona: "vhura Chrome", "verenga skrini", "mira", "dzokorora", "hongu", "kwete", …). A closed vocabulary is far more robust than open transcription. If nothing matches well, say so in Shona and suggest switching to English.
- Convert the Shona Whisper fine-tune to CTranslate2 too, so it runs on the same faster-whisper engine (one engine, two models).

### 3.4 Measure, don't guess (the step that makes this "sure to work")
Build a tiny **speech benchmark** before switching engines:
- Record **20 English + 20 Shona commands** in the user's own voice, on the demo laptop's mic, in a noisy room. Save them as WAVs with the expected text.
- A script runs every candidate engine over the set and prints **word error rate, intent-correct rate, and latency** per engine.
- Engine choices in §2 are then confirmed (or changed) by numbers. Re-run it after every speech change. This is the guard against "it was kinda not doing okay" coming back.

### 3.5 Speech-out: natural voice + streaming
- **English local voice → Kokoro-82M** (Apache-2.0, runs on CPU via ONNX, much more natural than MMS). Keep MMS-eng as the last fallback. If Kokoro's speed on this CPU disappoints in the benchmark, Piper is the lighter alternative.
- **Shona voice:** CAIMEx TTS online (it's a real Shona voice), MMS-sna offline. edge-tts has **no Shona voice**; its zu-ZA voice mispronounces Shona, so drop it from the Shona chain.
- **Stream by sentence:** split the reply into sentences, synthesize sentence 1, start playing it, and synthesize sentence 2 while it plays. That cuts perceived wait a lot and is a small change.
- **Instant acknowledgement:** when a request will take more than ~1 s, say a short pre-made phrase straight away ("Sure, one moment", "Okay, opening Gmail"), from a pre-rendered cache so it plays instantly. Vary between 3–4 phrasings so it doesn't sound canned. The earcons stay.

---

## 4. Workstream B — English brain, Shona/Ndebele at the edges (O4)

The user's instinct is right: **the model should reason in English, and only the user-facing speech should be Shona/Ndebele.** Details that make it work:

### 4.1 The flow
```
Shona speech ─► Shona text ─► [translate SN→EN] ─► brain (English only) ─► English reply ─► [translate EN→SN] ─► Shona speech
```

### 4.2 Translation engines
| Direction | Online (primary) | Offline (fallback) |
|---|---|---|
| SN/ND → EN | CAIMEx **fast** model, small fixed prompt ("Translate to English. Keep names, app names and quoted text unchanged.") | **NLLB-200-distilled-600M** in CTranslate2 int8 (Shona `sna_Latn`, isiZulu `zul_Latn` as the Ndebele proxy). Roughly 0.5–1 s per short sentence on this CPU. CC-BY-NC, same terms as MMS. |
| EN → SN/ND | Same CAIMEx fast model | Same NLLB model |

Using CAIMEx for translation also adds a third, clearly named CAIMEx job (fast model translation, smart model reasoning), which helps the 25-mark CAIMEx rubric item.

### 4.3 Rules that stop translation from breaking things
- **Dictated content is never translated.** If the user dictates an email or document text in Shona, it gets typed in Shona. The bridge only translates the *instruction*, not the *content*. The brain's JSON marks content separately (`text_to_type`), so it's passed through as-is.
- **Protect names.** Before translating, swap on-screen element names, app names, file names, people's names and numbers for placeholders, then put them back afterwards. Otherwise "click Tumira" becomes "click Send", and that button isn't on screen.
- **Fixed phrases come from tables, not translation.** Safety Lock, confirm/cancel, "I'm offline", acknowledgements and errors are already hand-written per language in `prompts.py` and `intents.py`. Keep them that way, and get a native speaker to check them (open task on the board).
- **Confirm/cancel words match in every language deterministically:** hongu / ehe / kwete; yebo / hatshi; yes / no. They never go through translation.
- **Language switch stays a deterministic intent** (already there). The brain no longer needs `LANGUAGE_RULES` for SN/ND; it always answers in English.
- **Ndebele** works the same way online. Offline, there's no Ndebele STT, so Inzwi says (pre-written, in Ndebele) that it will continue in English until the connection is back.

---

## 5. Workstream C — Online vs offline: never go dead (O5)

### 5.1 Three clear modes
| Mode | When | What works |
|---|---|---|
| **Full** | CAIMEx reachable | Everything |
| **Basic** | No internet, local models present | Offline command set below, in English (and Shona via closed-vocabulary matching) |
| **Minimal** | No internet, local models missing/broken | Earcons + Windows' built-in voice (SAPI) for the fixed phrases + the same command set typed into the HUD text box |

- **Know the state before the user asks:** a background check every ~15 s (a tiny request to CAIMEx), alongside the existing breaker in `netstate.py`. Announce changes **once**, in the user's language: "I've lost the internet, so I'll stick to basic things for now." / "We're back online."
- The HUD shows the mode as a big badge: FULL / BASIC.

### 5.2 Offline command set (the "basic" brain)
These are deterministic intents built on the existing `screen_reader.py`, `executor.py` and `desktop.py` code: no LLM needed. They should **also run online**, because they're instant and never wrong.

| Group | Commands |
|---|---|
| Control | stop / be quiet, repeat that, help ("what can you do?"), switch language, confirm / cancel |
| Apps & windows | open / close / switch to *app*, what's open, which window am I in |
| Reading | read the screen (UIA text), read the title, what's focused, read from here, next / previous item, list the buttons, list the links |
| Acting | click *name* (fuzzy match against UIA element names, with the yellow highlight and the Safety Lock), type *text*, press *key*, scroll up/down |
| System | time, date, battery, volume up/down/mute, Wi-Fi status |
| Files (simple) | open Documents / Downloads / Desktop, find file *name* (Windows search index), open it |

- When an offline request doesn't match: "I can't do that without the internet. I can open apps, read the screen, click buttons and tell you the time. Say 'help' for more."

### 5.3 Working with existing screen readers
- **Inzwi already is a lightweight screen reader** through UI Automation, so offline navigation uses its own `screen_reader.py`. It isn't handed off to another program.
- **If NVDA or Narrator is running**, two voices will talk over each other. Detect them at startup. While Inzwi speaks, use NVDA's controller client to silence NVDA's current speech. Offer "turn on Narrator" / "turn off Narrator" as commands for users who want a full screen reader as a safety net.

### 5.4 What *not* to do before the deadline
- **No local LLM** (e.g. a 1–3B model on llama.cpp) yet. On this CPU it would be slow (several seconds per answer) and unpredictable at producing valid actions. The deterministic command set is more reliable for a live demo. Revisit after the hackathon (§8).

---

## 6. Workstream D — Feel like a companion (O6, O7, O8, O9)

### 6.1 Conversation memory (O6) — the biggest "less robotic" win
- Keep a **session conversation log**: the user's turn, Inzwi's reply, and what was done (the agent history lines, already free of sensitive text), plus the window it happened in.
- Send the **last ~10 turns** to the brain on every request. Once the log gets long, the fast model writes a **running summary** that replaces the oldest turns.
- Keep a **"last thing" pointer** (last opened file / page / email / element) so "open it", "read it again", "the second one" resolve deterministically.
- Never store sensitive text: the same redaction rules as screen reading apply.

### 6.2 Two routes in the brain (O7)
- The fast model first classifies the request: **chat** (question, small talk, explanation) or **action** (do something on the PC).
- **Chat route:** plain-text answer, no JSON, no 2-sentence cap, written for the ear (short sentences, no lists). It's allowed to ask a follow-up question.
- **Action route:** the existing JSON agent loop, unchanged.
- Rewrite the **persona** section of the system prompt: a warm, calm companion who uses the user's name, says what it's doing in plain words, varies its phrasing, admits uncertainty, and never says "I have executed the action". Add 4–5 example exchanges that show the tone.

### 6.3 User profile (O8, should-have)
- A small local JSON file next to `settings.json`: name, preferred language, speaking speed, reply length, contacts ("Mom = …"), favourite sites, frequent folders, and free-form "likes" ("prefers short answers", "studies electronics at NUST").
- The brain gets the profile on every request and can propose additions ("Should I remember that your assignment folder is …?"). It's saved **only after the user says yes**.
- "What do you remember about me?" reads it back. "Forget that" / "forget everything" removes entries. It stays on the PC.

### 6.4 Turn-taking (O9, should-have)
- When Inzwi ends on a question, re-open the mic for ~5 s after it finishes speaking (with the listening earcon), so the user can just answer.
- Barge-in already exists (the hotkey cuts speech off). Keep it.

---

## 7. Schedule to the deadline

| When | Work | Exit check |
|---|---|---|
| **Fri 5 Dec (rest of day)** | A: capture fix (ring buffer, tail, VAD, normalise) + record the 40-clip benchmark set + benchmark script | Benchmark runs; first-word clipping gone |
| **Sat 6 Dec AM** | A: faster-whisper English + initial prompt; Shona online/local race; Kokoro English voice; sentence streaming; instant acks | O1, O3 measured green; O2 measured online |
| **Sat 6 Dec PM** | B: language bridge (CAIMEx translate + NLLB offline), name protection, content passthrough | Shona demo turn works end to end; O4 |
| **Sun 7 Dec AM** | C: three modes, health check, offline command set (reusing intents), Shona closed-vocab offline | Wi-Fi-off run of the command set; O5 |
| **Sun 7 Dec PM** | D: conversation memory + chat route + persona rewrite (profile if time) | O6, O7; follow-up "open it" works |
| **Sun 7 Dec night** | **Feature freeze.** Full demo rehearsal x3, online and with Wi-Fi off. Fix only crashes. | Demo script passes 3 times in a row |
| **Mon 8 Dec AM** | README / prompt-engineering log update, pitch rehearsal, submit before 14:00 | Submitted |

If anything slips, cut from the bottom: profile (O8) → follow-up listening (O9) → Shona offline closed-vocab → offline NLLB (fall back to "Shona needs internet; continuing in English").

### Working with the other session
- The other session currently owns **speech** (`voice_io.py`, `offline_stt.py`, `main.py`, `contracts.py` and their tests have uncommitted edits). Workstream A belongs to it. Hand it this file and §3 as its brief.
- Workstreams B, C and D touch `prompts.py`, `intents.py`, `caimex_client.py`, `agent.py`, plus new modules (`translate.py`, `memory.py`, `profile.py`, `offline_commands.py`). They can run in parallel **once A's changes are committed**, because `main.py` is the shared wiring point. Only one session edits `main.py` and `contracts.py` at a time.
- Every workstream adds tests in the existing mocked style and keeps `pytest` green.

---

## 8. After the hackathon (the full VoiceGuide vision)
In rough order of value:
1. **Web search & news** for the companion: fetch results/headlines locally, summarise with CAIMEx, cite the source by name.
2. **File management**: search the whole disk (Windows Search index), move/copy/rename/organise, with confirmation for anything destructive.
3. **Word workflow**: dictate, read back, edit by voice ("change the last sentence to…"), save with a spoken location. Use COM automation (more reliable than clicking).
4. **Gmail compose & send**: draft → read aloud → approve → send (Safety Lock), using the Gmail API where possible and the browser otherwise.
5. **Downloads & multi-app workflows** (the MikroC example), with a raised step cap and spoken progress.
6. **Local small LLM** for offline free-form understanding, once a model is benchmarked as fast and reliable enough on this CPU.
7. **Wake word**, Ndebele offline speech, a custom Shona TTS voice, and native-speaker review of all phrase tables.

---

## 9. Decisions needed from the user
1. ~~Accept per-language routing?~~ **Decided 2026-12-05: yes.** English speech is local-first; Shona STT is online-first (CAIMEx raced against local Whisper-sna, closed-vocabulary matching when offline).
2. **Kokoro for the English voice** (Apache-2.0, +~300 MB download)? The plan assumes yes, subject to the benchmark.
3. **NLLB for offline translation** (CC-BY-NC, ~600 MB)? Fine for a hackathon prototype; for a commercial product it would need replacing (same as MMS-TTS).
4. **Who records the 40 benchmark clips**, and on which laptop will the demo run? The numbers only mean something on the demo machine and mic.
