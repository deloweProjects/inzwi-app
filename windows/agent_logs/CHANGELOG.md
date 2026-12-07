# Inzwi Changelog

Append-only. Newest entries at the bottom. Format:
`## YYYY-MM-DD HH:MM CAT — <Agent> — <branch>` followed by bullet points.

---

## 2026-12-05 CAT — Local Lead Agent — main
- Bootstrapped modular repo per `INZWI_AGENT_SPEC.md` (renamed from `inzwi_coding_agent_master_spec.md`).
- Added `.gitignore`, `.env.example`, `requirements.txt`.
- LOCKED `src/contracts.py`: `LanguageMode`, `ModelTier` (`FAST="fast"`, `REASONING="deep"`), `RiskLevel`,
  `UIElement`, `ActionPlan`, `HUDState`, plus `ScreenSnapshot`, `ExecutionResult`, shared constants
  (`ACTIONS`, `SENSITIVE_KEYWORDS`, `HIGH_RISK_KEYWORDS`, limits, HUD labels, disclaimer) and `Protocol`
  interfaces `Brain`, `Voice`, `Reader`, `Actor`, `Display`.
- Note: `UIElement.id` / `ActionPlan.element_id` are **strings** (`"0"`, `"1"`, …). The LLM JSON may return an
  int `element_id`; `CaimexClient.parse_plan()` must normalize it to `str`.
- Note: `ActionPlan.text_input` ↔ JSON `text_to_type`; `ActionPlan.reason` ↔ JSON `risk_reason`.
- Stubbed all module APIs (`NotImplementedError`) and test files (module-level skip).
- Handoff: Cloud Agent → `feat/cloud-brain`, Local Agent → `feat/local-windows`. See `AGENTS_PROTOCOL.md`.

## 2026-12-04 23:31 CAT — Local Agent — feat/local-windows
- **Files changed:** `src/screen_reader.py`, `src/executor.py`, `src/hud.py`, `tests/test_os_automation.py`,
  `tests/test_hud.py`, `agent_logs/TASKS.md`, `agent_logs/CHANGELOG.md`. `src/contracts.py` untouched.
- `ScreenReader`: foreground-window tracking via Win32 (ignores `ignore_hwnds` **and any window owned by the
  Inzwi process**, so the HUD/overlay are never read); depth ≤ 10 walk with a 4,000-node budget; keeps visible
  interactive controls first (button, link, edit, checkbox, radio, combo, menu item, tab, split button), then
  non-empty `TextControl`s; cap 50, ids `"0".."49"`, id → live control map; page text ≤ 2,500 chars built only
  from non-sensitive names. Never raises. Optional `root_provider=` ctor arg for tests; `window_control()` helper.
- Privacy mask: `IsPassword` or name/automation-id matching `SENSITIVE_KEYWORDS` (+ `cvc`, `passcode`,
  `card number`, `credit card`, `security code`). Short keywords (`pin`, `otp`, `cvv`) must start a word, so
  "Shopping"/"Spinner" are not flagged. Sensitive elements get `is_sensitive=True` and name
  `"<KEYWORD> field: [REDACTED_SENSITIVE_FIELD]"` — the raw name is never echoed (it can contain the value).
  Values (ValuePattern) are never read at all.
- `Executor`: Safety Lock = `plan.risk == HIGH` OR `HIGH_RISK_KEYWORDS` in target name → holds plan in
  `pending`, returns `blocked_by_safety_lock=True` with a "Say Confirm… or Cancel" message, touches nothing.
  `confirm_pending()` runs it; `cancel_pending()` drops it. click (mouse click → Invoke fallback), type
  (ValuePattern → SendKeys fallback, text never logged), scroll_up/down (element or window, 5 wheel ticks),
  summarize/speak_only no-ops. Aliases: `scroll`→`scroll_down`, `read_only`→`speak_only`. Unknown actions /
  hallucinated ids → `executed=False`. Every action logs `[action]` / `[safety-lock]` lines.
- Yellow 4 px click-through overlay for 500 ms before click/type (Qt, marshalled to the GUI thread; just logs
  if no QApplication). Optional `highlighter=` / `app_launcher=` ctor args (tests).
- `InzwiHUD` (PySide6): frameless always-on-top bottom-centre bar, draggable. Big PTT button (press/release) +
  Ctrl+Space while focused, optional system-wide `enable_global_hotkey()` (`keyboard` pkg); status; model badge
  (`CAIMEx Fast` cyan / `CAIMEx Deep` purple); language pill `AUTO | EN | Shona | Ndebele`; transcript / reply /
  error lines; text box + Send (Enter works); amber/red Safety Lock bar with CONFIRM / CANCEL, shown whenever
  `state.pending_confirmation` is set; footer disclaimer. `update`/`show_safety_lock`/`hide_safety_lock` are
  thread-safe (queued signals). Callback exceptions are logged, never crash. Preview: `python -m src.hud`.
