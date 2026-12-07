import json
import os
import uuid

import httpx
import pytest
from fastapi.testclient import TestClient

from inzwi_server.app import create_app
from inzwi_server.config import Config
from inzwi_server.db import Store
from inzwi_server.payments import Payment, local_number
from inzwi_server.payments import ecocash, paynow
from inzwi_server.payments.sandbox import Sandbox
from inzwi_server.pricing import cost

PHONE = "263771234567"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def upstream_mock(seen):
    def handler(request: httpx.Request):
        seen.append(request)
        if request.url.path.endswith("/chat/completions"):
            return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}],
                                             "usage": {"prompt_tokens": 1000, "completion_tokens": 500}})
        if request.url.path.endswith("/audio/speech"):
            return httpx.Response(200, content=b"RIFF....", headers={"content-type": "audio/wav"})
        return httpx.Response(200, json={"data": []})
    return httpx.Client(transport=httpx.MockTransport(handler))


# Every test runs on SQLite. Set INZWI_TEST_POSTGRES to a postgresql:// address (e.g. a Neon
# database) to run them on Postgres too; each test gets its own schema, dropped afterwards.
POSTGRES = os.getenv("INZWI_TEST_POSTGRES", "")
STORES = ["sqlite"] + (["postgres"] if POSTGRES else [])


@pytest.fixture(params=STORES)
def store(request):
    if request.param == "sqlite":
        yield Store(":memory:")
        return
    import psycopg
    schema = "test_" + uuid.uuid4().hex[:12]
    with psycopg.connect(POSTGRES, autocommit=True) as conn:
        conn.execute(f"CREATE SCHEMA {schema}")
    sep = "&" if "?" in POSTGRES else "?"
    s = Store(f"{POSTGRES}{sep}options=-csearch_path%3D{schema}")
    try:
        yield s
    finally:
        s.close()
        with psycopg.connect(POSTGRES, autocommit=True) as conn:
            conn.execute(f"DROP SCHEMA {schema} CASCADE")


@pytest.fixture
def env(store):
    clock = Clock()
    seen = []
    cfg = Config(db_path=":memory:", public_url="https://acc.test", caimex_key="real-key", trial_usd=0.10,
                 prices={"caimex/auto": [1.0, 2.0]})
    app = create_app(cfg, store, Sandbox(delay=5, clock=clock), upstream_mock(seen))
    return TestClient(app), clock, seen


def sign_up(client, phone=PHONE):
    r = client.post("/accounts", json={"phone": phone, "language": "sn", "device": "pixel"})
    assert r.status_code == 200, r.text
    return r.json()


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_sign_up_gives_trial_and_base_url(env):
    client, _, _ = env
    grant = sign_up(client)
    assert grant["token"].startswith("inz_")
    assert grant["base_url"] == "https://acc.test/v1"
    assert grant["balance_usd"] == 0.1
    b = client.get("/balance", headers=auth(grant["token"])).json()
    assert b == {"balance_usd": 0.1, "can_spend": True, "verified": False, "confirmed": True}
    assert client.post("/accounts", json={"phone": "0771234567"}).status_code == 422
    assert client.get("/balance", headers=auth("inz_nope")).status_code == 401


def test_topup_pays_once_and_verifies(env):
    client, clock, _ = env
    token = sign_up(client)["token"]
    t = client.post("/topups", json={"phone": PHONE, "amount": "2.00", "method": "ecocash"}, headers=auth(token)).json()
    assert t["status"] == "pending"
    assert client.get(f"/topups/{t['id']}", headers=auth(token)).json()["status"] == "pending"
    clock.t += 6
    done = client.get(f"/topups/{t['id']}", headers=auth(token)).json()
    assert done["status"] == "paid" and done["balance_usd"] == 2.1
    again = client.get(f"/topups/{t['id']}", headers=auth(token)).json()
    assert again["balance_usd"] == 2.1           # credited exactly once
    assert client.get("/balance", headers=auth(token)).json()["verified"] is True


def test_topup_rules(env):
    client, clock, _ = env
    token = sign_up(client)["token"]
    h = auth(token)
    assert client.post("/topups", json={"phone": "263781111111", "amount": "2"}, headers=h).status_code == 403
    assert client.post("/topups", json={"phone": PHONE, "amount": "500"}, headers=h).status_code == 422
    assert client.post("/topups", json={"phone": PHONE, "amount": "two"}, headers=h).status_code == 422
    other = sign_up(client, "263781111111")["token"]
    t = client.post("/topups", json={"phone": PHONE, "amount": "1"}, headers=h).json()
    assert client.get(f"/topups/{t['id']}", headers=auth(other)).status_code == 404   # not your top-up


