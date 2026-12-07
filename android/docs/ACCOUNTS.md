# Setup, accounts and AI credit

How a blind user goes from "just installed" to "Inzwi can think", and how they keep the credit topped up.
Researched 2026-12-07.

## The easiest path

On first launch Inzwi opens **setup**. Each step is one screen. Inzwi reads the step aloud, and each
button is large and labelled for TalkBack.

1. **Language.** The prompt is spoken in English, Shona and Ndebele, with one button per language.
2. **Permissions.** Microphone, contacts, calls, SMS, camera. The step is skipped if they're already granted.
3. **Screen access.** This opens Accessibility settings. When the user comes back with Inzwi
   turned on, setup moves on by itself.
4. **AI credit.** Three choices:
   - **Inzwi account, top up with EcoCash** (recommended). The user types their phone number, with
     no password. Next is **Top up**: $1 / $2 / $5 / $10. The phone shows the EcoCash (or OneMoney)
     PIN prompt and the user enters their PIN. Inzwi says when the money has arrived.
   - **I have a CAIMEx key.** A sighted helper pastes it. Inzwi checks it before saving.
   - **Later.** Inzwi works offline. "set up Inzwi" by voice comes back here.
5. **Ready.** "Double tap Talk, or hold volume up. Say 'help'."

Afterwards:

- **By voice:**
  - "my balance" gives the credit left.
  - "top up" asks how much, then "Shall I send an EcoCash request for $2 to the number ending
    4 5 6 7?". On "yes", the user enters their PIN on the phone's prompt.
- **Settings:** shows the balance, with **Top up with EcoCash** and **Run setup again** buttons.
- **When credit runs out:** Inzwi already goes offline with "The AI credit has run out…". Now the
  user can say "top up" at that moment.

Money only moves after two things happen: the user says yes to Inzwi, and they enter their own
EcoCash PIN on the network's prompt. Inzwi never sees or types the PIN.

## Why an account server

- **CAIMEx** (Cassava AI Multi-Model Exchange, Econet group) has budgets per workspace, per key and
  per member. Keys come from a workspace's API access. There is no public self-serve key or top-up
  API for end users, and asking a blind user to sign up on a web dashboard isn't easy.
- **EcoCash Open API** (developers.ecocash.co.zw):
  - *Online Payments* (C2B) uses `POST .../transactions/amount/` with Basic auth, and checks status
    with `GET /{msisdn}/transactions/amount/{clientCorrelator}`. Refunds use `POST .../transactions/refund/`.
  - The customer approves with their PIN on a USSD prompt.
  - Production needs a registered merchant, a passed test script and EcoCash's approval.
  - The credentials are merchant secrets and must stay on a server.
- **Paynow** (an alternative aggregator, EcoCash and OneMoney):
  - `POST https://www.paynow.co.zw/interface/remotetransaction` with `method=ecocash|onemoney`,
    `phone`, `authemail`, and a SHA512 hash over the integration key.
  - Status comes back by POSTing to the `pollurl`.
  - The integration key stays on the server.

So the phone can't hold the payment credentials or a shared CAIMEx key. A small **Inzwi account
server** sits in between:

```
phone (Inzwi) ──token──► Inzwi account server ──real key──► CAIMEx  (OpenAI-compatible, metered per user)
                              │
                              └──merchant creds──► EcoCash Open API  /  Paynow
```

The server speaks the same API as CAIMEx, including `GET /v1/key`. The app saves the token as its
"API key" and the server's `base_url` as the gateway, so chat, vision, speech, translation, the
out-of-credit check and the "back online" probe all keep working unchanged.

## Account model

- **One account per phone number** (2637XXXXXXXX). The number is also the wallet that top-ups come from.
- **No password, no OTP to read out.** Signing up gives a device token. The first successful
  EcoCash payment proves the number belongs to the user, because only the owner knows the PIN. The
  server can hold spending until then, or give a small free trial.
- **New phone:** sign up with the same number. The server issues a new token for the same account
  once a top-up (a PIN) confirms it.
- **Balance in USD.** EcoCash also supports ZWG. The server converts if it takes ZWG.

## Account server API (what the app calls)

The base is the account server URL. It is set at build time with `-Pinzwi.accountUrl=https://…`, or
in Settings under "Inzwi account server". If it's blank, the account option says "not available in
this version" and users paste a key instead.

| Call | Body / reply |
|---|---|
| `POST /accounts` | `{"phone":"263771234567","language":"sn","device":"<uuid>"}` → `{"account_id","token","base_url","balance_usd"}` |
| `GET /balance` (Bearer token) | → `{"balance_usd":1.40,"can_spend":true}` |
| `POST /topups` (Bearer) | `{"phone","amount":"2.00","currency":"USD","method":"ecocash"\|"onemoney"}` → `{"id","status":"pending"}` |
| `GET /topups/{id}` (Bearer) | → `{"id","status":"pending"\|"paid"\|"failed","message","balance_usd"}` |
| `/v1/*` (Bearer) | The OpenAI-compatible proxy to CAIMEx. `GET /v1/key` returns `can_spend`, `remaining`. |

The app polls `/topups/{id}` every 4 s for up to 2 minutes. It says "Still waiting for your PIN"
every 20 s. After that it says the credit will arrive soon and suggests asking "my balance".

## What is in this repo, and what is not

- **Done (Android):**
  - Setup screens (`appui/SetupActivity`, `SetupFlow`).
  - The account client (`providers/Account.kt`).
  - The desk and the voice dialogue (`brain/AccountDesk.kt`).
  - Words in three languages (`language/SetupPhrases.kt`).
  - Settings balance and Top up.
  - Tests in each module.
- **Done (server):** [`server/`](../../server/README.md) has accounts, top-ups through EcoCash,
  Paynow or a sandbox, and the metered CAIMEx proxy, with tests.
- **Not done yet:**
  - hosting the server behind HTTPS;
  - an EcoCash merchant account plus Open API approval (or a Paynow integration with EcoCash enabled);
  - a CAIMEx workspace with budget.
- **Windows app:** the same design, in step. Setup is spoken (welcome and language, then AI credit:
  account, own key or later, the phone number said digit by digit and read back, then a top-up),
  because a blind user on a computer has no setup screens to tap. Voice "top up", "my balance" and
  "set up Inzwi" work the same, and App Settings has an **AI credit** page for a sighted helper
  (make the account, top up, paste a key, run the spoken setup again). Code: `windows/src/providers/account.py`,
  `windows/src/brain/account_desk.py`, `windows/src/language/setup_phrases.py`. The account server is
  `INZWI_ACCOUNT_URL` (or the page's saved one).