- **Tests:** `pytest` → 57 passed, 1 skipped (`test_brain_voice.py`, Cloud Agent stub). HUD tests run headless
  (`QT_QPA_PLATFORM=offscreen`). Live smoke: `ScreenReader().capture()` read a real foreground window.
- **Integration notes for `main.py`:**
  - HUD callbacks fire on the GUI thread — run STT / CAIMEx / `Executor.execute` in a worker thread, then call
    `hud.update(state)` from there (safe).
  - Create `InzwiHUD()` (it creates the QApplication) **before** the first `Executor.execute` so the yellow
    overlay can attach; call `reader.add_ignored_hwnd(hud.hwnd())` and poll
    `reader.remember_foreground_window()` every ~250 ms with a QTimer so focus on the HUD never hides the target.
  - On `blocked_by_safety_lock`: set `state.pending_confirmation = plan`, status `"Safety Lock"`, speak
    `result.message`; CONFIRM → `executor.confirm_pending()`, CANCEL → `executor.cancel_pending()` and clear it.
  - Call `hud.enable_global_hotkey()` for system-wide Ctrl+Space; then `hud.app.exec()`.
- **CONTRACT CHANGE REQUEST:** add `"open_app"` to `contracts.ACTIONS` (requested by the task brief). Executor
  already supports it behind an allowlist (`APP_ALLOWLIST`: notepad, calculator, edge, chrome, explorer, word,
  excel, settings, …) using `ActionPlan.text_input` as the app name; arbitrary commands are refused.
- **Note:** contract `SENSITIVE_KEYWORDS` lacks `card`/`cvc`; extended locally in `screen_reader.py`. Consider
  adding them to the contract at integration.

## 2026-12-05 01:04 CAT — Cloud Agent — feat/cloud-brain
- **Files changed:** `src/prompts.py`, `src/caimex_client.py`, `src/voice_io.py`, `tests/test_brain_voice.py`,
  `agent_logs/TASKS.md`, `agent_logs/CHANGELOG.md`. `src/contracts.py` untouched.
- **Tests:** `pytest tests/test_brain_voice.py` → 82 passed (all CAIMEx calls mocked; no network/mic/speaker).
  Full `pytest` → 82 passed, 2 skipped (Local Agent stubs).
- `prompts.py`: Inzwi system prompt (JSON-only, no hallucinated ids, redacted-field rule), schema, Safety Lock
  rules (EN/SN/ND keywords), per-`LanguageMode` rules, voice-switch rules, FAST/DEEP brevity rules, few-shot
  examples. Deterministic helpers: `detect_language_switch()`, `detect_language()`, `resolve_reply_language()`,
  `is_high_risk_text()`, plus localized `SWITCH_CONFIRMATIONS` / `OFFLINE_REPLIES` / `NOT_FOUND_REPLIES`.
- `caimex_client.py`: `CaimexClient` (openai SDK → `CAIMEX_BASE_URL`), `choose_tier()` keyword router,
  `plan()` with JSON mode, `routing_policy` in `extra_body` for `caimex/*` models, fallback chain
  (tier model → `CAIMEX_<TIER>_FALLBACK_MODELS` → other tier). Robust JSON recovery (fences, prose,
  trailing commas, single quotes, truncation). Grounding: unknown `element_id` → `speak_only`. Risk is
  LLM flag OR deterministic keyword check on element name/user text (only ever raised). Never raises.
  `python -m src.caimex_client` runs a live smoke test.
- `voice_io.py`: `VoiceIO` mic capture via `sounddevice.InputStream` → WAV (stdlib `wave`, scipy not needed),
  CAIMEx STT with **no** `language=` (auto-detect), CAIMEx TTS → `edge-tts` fallback
  (`en-ZA-LeahNeural` for EN, `zu-ZA-ThandoNeural` for SN/ND; AUTO picks by detecting the reply text),
  pygame playback via temp file, synthesized startup/warning/ok chimes (no asset files). All hardware
  deps lazy-imported and injectable (`player`, `edge_tts_synth`, `recorder_backend`).
- **Notes for Local Agent / `main.py` wiring:**
  - `brain = CaimexClient(); voice = VoiceIO(brain.openai)` — share the one openai client. `brain.openai`
    may be `None` without a key; both classes still work (offline replies, edge-tts).
  - Set `state.active_model_tier = brain.choose_tier(text)` *before* `plan()` so the HUD badge lights
    up while thinking; after `plan()` use `plan.model_tier` (it reflects a cross-tier fallback).
  - If `plan.new_language` is not None → update `state.language_mode` and speak `plan.reply` with the
    **new** mode. Language switching works offline too (local confirmation plan).
  - `plan.risk == RiskLevel.HIGH` already includes a keyword check on user text + element name; the
    executor's own gate can stay as the second layer.
  - `voice.speak()` and `play_chime()` block until playback ends — call them off the Qt UI thread.
  - Optional new env vars (not in `.env.example`, change on `main` if wanted): `CAIMEX_FAST_FALLBACK_MODELS`,
    `CAIMEX_REASONING_FALLBACK_MODELS` (comma lists), `CAIMEX_FAST_TIMEOUT` (12s), `CAIMEX_REASONING_TIMEOUT` (30s).
  - `.env.example` placeholder STT/TTS model names must be replaced with real CAIMEx model ids
    (code defaults: `whisper-1` / `tts-1` if unset).
