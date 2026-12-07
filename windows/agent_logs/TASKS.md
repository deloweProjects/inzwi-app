# Inzwi Task Board

Legend: `[x]` done · `[ ]` open. Each agent edits only its own section (plus may tick Integration
items it unblocks). Spec references point to `INZWI_AGENT_SPEC.md`.

## Bootstrap (Local Lead, `main`)
- [x] Read spec and create modular repo layout
- [x] `.gitignore`, `.env.example`, `requirements.txt`
- [x] Lock `src/contracts.py` (enums, dataclasses, constants, Protocols)
- [x] Method-signature stubs in every `src/*.py` and test stubs
- [x] `agent_logs/` protocol, task board, changelog
- [x] Git init, GitHub repo, collaborator, feature branches

## Cloud Agent (`feat/cloud-brain`)
- [x] Step 1: `CaimexClient.__init__` from `.env` (`CAIMEX_API_KEY`, `CAIMEX_BASE_URL`, model names) — §4
- [x] Step 1: `smoke_test()` — live JSON chat completion against CAIMEx — §11.1 (implemented + mocked test; run `python -m src.caimex_client` with a real key to verify live)
- [x] Step 3: `prompts.py` — Inzwi system prompt, JSON schema, no-hallucinated-IDs rule, Safety Lock rules, concise speech — §7
- [x] Step 3: Language rules for `auto` / `en` / `sn` / `nd` incl. voice switching & confirm in new language — §5
- [x] Step 3: `build_user_message()` — serialize `ScreenSnapshot` (elements + truncated page text)
- [x] Step 3: `choose_tier()` — FAST for navigation/clicks/language, REASONING for summarize/explain — §4
- [x] Step 3: `plan()` — JSON mode (`response_format=json_object`), routing policies / fallback models, timeouts
- [x] Step 3: `parse_plan()` — validate JSON, reject unknown `element_id` → `speak_only`, map to `ActionPlan`
- [x] Reliability: any network/API/parse error → `speak_only` plan with offline reply, never raise — §10
- [x] Step 5: `VoiceIO` mic recording to WAV (`sounddevice` + `scipy`) for Ctrl+Space PTT
- [x] Step 5: CAIMEx STT with no locked language (auto-detect) — §4
- [x] Step 5: CAIMEx TTS + `edge-tts` fallback (`en-ZA-LeahNeural`, `zu-ZA-ThandoNeural`) + playback — §4
- [x] Step 5: Startup / warning / ok chimes
- [x] Tests: `tests/test_brain_voice.py` (tier routing, JSON parsing/validation, hallucinated ID, offline fallback — mocked API)
- [ ] Live verification: run `python -m src.caimex_client` with a real `CAIMEX_API_KEY` and set real `CAIMEX_STT_MODEL` / `CAIMEX_TTS_MODEL` names (no key in cloud env)

## Local Agent (`feat/local-windows`)
- [x] Step 2: `ScreenReader` foreground window capture, ignoring Inzwi's own HWNDs; last non-Inzwi window tracking — §6, §10
- [x] Step 2: Tree traversal (depth ≤ 10), visible useful controls only, IDs `"0".."49"`, id → control map — §6
- [x] Step 2: Password/sensitive masking (`IsPassword`, password/pin/cvv/secret/otp) → `[REDACTED_SENSITIVE_FIELD]` — §6
- [x] Step 2: Cap 50 elements, page text ≤ 2,500 chars — §6
- [x] Step 4: `Executor` click / type / scroll_up / scroll_down via uiautomation — §8
- [x] Step 4: Yellow 4px highlight overlay for 500 ms before acting — §8
- [x] Step 4: Safety Lock gate = LLM `risk == high` OR keyword check; hold pending; confirm / cancel — §8
- [x] Step 6: `InzwiHUD` frameless always-on-top bottom-center high-contrast bar — §9
- [x] Step 6: Hold-to-speak button with Listening / Thinking / Ready states — §9
- [x] Step 6: Backup text input + Send — §9
- [x] Step 6: Live transcript & reply display — §9
- [x] Step 6: Model badge (`CAIMEx Fast` blue/green, `CAIMEx Deep` purple) — §9
- [x] Step 6: Language pill `AUTO | EN | SN | ND` (clickable) — §9
- [x] Step 6: Amber/red Safety Lock bar with CONFIRM / CANCEL — §9
- [x] Step 6: Footer disclaimer — §9
- [x] Step 6: Thread-safe `update(state)` (Qt signals) — §9
- [x] Tests: `tests/test_os_automation.py` (sensitive detection, filter cap, risk gate — mocked controls)
- [x] Tests: `tests/test_hud.py` (state rendering, language pill, safety lock show/hide)

