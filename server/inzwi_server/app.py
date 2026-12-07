"""The Inzwi account server (the HTTP API the Android app calls; see android/docs/ACCOUNTS.md).

    POST /accounts            phone -> device token + base_url
    GET  /balance             the account's credit
    POST /topups              start an EcoCash / OneMoney payment to the account's own number
    GET  /topups/{id}         pending | paid | failed (asks the provider while pending)
    POST /callbacks/ecocash   payment updates pushed by the providers
    POST /callbacks/paynow
    GET  /v1/key              CAIMEx-style key state, so the app's out-of-credit check works
    *    /v1/{path}           the metered proxy to CAIMEx (chat, vision, speech, translation...)
"""
from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from collections import defaultdict, deque

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel
import logging

log = logging.getLogger("inzwi.server")

from . import payments
from .config import Config
from .db import Caller, Store, micros, usd
from .pricing import cost

PHONE = re.compile(r"^2637[1378]\d{7}$")
HOP_HEADERS = {"host", "authorization", "content-length", "connection", "accept-encoding", "transfer-encoding"}


class SignUp(BaseModel):
    phone: str
    language: str = "en"
    device: str = ""


class TopUpIn(BaseModel):
    phone: str
    amount: str
    currency: str = "USD"
    method: str = "ecocash"


class RateLimit:
    """At most [n] calls per [seconds] per key (an IP, a phone number). In memory: one server process."""

    def __init__(self, n: int, seconds: float):
        self.n, self.seconds = n, seconds
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.time()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.seconds:
                q.popleft()
            if len(q) >= self.n:
                return False
            q.append(now)
            return True


