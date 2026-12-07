# Inzwi — CAIMEx Prompt Engineering Log

This log explains how Inzwi uses CAIMEx and why each prompt decision was made. All code references are to
`src/core/prompts.py` and `src/caimex_client.py`. The shared types live in `src/core/contracts.py`.

**Design rule:** *The LLM decides; code verifies.* Every safety-critical property is stated in the prompt
**and** enforced again in Python, so one bad completion can never produce a wrong click.

---

## 1. One request, end to end

```text
user speech ──STT (no language lock)──▶ user_text
                                          │
     choose_tier(user_text) ──▶ FAST | REASONING          (pure Python, ~0 ms, no tokens)
                                          │
     build_system_prompt(language_mode, tier)              (identity + schema + safety +
     build_user_message(user_text, snapshot, mode)          language + tier + few-shot)
                                          │
     chat.completions.create(model, response_format=json_object,
                             extra_body={"routing_policy": ...}, timeout)
                                          │  failure / bad JSON → next model in the chain
     extract_json → _parse_strict → ActionPlan               (validation + grounding + risk)
                                          │
     _apply_switch_backstop                                  (language switch guaranteed)
                                          ▼
     ActionPlan{action, element_id, text_input, reply, new_language, risk, model_tier, reason}
```

---

## 2. Strict JSON (`ActionPlan`) prevents hallucinated clicks

### What we ask for

The system prompt (`SYSTEM_PROMPT` + `JSON_SCHEMA_DESCRIPTION`) requires **exactly one JSON object** with
these keys:

```json
{
  "new_language": "auto" | "en" | "sn" | "nd" | null,
  "mode_used": "fast" | "deep",
  "action": "click" | "type" | "summarize" | "speak_only" | "scroll_down" | "scroll_up",
  "element_id": "<id from elements list>" | null,
  "text_to_type": "<text>" | null,
  "risk": "low" | "high",
  "risk_reason": "<short reason>" | null,
  "reply": "<what Inzwi says aloud>"
}
```

We enforce it three ways:

1. **API level:** `response_format={"type": "json_object"}` on every chat completion.
2. **Prompt level:** the hard rules say *"No markdown, no code fences, no text before or after the JSON."*
   Five few-shot examples (English, Shona, Ndebele, a Safety Lock case and an "element not found" case) anchor
   the exact format.
3. **Code level:** `CaimexClient.extract_json()` recovers usable JSON from common model mistakes: code
   fences, text before or after the object, trailing commas, Python-style `'quotes'` / `None` / `True`, and
   output cut off mid-object.

### How grounding works

The screen is sent as a **numbered menu**, not raw HTML (`build_user_message`):

```json
{"user_request": "Click the Apply button",
 "window_title": "NUST e-Learning — Application Form",
 "elements": [{"id": "0", "name": "Apply", "type": "ButtonControl"},
              {"id": "3", "name": "[REDACTED_SENSITIVE_FIELD]", "type": "EditControl"}],
 "page_text": "...≤ 2,500 chars...",
 "language_mode": "auto", "detected_language_hint": "en"}
```

- **Prompt rule 2:** *"NEVER invent elements. `element_id` MUST be one of the ids in the provided list. If
  it is not there, use `speak_only` and tell the user clearly."*
- **Code check (`_parse_strict`):** for `click` and `type`, an `element_id` that is not in the snapshot is
  **rejected**. The plan becomes `speak_only`, with a not-found reply in the user's language
  (`NOT_FOUND_REPLIES`). An integer ID from the model (`0`) is converted to the string `"0"`.
- `type` without `text_to_type` is downgraded. Unknown actions become `speak_only`. `text_to_type` is
  dropped on anything that isn't `type`.
- Sensitive fields are re-masked in `build_user_message` even if the screen reader slipped up, and the prompt
  forbids putting passwords, PINs, CVVs or OTPs in `text_to_type`.

**Result:** the executor only ever receives an element ID that exists on screen right now. The worst a
hallucination can do is make Inzwi say *"I couldn't find that on the screen."*

