# providers

Which AI model does each job and the connection to it. CAIMEx by default; switchable per task. Nobody else reads `CAIMEX_*` settings or opens a connection.

| File | Public API |
|---|---|
| `Catalog.kt` | `Task`, `ProviderSpec`, `Catalog` (CAIMEx, OpenAI, OpenRouter, Ollama and CAIMEx's per-task defaults), `ProviderProfile` (`route(task)`, `use(provider, task, model)`, `useAuto`, `reset`, `describe`) |
| `Http.kt` | The OpenAI-compatible transport on HttpURLConnection (`Http.transport` is swappable in tests), `ProviderError` |
| `Providers.kt` | `Providers`: `chat` (with tools and a CAIMEx session), `complete`, `translate`, `webSearch`, `vision`, `transcribe`, `speech`, `probe`; `Credit` (out-of-credit check against `/key`) |

**Tests:** `ProvidersTest`: routing, custom picks falling back to CAIMEx, CAIMEx request fields, offline on a connection error, out of credit.

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.

## Inzwi account

`Account.kt`: `AccountClient` talks to the Inzwi account server (sign-up by phone, balance,
EcoCash top-ups with polling), `Phones` (Zimbabwe numbers, which wallet), `TopUps` (amounts, spoken
money). No payment or CAIMEx secrets live on the phone. See `docs/ACCOUNTS.md`.