- Blocker: live CAIMEx smoke test not run (no API key in the cloud environment).

## 2026-12-05 01:50 CAT — Lead Integrator — main
- **Merged** `feat/local-windows` then `feat/cloud-brain` into `main` (`--no-ff`). Only conflict: `CHANGELOG.md`,
  resolved by keeping both entries. `TASKS.md` auto-merged (union of ticks).
- **Contract changes applied** (`src/contracts.py`): `"open_app"` added to `ACTIONS`; `"cvc"` and `"card"` added to
  `SENSITIVE_KEYWORDS`. Knock-on fixes so all modules agree:
  - `prompts.py`: schema lists `open_app`; new rule 5b (app name goes in `text_to_type`).
  - `caimex_client.py`: `parse_plan` keeps `text_input` for `open_app` (it was nulled for every non-`type`
    action) and forces `element_id=None`; missing app name → `speak_only`.
  - `screen_reader.py`: `card` is a whole-word match so "Cards" / "Discard" are not masked; `Card`,
    `Card number`, `cardNumber` are.
- **`src/main.py` wired** (`InzwiApp`): HUD created first (owns QApplication + highlight overlay); single serial
  worker thread for STT → capture → CAIMEx → execute → TTS; 250 ms QTimer foreground tracker caches the last
  non-Inzwi hwnd/title (HUD hwnd also registered as ignored); text box and PTT share `handle_command`.
  Safety Lock: blocked result → `state.pending_confirmation`, warning chime, spoken prompt; HUD CONFIRM/CANCEL or
  the next utterance answers it (confirm words EN/SN/ND: yes, confirm, hongu, ehe, yebo, …; anything else
  cancels; the answer never goes to the LLM). Language: pill → state (passed to every `plan()`) + spoken
  confirmation in the new language; `plan.new_language` → state → pill. Model badge set from `choose_tier()`
  while thinking, then from `plan.model_tier`. High-risk `speak_only` plans are never locked (nothing to run).
  Every worker job is guarded: errors → status Error + spoken fallback, never a crash. Missing API key → HUD
  shows an offline-mode warning. Global Ctrl+Space hotkey enabled; startup chime + "Inzwi is ready…".
- **Tests:** new `tests/test_main.py` (29 tests: pipeline, PTT, Safety Lock confirm/cancel by button and voice,
  language sync both ways, open_app, contract updates, error resilience). Full `.venv\Scripts\pytest` →
  **168 passed**.
- **Live checks:** `python -m src.caimex_client` → OK. App launches and idles cleanly. Live text pipeline against
  Chrome: answered "what window is this?", "switch to Shona" flipped the language to SN, "click the close button"
  → Safety Lock held → Cancel, nothing clicked.
- **Open:** `.env` `CAIMEX_STT_MODEL` / `CAIMEX_TTS_MODEL` are still placeholders → voice input returns "didn't
  catch that" and TTS uses the edge-tts fallback until real model ids are set. Safety Lock prompt is English in
  SN/ND modes. README (§13) not written yet.

## 2026-12-05 02:05 CAT — Lead Integrator — main
- Localized the Safety Lock flow for Shona / Ndebele. `prompts.py`: `SAFETY_LOCK_ASK`, `SAFETY_LOCK_FALLBACK`,
  `CANCELLED_REPLIES`, `CONFIRMED_REPLIES`, `NOT_HEARD_REPLIES`, and `safety_lock_prompt()`.
- `main.py`: the reply language is the locked mode, or in AUTO it's detected from the user's command. In SN/ND
  the spoken question is "Safety Lock: <model's description in that language> <localized Confirm/Cancel ask>"
  (falls back to a localized phrase naming the target). EN keeps the executor's exact message. The language is
  remembered while the lock is held, so the Done / Cancelled answer uses the same language even if the user
  answers "hongu" / "yebo". "Didn't catch that" is localized too.
- Tests: +5 in `tests/test_main.py` → **173 passed**. Live CAIMEx check: SN and ND lock prompts and
  cancellations spoken correctly against Chrome.
- Note: the translations are my own drafts. Have a native speaker review them before the demo.