Tested in `tests/test_brain_voice.py`: `test_hallucinated_element_rejected`, `test_malformed_json_recovered`
(5 broken-JSON variants), `test_garbage_json_retries_next_model_then_recovers`,
`test_unknown_action_and_type_validation`.

---

## 3. Dual-model routing (`FAST` vs `REASONING`) saves latency and tokens

| | `ModelTier.FAST` → HUD **"CAIMEx Fast"** | `ModelTier.REASONING` → HUD **"CAIMEx Deep"** |
|---|---|---|
| Used for | click, press, open, go to, select, type, scroll, find, language switches; *tinya, baya, dzvanya, vhura, cofa, vula* | summarize, explain, read, describe, main/key points, "what is this page", deadlines, requirements, long questions; *pfupikisa, tsanangura, verenga, fingqa, chaza, funda* |
| Model / policy | `CAIMEX_FAST_MODEL`, `routing_policy: latency-first` | `CAIMEX_REASONING_MODEL`, `routing_policy: quality-first` |
| Timeout | 12 s | 30 s |
| Prompt add-on (`TIER_RULES`) | reply ≤ 2 short sentences | 3–4 spoken sentences: what the page is, what it asks, deadlines, required fields |

**Why routing happens in code, not by the LLM:** `choose_tier()` is a regex router that takes about 0 ms.
Asking a model *"which model should I use?"* would add a whole extra round trip to every command. Most
commands in a navigation session are short clicks, so they get the cheapest, fastest path. The expensive model
is used only when the student actually asks for understanding. A language switch is always `FAST`, even if the
sentence also contains a reasoning keyword.

**Token budget:** at most 50 elements (names cut to 120 characters) and at most 2,500 characters of page text
per request. The screen reader drops invisible and decorative nodes before anything reaches the prompt.

**Reliability:** `_attempts()` builds a deduplicated fallback chain:

```text
tier primary  →  CAIMEX_<TIER>_FALLBACK_MODELS (also sent as extra_body.fallback_models)  →  other tier primary
```

A network error, an API error, a timeout, an empty completion or unrecoverable JSON all move on to the next
model. `plan.model_tier` reports the tier that **actually** answered, so the HUD badge is honest. If every
model fails, `plan()` returns a `speak_only` plan with a localized offline message. **It never raises.**

Tested: `test_choose_tier` (12 English, Shona and Ndebele cases), `test_plan_routes_models_and_policies`,
`test_fallback_to_next_model`, `test_fallback_cross_tier_reports_actual_tier`,
`test_all_models_fail_returns_offline_plan`.

---

## 4. Language switching + `AUTO` detection in one prompt

The app keeps one setting, `language_mode ∈ {auto, en, sn, nd}`. Each request's system prompt is built from:

- **`LANGUAGE_RULES[mode]`** — exactly one block, chosen by the current mode:
  - `auto`: *"Detect whether the user spoke English, Shona or Ndebele/isiZulu and reply in THAT same language.
    Ignore small speech-to-text spelling errors."*
  - `en` / `sn` / `nd` (locked): *"Always reply in <language>, even if the request is in another language or
    has speech-to-text quirks. Keep UI element names as they appear on screen."*
- **`LANGUAGE_SWITCH_RULES`** — always included, and it **overrides** the mode for that reply:
  - "switch to Ndebele", "khuluma isiNdebele", "isiZulu" → `"new_language": "nd"`
  - "switch to Shona", "taura chiShona" → `"sn"`
  - "speak English", "taura Chirungu", "khuluma isiNgisi" → `"en"`
  - "auto detect", "detect my language" → `"auto"`
  - **Confirm in the NEW language** (for example *"Sengizakhuluma isiNdebele."*, *"Zvino ndichataura chiShona."*)
  - *"click the English tab" is NOT a switch* (this stops a page element from changing the language by accident).

One prompt therefore handles both explicit switching and auto-detection, with no separate classifier call.

**Code backstops** (all in `prompts.py`):