def test_failed_payment_credits_nothing(env):
    client, clock, _ = env
    token = sign_up(client, "263770000000")["token"]
    t = client.post("/topups", json={"phone": "263770000000", "amount": "1"}, headers=auth(token)).json()
    clock.t += 6
    r = client.get(f"/topups/{t['id']}", headers=auth(token)).json()
    assert r["status"] == "failed" and r["balance_usd"] == 0.1


def test_second_device_must_pay_to_spend_and_impostor_is_cut_off(env):
    client, clock, _ = env
    impostor = sign_up(client)["token"]            # someone typed this number first
    owner = sign_up(client)["token"]               # the real owner signs up later
    assert client.post("/v1/chat/completions", json={"model": "caimex/auto"}, headers=auth(owner)).status_code == 402
    t = client.post("/topups", json={"phone": PHONE, "amount": "1"}, headers=auth(owner)).json()
    clock.t += 6
    assert client.get(f"/topups/{t['id']}", headers=auth(owner)).json()["status"] == "paid"
    assert client.post("/v1/chat/completions", json={"model": "caimex/auto"}, headers=auth(owner)).status_code == 200
    assert client.get("/balance", headers=auth(impostor)).status_code == 401


def test_proxy_meters_and_hides_the_real_key(env):
    client, _, seen = env
    token = sign_up(client)["token"]
    r = client.post("/v1/chat/completions", json={"model": "caimex/auto", "messages": []}, headers=auth(token))
    assert r.status_code == 200 and r.json()["choices"][0]["message"]["content"] == "hi"
    assert seen[-1].headers["authorization"] == "Bearer real-key"
    assert seen[-1].url == httpx.URL("https://api.caimex.ai/v1/chat/completions")
    # 1000 in x $1/M + 500 out x $2/M = $0.002
    assert client.get("/balance", headers=auth(token)).json()["balance_usd"] == pytest.approx(0.098)
    audio = client.post("/v1/audio/speech", json={"model": "tts", "input": "hi"}, headers=auth(token))
    assert audio.content == b"RIFF...." and audio.headers["content-type"] == "audio/wav"
    key = client.get("/v1/key", headers=auth(token)).json()
    assert key["can_spend"] is True and key["remaining"] == pytest.approx(0.096)
    client.get("/v1/models", headers=auth(token))   # free
    assert client.get("/v1/key", headers=auth(token)).json()["remaining"] == pytest.approx(0.096)


def test_out_of_credit_is_402_with_credit_words(env):
    client, _, _ = env
    token = sign_up(client)["token"]
    client.app.state.store.charge(client.get("/balance", headers=auth(token)) and
                                  client.app.state.store.caller(token).account_id, 200_000, "/x", "")
    r = client.post("/v1/chat/completions", json={"model": "m"}, headers=auth(token))
    assert r.status_code == 402 and "credit" in r.text
    assert client.get("/v1/key", headers=auth(token)).json()["can_spend"] is False


def test_pricing():
    assert cost("/chat/completions", "m", {"usage": {"cost": 0.01}}, {}, 1.5) == 15_000
    assert cost("/chat/completions", "x", {"usage": {"prompt_tokens": 1_000_000}}, {}, 1.0) == 1_000_000
    assert cost("/audio/transcriptions", "", None, {}, 1.0) == 3_000


def test_ecocash_request_and_status():
    sent = []

    def handler(request):
        sent.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"transactionOperationStatus": "PENDING SUBSCRIBER VALIDATION", "ecocashReference": "MP1"})
        return httpx.Response(200, json={"transactionOperationStatus": "COMPLETED", "ecocashReference": "MP1"})

    e = ecocash.EcoCash({"base_url": "https://eco.test/v1", "username": "sbx_u", "password": "p", "merchant_code": "42"},
                        "https://acc.test", httpx.Client(transport=httpx.MockTransport(handler)))
    p = e.start("top_1", PHONE, "2.00", "ecocash")
    assert p.status == "pending" and p.ref == "MP1"
    body = json.loads(sent[0].content)
    assert str(sent[0].url) == "https://eco.test/v1/transactions/amount/"
    assert body["endUserId"] == PHONE and body["clientCorrelator"] == "top_1"
    assert body["paymentAmount"]["charginginformation"]["amount"] == "2.00"
    assert body["notifyUrl"] == "https://acc.test/callbacks/ecocash"
    assert sent[0].headers["authorization"].startswith("Basic ")
    assert e.check("top_1", PHONE, "MP1", "").status == "paid"
    assert str(sent[1].url) == f"https://eco.test/v1/{PHONE}/transactions/amount/top_1"
    assert ecocash.read_status({"transactionOperationStatus": "FAILED"}) == "failed"