## 2026-12-05 02:30 CAT — Lead Integrator — main
- **Speech models:** queried `GET /v1/models` (152 models). Benchmarked the TTS candidates with short EN/SN clips
  (`languages-lab-tts-large-1.3`, `gpt-4o-mini-tts`, `voxtral-mini-tts-3`, `tts-1`; `tts` returned non-WAV) and
  the STT candidates (`languages-lab-stt-large-1.3`, `gpt-4o-transcribe`, `gpt-4o-mini-transcribe`, `whisper-1`,
  `stt`; `voxtral-small-transcribe-3` → HTTP 400) on clips from two different TTS voices.
  `languages-lab-stt-large-1.3` was the only one to transcribe both Shona clips perfectly ("Pfupikisa peji iri
  ndapota", ~2.5 s). Ndebele was mixed for every model (the generic `stt` router got one Ndebele clip exactly).
  → `.env` (not committed) and `.env.example`: `CAIMEX_STT_MODEL=languages-lab-stt-large-1.3`,
  `CAIMEX_TTS_MODEL=languages-lab-tts-large-1.3` (MP3 in ~1.5–2 s, accepts `voice=alloy`). Verified through
  `VoiceIO.synthesize()` (source=caimex) and `VoiceIO.transcribe()` → "switch to Shona."
- **Merged `docs/hackathon-pack`** (README.md, docs/PROMPT_ENGINEERING_LOG.md, docs/DEMO_SCRIPT.md). New files
  only, no conflicts. Note for the Cloud Agent: README's env table lists the code defaults (`whisper-1`/`tts-1`); the
  recommended values are now the `languages-lab` models above.
- Tests: `.venv\Scripts\pytest` → **173 passed**.

## 2026-12-05 03:05 CAT — Lead Integrator — main
- **Contract change:** `LanguageMode.AUTO` removed (EN / SN / ND, default EN). New actions `open_url`, `press_key`,
  `wait`, `look`; `ActionPlan.done` / `press_enter`; `TERMINAL_ACTIONS`, `MAX_AGENT_STEPS = 6`.
- **New modules:**
  - `agent.py`: multi-step loop with history, vision fallback and Safety Lock.
  - `desktop.py`: app allowlist, Chrome omnibox, reload-button load wait, screenshots.
  - `intents.py`: language switch, mail, and open intents.
  - `settings.py`: `%APPDATA%\Inzwi\settings.json`.
- **voice_io:**
  - Interruptible playback (`stop_speaking`) and earcons (listening, working, done, error) at low volume.
  - `list_input_devices` / `set_input_device` switch mics live and restart the stream if it is recording.
  - `warm_up()`.
- **screen_reader:**
  - Deep web-document walk, with page content first.
  - Retries while the document is empty.
  - `last_rows` collects DataItem/ListItem rows, used for Gmail.
  - `set_target`.
- **hud:**
  - AAA palette with an 18pt minimum.
  - Two-row layout so labels never clip.
  - ⚙ Settings dialog.
- **main:** barge-in by generation counter, intent routing, the agent loop with "Working · step N/6", and restart/quit.
- **Tests:** **276 passed**, including the language lock, mic listing and switching, the multi-step Chrome flow, Gmail, barge-in, and a no-clipping test.
- **Live checks:**
  - UIA smoke 8/8.
  - "Open Chrome, go to google.com, search for Bulawayo weather, and tell me what you see": 3 steps in about 20 s, and it spoke the real conditions.
  - Gmail: read the unread rows and gave a 3-sentence summary.
  - Barge-in stopped TTS in about 21 ms.
  - `python -m src.main` ran for 14 s with no errors.
- **Notes:**
  - `Pillow` was added to requirements.txt.
  - The Windows default input on the dev laptop is "CABLE Output (VB-Audio Virtual Cable)". Pick the real microphone in ⚙ Settings.

## 2026-12-05 — MCP tools (main)
- **contracts:** new action `mcp_call`; `ActionPlan.tool = {"name": "<server>__<tool>", "args": {...}}`.
- **src/mcp_hub.py:** starts the stdio MCP servers in `mcp_servers.json` (or `%APPDATA%\Inzwi\mcp_servers.json`) on a background thread. `INZWI_MCP=0` turns it off.
- **Enabled by default:** `files` (filesystem: Documents, Downloads, Desktop), `web` (mcp-server-fetch), `time` (mcp-server-time, Africa/Harare). **Off by default:** `memory`, `browser` (Playwright), `windows` (Windows-MCP).
- **Safety Lock:** any tool that is not read-only (`write_file`, `move_file`, ...) is held until the user says Confirm.
- **Brain:** the system prompt lists the connected tools, and the tool result comes back in `history`.
- **Tests:** tests/test_mcp.py uses a real stdio fake server. 533 passed.
- **Live checks:** files, fetch and time each returned real results. The live CAIMEx run was blocked by 402 (budget).
