# Inzwi account server

The small server behind "Inzwi account, top up with EcoCash" in the Android app
(design: [`../android/docs/ACCOUNTS.md`](../android/docs/ACCOUNTS.md)).

- **Accounts by phone number.** No password. A new number gets a little trial credit. A number that
  already has an account must pay a top-up from the new phone before that phone can spend, because
  only the owner knows the EcoCash PIN. The first paid top-up cuts off phones that never paid.
- **Top-ups:** EcoCash Open API, Paynow (EcoCash and OneMoney), or a sandbox. A top-up only goes
  to the account's own number. It is credited exactly once, whether the phone polls, the provider
  calls back, or the background sweeper finds it.
- **A metered proxy to CAIMEx** at `/v1/*`. The real CAIMEx key never leaves the server. Each call
  is priced from the gateway's reported cost or its token counts (`INZWI_PRICES`, `INZWI_MARKUP`)
  and taken off the balance. `GET /v1/key` answers in CAIMEx's shape, so the app's out-of-credit
  check works unchanged.

## Run it

```powershell
cd server
python -m venv .venv; .venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env    # then fill in CAIMEX_API_KEY; INZWI_PAYMENTS=sandbox for development
.venv\Scripts\python -m inzwi_server --port 8787
```

Tests: `.venv\Scripts\python -m pytest tests -q`

### Try it with the phone (debug build)

```powershell
adb reverse tcp:8787 tcp:8787
cd ..\android; .\gradlew.bat :app:assembleDebug "-Pinzwi.accountUrl=http://127.0.0.1:8787"
```

Debug builds allow plain `http` to `127.0.0.1` only. Release builds need `https`.

## Going live

1. Host it behind HTTPS and set `INZWI_PUBLIC_URL`. Either keep SQLite on a disk that survives
   restarts (the Dockerfile keeps it in `/data`), or set `DATABASE_URL` to a Postgres address
   (see "Free hosting on Render" below).
2. Set up payments:
   - **EcoCash:** register as an EcoCash merchant, run the sandbox test script on
     developers.ecocash.co.zw and request production. Then set `INZWI_PAYMENTS=ecocash`, the live
     `ECOCASH_BASE_URL` from your portal inbox, and the merchant fields.
   - **Paynow:** enable EcoCash/OneMoney on the integration and set the `PAYNOW_*` fields.
3. Put the CAIMEx workspace key in `CAIMEX_API_KEY`, with a workspace budget as a safety net.
4. Build the Android app with `-Pinzwi.accountUrl=https://your-server`, and the Windows app with
   `INZWI_ACCOUNT_URL=https://your-server` in its `.env`.

Check against the provider's sandbox before taking real money. The EcoCash portal disagrees with
itself on some field names and status words. `payments/ecocash.py` maps every variant we've seen,
but confirm them.

## Free hosting on Render (with a Neon database)

Render's free plan wipes the disk on every restart and sleeps after 15 idle minutes, so:

1. **Database:** make a free project on neon.tech and copy its connection string
   (`postgresql://...?sslmode=require`). The server makes its tables on first start.
2. **Render:** New > Web Service > your GitHub repo, **Root Directory** `server`, runtime
   **Docker**, instance type **Free**. Health check path: `/health`.
3. **Environment** (in Render, never in git):
   - `DATABASE_URL`: the Neon string
   - `CAIMEX_API_KEY`: the real key
   - `INZWI_PUBLIC_URL` is optional here: the server reads Render's own `RENDER_EXTERNAL_URL`
   - `INZWI_KEEP_AWAKE=1`: the server pings itself every 10 minutes so it never sleeps (one
     always-on service fits inside the free monthly hours)
   - `INZWI_PAYMENTS=sandbox` until EcoCash is approved
4. Open `https://<name>.onrender.com/health`: it should say `"ok": true`.

The port comes from `$PORT`, and behind Render's proxy the server trusts `X-Forwarded-For`, so
sign-up limits count each person, not the proxy. To run the tests on Postgres too:
`$env:INZWI_TEST_POSTGRES="postgresql://..."; .venv\Scripts\python -m pytest tests -q`.

## Layout

| File | What |
|---|---|
| `inzwi_server/app.py` | The HTTP API (accounts, top-ups, callbacks, proxy) |
| `inzwi_server/db.py` | The ledger (SQLite or Postgres); money in micro-dollars, tokens stored hashed |
| `inzwi_server/pricing.py` | What one AI call costs |
| `inzwi_server/payments/` | `ecocash.py`, `paynow.py`, `sandbox.py` |
| `inzwi_server/config.py` | Settings from `.env` |
