# providers: which AI model does each job

Every job Inzwi needs a model for is a **task**: quick chat, deep thinking, seeing (vision),
listening (speech to text), speaking (text to speech), translating and web search. This module
decides which provider and model serves each task, opens the connections, and keeps a breaker per
provider. May import: **core**. Used by: **brain** (directly) and the app layer (`main.py`), which
passes speech and sight the client and model for their tasks.

```
providers/
  tasks.py     Task: chat_fast, chat_deep, vision, stt, tts, translate, search; parse_task()
  catalog.py   PROVIDERS (caimex, openai, openrouter, ollama: what each can do) and
               OFFLINE_ENGINES (the on-device engines per task, owned by speech, sight and brain)
  profile.py   load_profile(): auto or custom, from .env and providers.json; never raises
  connect.py   open_client(): an OpenAI-compatible client, kept alive between turns
  hub.py       Providers: route(task), client(task), model(task), breaker(task), describe();
               set_mode / set_online / clear_online / set_offline / reset (checked, saved, announced
               through on_change); offline_chat() for the local model
  account.py   the Inzwi account (phone number, no password): AccountClient (sign up, balance,
               EcoCash / OneMoney top-ups), amounts, Zimbabwe numbers (normalize_zw, digits_from_speech,
               wallet), check_key(), use_account() (the token becomes the CAIMEx key, the account
               server's /v1 the gateway). Same design as Android: android/docs/ACCOUNTS.md
  settings_view.py  settings_state() / apply_settings(): the model settings as plain data for the ui
```

## Auto (the default) and custom

- **auto**: every online task uses **CAIMEx** with one key (`CAIMEX_API_KEY`). Chat and vision use
  `caimex/auto`, so CAIMEx picks the model for each request. The older `CAIMEX_*_MODEL` settings in
  `.env` still pin a model if you set them.
- **Speaking has two models on CAIMEx:** `CAIMEX_TTS_MODEL` for English and `CAIMEX_TTS_NATIVE_MODEL`
  (default `languages-lab-tts-large-1.3`) for Shona and Ndebele text. The second is the TTS choice's
  `native_model` option; a custom CAIMEx speaking pick keeps it. Another provider's voice speaks
  every language with its one model.
- **custom**: pick a provider and model per task in `providers.json` (project root, or the path in
  `INZWI_PROVIDERS_FILE`). Tasks you leave out stay on CAIMEx. `INZWI_MODELS=auto|custom` in `.env`
  overrides the file's mode.

```json
{"mode": "custom",
 "online":  {"vision":    {"provider": "openai", "model": "gpt-4.1-mini"},
             "chat_deep": {"provider": "openrouter", "model": "anthropic/claude-sonnet-4.5"},
             "translate": "ollama"},
 "offline": {"tts": "sapi"},
 "providers": {"mylab": {"base_url": "https://lab.example/v1", "key_env": "MYLAB_KEY",
                         "tasks": ["chat_fast", "vision"]}}}
```

Each provider's key comes from its own setting in `.env` (`OPENAI_API_KEY`, `OPENROUTER_API_KEY`;
Ollama runs on this computer and needs none). Keys are never written to logs.

## Out of credit or busy?

**A key that changes while Inzwi runs** (an Inzwi account made, a key pasted): `Providers.reconnect("caimex")`
drops the old connection and tells every listener, so the brain, speech and sight use the new key on
the next request.

`credit.py`: `CreditCheck`. CAIMEx answers HTTP 402 "Budget limit reached (too many concurrent
requests)" both when the money is gone and when too many requests run at once. On a 402 (or a
quota / credit message) the brain asks CAIMEx's free `GET /v1/key` endpoint (`can_spend`,
`workspace_budget_reached`, `remaining`, `limit_remaining`; it costs nothing). If that endpoint says
the money is gone, Inzwi switches to offline mode, says so kindly with what still works, and goes
back online by itself once the endpoint says it can spend again. If it says the key can spend,
the 402 just means busy. If it can't tell, only explicit words count ("insufficient_quota",
"credit balance is too low"). Answers are cached for 20 s, and the key is never logged.

## Rules

1. **Nobody else connects.** Brain, speech and sight never read `CAIMEX_*` settings or open a client
   themselves; they ask `Providers` (or are handed what it chose).
2. **A bad setting never breaks Inzwi.** An unknown provider, a provider that can't do the task
   (OpenRouter has no speech), or a pick with no model is dropped with a plain warning, and that
   task keeps CAIMEx. A missing key leaves only that provider unavailable.
3. **CAIMEx's own request fields only go to CAIMEx.** Routing policy, gateway retry, fallback
   models, session id, and the hedge and busy-fallback model names are sent only when the task's
   provider is a router (`ProviderSpec.router`); other providers reject unknown fields.
4. **One breaker per provider.** CAIMEx keeps `core.netstate.CAIMEX`, so everything that already
   watches it is unchanged; other providers get their own.

## Offline

`OFFLINE_ENGINES` lists the on-device engines per task: Whisper for listening; Kokoro, MMS and the
Windows voice for speaking; Windows OCR and the object finder for seeing (both always used, they do
different jobs); and for chat, instant commands only, or commands plus a **local model** (Ollama).
The user picks the offline voice and offline chat (`SELECTABLE_OFFLINE`):

- **Offline voice**: speech moves the picked voice to the front of its list (`VoiceIO.voice_pick`).
- **Offline chat with a local model**: when CAIMEx can't be reached, the brain asks the local model
  (`Providers.offline_chat()`) instead of saying "I couldn't reach CAIMEx". It only talks: it can't
  use the internet or control the computer, and says so. Needs Ollama running with the model pulled
  (`ollama pull llama3.2`).

## Changing models while Inzwi runs

Every change is checked first (a refused pick changes nothing and says why, e.g. "Add
OPENAI_API_KEY to the .env file"), saved to `providers.json`, and announced through `on_change`:
the brain re-reads its models and clients, and `main.py` hands speech and sight their new
connections. Three ways to change them:

| By voice (brain offline commands; words in `language/model_commands.py`) | Does |
|---|---|
| "What models are you using?" | says the setup and what you can say next |
| "Use OpenAI for seeing", "Use OpenAI for deep thinking with gpt-4.1" | your pick for one job (custom mode) |
| "Let CAIMEx choose" / "Use my models again" | auto / custom (your picks are kept) |
| "Reset the models" | everything back to the defaults |
| "Use the Windows voice" / "natural" / "Meta" | offline voice |
| "Use a local model when offline" / "Stop using the local model" | offline chat |

**In the settings screen** (for a sighted helper): an "AI models" section with who chooses
(automatic or your own), a provider and model per job, the offline voice and offline chat, and
Save. **In `providers.json`**, by hand, as above.

**Not done yet:** the voice commands are English only (Shona and Ndebele words welcome in
`language/model_commands.py`).

**Tests:** `tests/test_providers.py`.