def test_paynow_hash_start_and_poll():
    key = "secret"

    def signed(pairs):
        pairs = list(pairs)
        pairs.append(("hash", paynow.make_hash(pairs, key)))
        return "&".join(f"{k}={httpx.QueryParams({k: v})[k]}" for k, v in pairs).replace(" ", "+")

    def handler(request):
        if request.url.path == "/interface/remotetransaction":
            form = dict(httpx.QueryParams(request.content.decode()))
            assert form["phone"] == "0771234567" and form["method"] == "ecocash"
            values = [(k, v) for k, v in httpx.QueryParams(request.content.decode()).multi_items()]
            assert form["hash"] == paynow.make_hash(values, key)
            return httpx.Response(200, text=signed([("status", "Ok"), ("pollurl", "https://www.paynow.co.zw/poll/1"),
                                                    ("paynowreference", "PN9")]))
        return httpx.Response(200, text=signed([("reference", "top_1"), ("paynowreference", "PN9"), ("status", "Paid")]))

    pn = paynow.Paynow({"integration_id": "1", "integration_key": key, "auth_email": "a@b.c"}, "https://acc.test",
                       httpx.Client(transport=httpx.MockTransport(handler)))
    p = pn.start("top_1", PHONE, "1.00", "ecocash")
    assert p.status == "pending" and p.poll_url.endswith("/poll/1")
    assert pn.check("top_1", PHONE, p.ref, p.poll_url).status == "paid"
    assert pn.read_update("status=Paid&hash=WRONG").status == "pending"    # forged update ignored
    assert local_number(PHONE) == "0771234567"


def test_config_prefers_database_url(monkeypatch):
    monkeypatch.setenv("INZWI_DB", "local.db")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@host/db?sslmode=require")
    assert Config.from_env().db_path == "postgresql://u:p@host/db?sslmode=require"
    monkeypatch.setenv("DATABASE_URL", "")
    assert Config.from_env().db_path == "local.db"


def test_postgres_schema_uses_wide_types():
    from inzwi_server.db import SCHEMA, _postgres_schema, is_postgres_url
    pg = _postgres_schema(SCHEMA)
    assert "BIGSERIAL PRIMARY KEY" in pg and "AUTOINCREMENT" not in pg
    assert " REAL" not in pg and "DOUBLE PRECISION" in pg   # float4 would round time.time()
    assert "balance BIGINT" in pg
    assert is_postgres_url("postgres://x") and is_postgres_url("postgresql://x") and not is_postgres_url("inzwi.db")


def test_postgres_rows_read_by_name_and_position():
    from inzwi_server.db import Row
    r = Row(["id", "balance"], ("acc_1", 5))
    assert r["balance"] == 5 and r[0] == "acc_1" and dict(r) == {"id": "acc_1", "balance": 5}


def test_keep_awake_pings_own_address_every_ten_minutes():
    seen = []
    cfg = Config(db_path=":memory:", public_url="https://acc.test", keep_awake=True)
    app = create_app(cfg, Store(":memory:"), Sandbox(delay=5), upstream_mock(seen))
    ping = app.state.keep_awake
    assert ping(1000.0, 0.0) == 1000.0 and str(seen[-1].url) == "https://acc.test/health"
    assert ping(1300.0, 1000.0) == 1000.0 and len(seen) == 1     # too soon
    assert ping(1700.0, 1000.0) == 1700.0 and len(seen) == 2


def test_keep_awake_off_by_default():
    seen = []
    app = create_app(Config(db_path=":memory:", public_url="https://acc.test"), Store(":memory:"),
                     Sandbox(delay=5), upstream_mock(seen))
    assert app.state.keep_awake(5000.0, 0.0) == 0.0 and seen == []


def test_public_url_falls_back_to_render_address(monkeypatch):
    monkeypatch.setenv("INZWI_PUBLIC_URL", "")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://inzwi.onrender.com/")
    assert Config.from_env().public_url == "https://inzwi.onrender.com"
    monkeypatch.setenv("INZWI_PUBLIC_URL", "https://accounts.example.com")
    assert Config.from_env().public_url == "https://accounts.example.com"