- [x] Discovered: `main.py` should poll `ScreenReader.remember_foreground_window()` every ~250 ms (QTimer) and register `hud.hwnd()` via `add_ignored_hwnd`
- [x] Discovered: contract change request for `open_app` action (see CHANGELOG)

## Final Integration (`main`)
- [x] Live check: `python -m src.caimex_client` OK; text pipeline live vs. Chrome (read, switch to Shona, Safety Lock on Close -> Cancel)
- [x] Set real `CAIMEX_STT_MODEL` / `CAIMEX_TTS_MODEL` (`languages-lab-*-large-1.3`) in `.env` + `.env.example`
- [x] Merge `docs/hackathon-pack` (README, PROMPT_ENGINEERING_LOG, DEMO_SCRIPT)
- [ ] Live mic + click + Shona/Ndebele test on the demo laptop (user)
- [x] Localize the Safety Lock prompt for SN/ND (+ cancel / done / not-heard phrases)
- [ ] Native-speaker review of the new Shona / Ndebele Safety Lock phrases in `prompts.py`
- [x] Merge `feat/local-windows`, then `feat/cloud-brain`
- [x] Apply approved contract change requests from `CHANGELOG.md`
- [x] Wire `src/main.py`: HUD ↔ VoiceIO ↔ ScreenReader ↔ CaimexClient ↔ Executor; global Ctrl+Space hotkey
- [x] Startup chime + "Inzwi is ready. Hold Control-Space to talk." — §2
- [x] Voice commands "Confirm"/"Yes" and "Cancel"/"No" route to Safety Lock — §8
- [x] Spoken error fallbacks everywhere, never crash on demo — §10
- [ ] `README.md` (setup, prompt engineering, limitations, 3-phase roadmap) — §13
- [ ] Step 7: Golden path — Summarize (Deep) — §12
- [ ] Step 7: Golden path — Navigate & click Apply (Fast + yellow box) — §12
- [ ] Step 7: Golden path — "Submit the form" → Safety Lock → Cancel — §12
- [ ] Step 7: Golden path — Switch to Ndebele/Shona, pill updates, confirms in new language — §12

## Upgrade: agent loop, AAA UI, settings, quick launch (`main`)
- [x] Drop `Auto` language mode: explicit EN / SN / ND, default English; voice switch + Settings selector (persisted)
- [x] NVDA-style multi-step loop `src/agent.py` (Plan → Act → Observe → Verify → Speak, ≤ 6 steps)
- [x] `src/desktop.py`: allowlisted app launch/focus, Chrome omnibox via UIA, page-load detection, screenshots
- [x] Vision fallback (`CaimexClient.describe_image`) when UIA text is sparse; `look` action
- [x] Speech barge-in (hotkey / new input stops TTS and cancels stale jobs) + subtle earcons
- [x] WCAG AAA HUD (#000 / #FFF / #FFD600 / #00E5FF, ≥ 18pt) + ⚙ Settings (mic, language, quick launch, restart, quit)
- [x] Quick-launch intents: Gmail unread summary, Chrome, YouTube, WhatsApp Web, Windows Settings
- [x] `scripts/live_smoke.py` (`--uia`, default full agent flow, `--mail`)
- [ ] User: pick the real microphone in ⚙ Settings (Windows default input is the VB-Audio virtual cable)