def create_app(cfg: Config | None = None, store: Store | None = None, provider=None,
               upstream: httpx.Client | None = None) -> FastAPI:
    cfg = cfg or Config.from_env()
    store = store or Store(cfg.db_path)
    provider = provider or payments.make(cfg)
    upstream = upstream or httpx.Client(timeout=90)
    app = FastAPI(title="Inzwi accounts", docs_url=None, redoc_url=None)
    signups = RateLimit(5, 3600)        # per IP
    topups_per_phone = RateLimit(6, 3600)

    def caller(authorization: str = Header(default="")) -> Caller:
        token = authorization.removeprefix("Bearer ").strip()
        who = store.caller(token) if token else None
        if who is None:
            raise HTTPException(401, "unknown token")
        return who

    def topup_json(row) -> dict:
        balance = store.balance(row["account_id"])
        return {"id": row["id"], "status": row["status"], "message": row["message"],
                "amount": f"{row['amount'] / 1_000_000:.2f}", "balance_usd": usd(balance)}

    def refresh(row):
        """Ask the provider about a pending top-up, and record the answer."""
        if row["status"] != "pending":
            return row
        p = provider.check(row["id"], row["phone"], row["provider_ref"], row["poll_url"])
        if p.status != "pending":
            store.finish_topup(row["id"], p.status, p.message)
        elif p.ref and p.ref != row["provider_ref"]:
            store.set_provider_ref(row["id"], p.ref, p.poll_url or row["poll_url"])
        return store.topup(row["id"])

    # ------------------------------------------------------------------ accounts
    @app.get("/health")
    def health():
        return {"ok": True, "payments": provider.name, "ai": bool(cfg.caimex_key)}

    @app.post("/accounts")
    def sign_up(body: SignUp, request: Request):
        if not PHONE.match(body.phone):
            raise HTTPException(422, "phone must be a Zimbabwe mobile number like 263771234567")
        if not signups.allow(request.client.host if request.client else "?"):
            raise HTTPException(429, "too many sign-ups, try later")
        account_id, token, balance = store.sign_up(body.phone, body.language[:5], body.device, micros(cfg.trial_usd))
        return {"account_id": account_id, "token": token, "base_url": f"{cfg.public_url}/v1", "balance_usd": usd(balance)}

    @app.get("/balance")
    def balance(who: Caller = Depends(caller)):
        return {"balance_usd": usd(who.balance), "can_spend": who.can_spend, "verified": who.verified,
                "confirmed": who.confirmed}

    # ------------------------------------------------------------------ top-ups
    @app.post("/topups")
    def start_topup(body: TopUpIn, who: Caller = Depends(caller)):
        # Only the account's own number: Inzwi never sends PIN prompts to someone else's phone.
        if body.phone != who.phone:
            raise HTTPException(403, "top-ups go to the account's own number")
        if body.currency.upper() != "USD":
            raise HTTPException(422, "only USD for now")
        try:
            amount = float(body.amount)
        except ValueError:
            raise HTTPException(422, "amount must be like 2.00")
        if not cfg.min_topup_usd <= amount <= cfg.max_topup_usd:
            raise HTTPException(422, f"amount must be between {cfg.min_topup_usd} and {cfg.max_topup_usd}")
        if not topups_per_phone.allow(who.phone):
            raise HTTPException(429, "too many top-ups, try later")
        method = "onemoney" if body.method == "onemoney" else "ecocash"
        topup_id = store.new_topup(who, micros(amount), method, provider.name)
        p = provider.start(topup_id, who.phone, f"{amount:.2f}", method)
        store.set_provider_ref(topup_id, p.ref, p.poll_url)
        if p.status == "failed":
            store.finish_topup(topup_id, "failed", p.message)
        return topup_json(store.topup(topup_id))

    @app.get("/topups/{topup_id}")
    def topup_status(topup_id: str, who: Caller = Depends(caller)):
        row = store.topup(topup_id)
        if row is None or row["account_id"] != who.account_id:
            raise HTTPException(404, "no such top-up")
        return topup_json(refresh(row))

    @app.post("/callbacks/ecocash")
    async def ecocash_callback(request: Request):
        # EcoCash doesn't publish a callback signature, so the body is only a hint: we look the
        # payment up ourselves before crediting anything.
        try:
            data = await request.json()
        except Exception:
            data = {}
        row = store.topup(str(data.get("clientCorrelator", "")))
        if row is not None:
            await asyncio.to_thread(refresh, row)
        return {"ok": True}

    @app.post("/callbacks/paynow")
    async def paynow_callback(request: Request):
        text = (await request.body()).decode("utf-8", "replace")
        reader = getattr(provider, "read_update", None)
        if reader is None:
            return PlainTextResponse("ignored")
        update = reader(text)  # checks Paynow's hash
        reference = dict(payments.paynow.parse(text)).get("reference", "")
        row = store.topup(reference)
        if row is not None and update.status != "pending":
            store.finish_topup(row["id"], update.status, update.message)
        return PlainTextResponse("ok")

    @app.get("/paid")
    def paid():
        return PlainTextResponse("Thank you. You can go back to Inzwi.")

    # ------------------------------------------------------------------ the AI proxy
    @app.get("/v1/key")
    def key_state(who: Caller = Depends(caller)):
        left = usd(max(who.balance, 0))
        return {"can_spend": who.can_spend, "remaining": left, "workspace_budget_reached": False,
                "data": {"limit_remaining": left}, "balance_usd": usd(who.balance)}

    @app.api_route("/v1/{path:path}", methods=["GET", "POST"])
    async def proxy(path: str, request: Request, who: Caller = Depends(caller)):
        if not who.confirmed:
            # A 402 makes the app say the credit has run out and offer "top up"; the paid top-up
            # from this phone is what confirms it.
            return JSONResponse({"error": {"message": "payment required: top up from this phone to confirm the number"}}, 402)
        if who.balance <= 0:
            return JSONResponse({"error": {"message": "insufficient credit: top up to continue"}}, 402)
        if not cfg.caimex_key:
            return JSONResponse({"error": {"message": "the server has no AI key configured"}}, 503)
        body = await request.body()
        headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_HEADERS}
        headers["Authorization"] = f"Bearer {cfg.caimex_key}"
        model = ""
        if request.headers.get("content-type", "").startswith("application/json") and body:
            try:
                parsed = json.loads(body)
                model = str(parsed.get("model", ""))
                if parsed.get("stream"):
                    return JSONResponse({"error": {"message": "streaming is not supported by the Inzwi proxy"}}, 400)
            except ValueError:
                pass
        try:
            r = await asyncio.to_thread(upstream.request, request.method, f"{cfg.caimex_base}/{path}", content=body or None,
                                 headers=headers, params=dict(request.query_params))
        except httpx.HTTPError as e:
            return JSONResponse({"error": {"message": f"AI gateway unreachable: {e}"}}, 502)
        if r.status_code < 400:
            data = None
            if r.headers.get("content-type", "").startswith("application/json"):
                try:
                    data = r.json()
                except ValueError:
                    data = None
            if request.method == "POST" or data and data.get("usage"):
                store.charge(who.account_id, cost("/" + path, model, data, cfg.prices, cfg.markup), "/" + path, model)
        elif r.status_code in (402, 429) and re.search(r"budget|credit|quota|balance", r.text, re.I):
            # The operator's CAIMEx workspace is out of budget, not this user: top up the workspace.
            log.warning("CAIMEx refused for budget (%s): %s", r.status_code, r.text[:200])
        out = {k: v for k, v in r.headers.items() if k.lower() in ("content-type",)}
        return Response(r.content, status_code=r.status_code, headers=out)

    # Pending top-ups whose phone never came back to ask: check them in the background.
    def keep_awake(now: float, last: float) -> float:
        """Render's free plan sleeps after 15 idle minutes and takes a minute to wake: too slow
        for someone waiting on a spoken reply. A request to our own public address every 10
        minutes counts as traffic. Returns when we last pinged."""
        if not cfg.keep_awake or not cfg.public_url.startswith("https://") or now - last < 600:
            return last
        try:
            upstream.get(f"{cfg.public_url}/health", timeout=20)
        except Exception:
            pass
        return now

    app.state.keep_awake = keep_awake

    def sweeper():
        pinged = 0.0
        while True:
            time.sleep(30)
            pinged = keep_awake(time.time(), pinged)
            try:
                for row in store.pending_topups(older_than=20):
                    if time.time() - row["created"] > 1800:
                        store.finish_topup(row["id"], "failed", "timed out")
                    else:
                        refresh(row)
            except Exception:  # keep sweeping whatever happens
                pass

    app.state.store = store
    app.state.start_sweeper = lambda: threading.Thread(target=sweeper, daemon=True, name="topup-sweeper").start()
    return app