- `detect_language_switch()` — a regex detector that needs a switch verb before the language name
  (*switch / speak / reply / taura / khuluma / chinja…*) or a bare language name (*"isiNdebele please"*). If the
  user clearly asked to switch but the model left `new_language` as `null`, `_apply_switch_backstop()` forces
  the switch and the localized confirmation.
- **Offline switching:** if CAIMEx can't be reached, the switch is still applied locally with
  `SWITCH_CONFIRMATIONS`. A language-switch demo can't fail because of Wi-Fi.
- `detect_language()` — a keyword heuristic (*ndapota, tinya, chii…* vs *ngicela, cofa, yini…*). It is sent
  as a `detected_language_hint` in `AUTO` mode, used for offline and not-found replies, and used to choose the
  edge-tts voice.
- **STT never locks a language** (`voice_io.transcribe` sends no `language=`), so mixed-language speech
  reaches the model unchanged.

Tested: `test_language_switch_sequence_via_llm` (**AUTO → ND → SN → EN**, checking that each prompt carries
the current mode's rule), `test_language_switch_backstop_when_llm_misses_it`,
`test_language_switch_works_offline`, `test_detect_language_switch` (12 cases, including the "English tab"
negative).

---

## 5. `RiskLevel.HIGH` triggers the Safety Lock

### Prompt (`SAFETY_RULES`)

> Set `"risk": "high"` with a short `"risk_reason"` whenever the action, the target element, or the user's
> intent involves ANY of: submit, delete, remove, erase, pay, payment, confirm payment, confirm purchase, buy,
> checkout, transfer money, send, post, publish, logout / sign out, shutdown / restart, close without saving,
> or any irreversible / financial / data-sharing step — in every language (Shona *tumira, bvisa, bhadhara*;
> Ndebele *thumela, susa, khokha*). … When unsure, choose "high".

When risk is high, the model still picks the action and element, but writes `reply` as a **description of
what will happen** (*"This will submit your application form."*). That sentence becomes the Safety Lock
announcement.

### Code (three layers; the risk level can only go up)

1. **Brain (`_parse_strict`):** for `click`/`type`, `is_high_risk_text(element_name, user_text)` checks
   `HIGH_RISK_KEYWORDS` from `contracts.py` plus extra phrases (confirm purchase, checkout, sign out, and the
   Shona/Ndebele verbs). Matches are word-start only, so *"Payment"* is flagged but *"Display"* is not. If the
   model said `low` and a keyword matches, the plan is raised to `HIGH` with a reason. **A `high` from the model
   is never lowered.**
2. **Executor (Local Agent):** blocks when `plan.risk == HIGH` **or** the target element's name contains a
   risky keyword. It stores the plan as pending and touches nothing.
3. **HUD + voice:** the amber/red Safety Lock bar shows **CONFIRM / CANCEL**, a warning chime plays, and Inzwi
   says *"Safety Lock: This will … Say Confirm to proceed, or Cancel to stop."* Only Confirm (by voice or
   button) runs the action.

Tested: `test_high_risk_escalated_even_if_llm_says_low` (submit, pay, delete),
`test_high_risk_from_user_intent` (*"Send the message"*, *"Confirm purchase"*, *"Tumira fomu"*,
*"Thumela ifomu"*), `test_llm_high_risk_is_never_downgraded`, `test_low_risk_navigation_stays_low`.

---

## 6. Iteration notes (what we changed and why)

| # | Problem we saw while designing | Fix |
|---|---|---|
| 1 | Models wrap JSON in ```` ```json ```` fences or add "Sure! Here is…" | JSON mode + "no fences" rule + `extract_json()` recovery |
| 2 | Models return integer `element_id` while our contract uses strings | Normalize to `str` in the parser and use string IDs in the few-shot examples |
| 3 | "Click the English tab" could be read as a language switch | Added an explicit negative example in `LANGUAGE_SWITCH_RULES`; the regex requires a switch verb |
| 4 | Language switch confirmed in the *old* language | Rule: "confirm IN THE NEW LANGUAGE", backed by `SWITCH_CONFIRMATIONS` |
| 5 | A model might label "Submit" low risk | Code keyword check added; the risk level can only go up |
| 6 | Summaries too long for text-to-speech; navigation replies too wordy | Per-tier brevity rules (`TIER_RULES`) and "no lists or markdown, it is read aloud" |
| 7 | Demo would die if Wi-Fi drops | Fallback chain, localized offline replies, offline language switch, edge-tts fallback |
| 8 | Sensitive field names can contain the value itself | Prompt sends `[REDACTED_SENSITIVE_FIELD]` for any `is_sensitive` element, whatever name the reader provides |

---

## 7. Agentic mode: native tool calling on CAIMEx

**Code:** `src/caimex_agent.py` and `prompts.build_agent_system_prompt`. It is on by default; set `CAIMEX_NATIVE_TOOLS=0` to use the JSON mode instead.

The JSON mode (sections 2 to 6) sends one JSON object per step and re-sends the whole history every time. Agentic mode uses CAIMEx as an agent platform.

**One conversation per request.**
- Each Inzwi action is a typed function tool: `click`, `type_text`, `press_key`, `scroll`, `open_url`, `open_app`, `wait`, `look`, `send_email`, `web_search`, `remember`, `forget`, `speak` and `switch_language`. Each connected MCP tool is one too.
- After each screen action, the model gets a tool result: what happened, then the new screen. It checks its own last step against that result.

**Info tools run in parallel inside the brain.**
- `web_search`, the read-only MCP tools (files, web pages, time) and memory run inside a single `plan()` call, several at once when the model asks for them together. For example, "compare the weather in Harare and Bulawayo" makes two searches in one round.
- These lookups use no screen capture and no agent step. Screen actions go out one at a time to the executor and its Safety Lock.

**Real 2-model routing.**
- CAIMEx ignores `routing_policy` and `fallback_models` when the model is `caimex/auto`. So we name the models, chosen by measurement with `scripts/caimex_probe.py`.
- FAST sends `reasoning_effort: low` and DEEP sends `medium` (mid-priced models: everyday tasks do not need premium thinking). CAIMEx turns this into each provider's own thinking budget.

**Request fields sent to CAIMEx:**

| Field | Why |
|---|---|
| `session_id` (one per request) | Sticky routing and prompt-cache reuse on every step of the same task |
| `retry` `{max_attempts: 2, backoff_ms: 400}` | The gateway retries the same model on 429/5xx before falling back |
| `fallback_models` | Named per tier |
| `parallel_tool_calls: true` | Several lookups in one round |
| `tool_choice: required` | The model must act or speak. On the last step it is forced to `speak` |

**Responses:**
- The `caimex_routing` report gives the model that really served the request. It is logged and stored as `last_model`.
- Gemini thought signatures (`extra_content`) are sent back unchanged.

**Safety is unchanged.**
- Each tool call is mapped onto the same `_parse_strict` validation used by the JSON mode. That covers element grounding, keyword risk escalation, URL and key normalisation, and redaction.
- An MCP tool that changes something is always high risk.

**Fallback.** If tool mode fails on every model, the same request runs again in JSON mode. If that fails too, Inzwi gives an offline reply.

**Tests:** `tests/test_tool_agent.py` covers:
- grounding
- parallel searches
- a multi-step thread in which the tool result carries the new screen
- the Safety Lock on MCP writes
- remember and language switching
- forcing `speak` on the final step
- falling back to JSON mode
- giving a tool reply to every extra call that was skipped

## 8. How to reproduce

```bash
python -m pytest tests/test_brain_voice.py -q   # mocked CAIMEx: routing, switching, risk, JSON recovery
python -m src.caimex_client                     # live CAIMEx JSON smoke test (needs CAIMEX_API_KEY)
python -m pytest tests/test_tool_agent.py -q    # agentic (native tool) mode against a scripted CAIMEx
python scripts/caimex_probe.py                  # live: test candidate models on click / tools / safety
```
