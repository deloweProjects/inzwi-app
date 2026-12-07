# Inzwi account server: Claude instructions

The server behind the Inzwi account and EcoCash top-ups in **both** apps (Windows and Android).
Read `README.md` and `../android/docs/ACCOUNTS.md` first. The HTTP API there is a contract with
`android/providers/.../Account.kt` and `windows/src/providers/account.py`: change all three together.

- Tests: `.venv\Scripts\python -m pytest tests -q` (in `server/`).
- Never log or return the CAIMEx key, payment credentials or device tokens. Tokens are stored hashed.
- Money moves only when the user enters their own PIN on the provider's prompt. Top-ups only go to
  the account's own number, and each top-up is credited exactly once (`Store.finish_topup`).
