# language

Inzwi's words in English, Shona and Ndebele (as data, for native-speaker review) and the interpreter that keeps the brain in English.

| File | Public API |
|---|---|
| `Interpreter.kt` | `Detect.detect(text, selected)`, `Interpreter.toBrain / toUser / replyLanguage`, `Translate` (injected: providers.translate) |
| `OfflineCommands.kt` | `OfflineCommands.PHRASES`, `WEEKDAYS`, `MONTHS`, Shona / Ndebele command words (`SN_FIXED`, `SN_SLOTS`, `ND_FIXED`, `ND_SLOTS`), `say(id, language, args)` |
| `Phrases.kt` | `QuickIntents` (what to say after opening an app, language switched, one moment), `Waiting.stillWorking` |

**Tests:** `LanguageTest`: detection, pass-through, translation cache, failure, every phrase in all three languages.

See [`docs/MODULES.md`](../docs/MODULES.md) for what this module may import.

## Setup words

`SetupPhrases` holds every setup, balance and top-up line; `CreditWords` spots "my balance",
"top up", "set up Inzwi" (English, Shona, Ndebele). Shona and Ndebele need native review.
