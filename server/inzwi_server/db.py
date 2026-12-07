"""The ledger: accounts, device tokens, top-ups and usage, in SQLite or Postgres.

``Store("inzwi.db")`` keeps everything in one SQLite file (a server with its own disk).
``Store("postgresql://...")`` uses a Postgres database instead (Neon, Render Postgres...), for hosts
whose disk is wiped on every restart, such as Render's free plan.

Money is kept in micro-dollars (integers), so nothing is lost to rounding.
Tokens are stored only as SHA-256 hashes: a stolen database can't be used to spend.
"""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

MICRO = 1_000_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    phone TEXT UNIQUE NOT NULL,
    language TEXT NOT NULL DEFAULT 'en',
    verified INTEGER NOT NULL DEFAULT 0,      -- 1 once a top-up was paid (the owner knows the PIN)
    balance INTEGER NOT NULL DEFAULT 0,       -- micro-dollars
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS tokens (
    hash TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    device TEXT NOT NULL DEFAULT '',
    confirmed INTEGER NOT NULL DEFAULT 0,     -- may spend
    revoked INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS topups (
    id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    token_hash TEXT NOT NULL,
    phone TEXT NOT NULL,
    amount INTEGER NOT NULL,                  -- micro-dollars
    method TEXT NOT NULL,
    provider TEXT NOT NULL,
    provider_ref TEXT NOT NULL DEFAULT '',
    poll_url TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,                     -- pending | paid | failed
    message TEXT NOT NULL DEFAULT '',
    credited INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id TEXT NOT NULL,
    path TEXT NOT NULL,
    model TEXT NOT NULL DEFAULT '',
    cost INTEGER NOT NULL,                    -- micro-dollars charged
    created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS topups_by_account ON topups(account_id);
CREATE INDEX IF NOT EXISTS usage_by_account ON usage(account_id);
"""



def _postgres_schema(schema: str) -> str:
    """The same tables for Postgres: 64-bit money, double-precision times, a serial usage id."""
    return (schema.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
                  .replace("INTEGER", "BIGINT")
                  .replace("REAL", "DOUBLE PRECISION"))


def is_postgres_url(where: str) -> bool:
    return where.startswith(("postgres://", "postgresql://"))


class Row(dict):
    """A Postgres row that reads like sqlite3.Row: by column name or by position."""

    def __init__(self, names: list[str], values) -> None:
        super().__init__(zip(names, values))
        self._values = tuple(values)

    def __getitem__(self, key):
        return self._values[key] if isinstance(key, int) else super().__getitem__(key)


def _row_factory(cursor):
    names = [d.name for d in (cursor.description or [])]
    return lambda values: Row(names, values)


class _Postgres:
    """One pooled Postgres connection inside a transaction, spoken to with SQLite's ``?`` marks."""

    def __init__(self, conn) -> None:
        self._conn = conn

    def execute(self, sql: str, params: tuple = ()):
        return self._conn.execute(sql.replace("?", "%s"), params)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def micros(usd: float) -> int:
    return int(round(usd * MICRO))


def usd(m: int) -> float:
    return round(m / MICRO, 4)


@dataclass
class Caller:
    """Who is calling: an account seen through one device token."""
    account_id: str
    phone: str
    balance: int
    verified: bool
    confirmed: bool
    token_hash: str

    @property
    def can_spend(self) -> bool:
        return self.confirmed and self.balance > 0


class Store:
    def __init__(self, where: str):
        """[where] is a SQLite file path (or ":memory:") or a postgresql:// address."""
        self._lock = threading.RLock()
        self._pool = None
        self.postgres = is_postgres_url(where)
        if self.postgres:
            from psycopg_pool import ConnectionPool   # only needed when Postgres is used
            # check= tests a pooled connection before use: Neon closes idle ones while it sleeps.
            self._pool = ConnectionPool(where, min_size=1, max_size=4, open=True, timeout=60,
                                        check=ConnectionPool.check_connection,
                                        kwargs={"row_factory": _row_factory})
            with self._pool.connection() as conn:
                conn.execute(_postgres_schema(SCHEMA))
            self._lock_row = " FOR UPDATE"
        else:
            self._db = sqlite3.connect(where, check_same_thread=False, isolation_level=None)
            self._db.row_factory = sqlite3.Row
            self._db.execute("PRAGMA journal_mode=WAL") if where != ":memory:" else None
            self._db.executescript(SCHEMA)
            self._lock_row = ""   # SQLite: BEGIN IMMEDIATE already locks the whole file

    @contextmanager
    def _tx(self) -> Iterator[Any]:
        """One transaction: committed when the block ends, rolled back if it raises."""
        if self._pool is not None:
            with self._pool.connection() as conn:   # commits on success, rolls back on error
                yield _Postgres(conn)
            return
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()

    def balance(self, account_id: str) -> int:
        with self._tx() as db:
            row = db.execute("SELECT balance FROM accounts WHERE id=?", (account_id,)).fetchone()
        return row[0] if row else 0

    # ------------------------------------------------------------------ accounts
    def sign_up(self, phone: str, language: str, device: str, trial: int) -> tuple[str, str, int]:
        """Make the account (or find it again) and give this device a token: (account_id, token, balance).

        A new number gets trial credit and a token that may spend it. A number that already has an
        account gets a token that may NOT spend until a top-up from this device is paid, because
        anyone can type someone else's number, but only the owner knows the EcoCash PIN.
        """
        token = "inz_" + secrets.token_urlsafe(32)
        now = time.time()
        with self._tx() as db:
            row = db.execute("SELECT id, balance FROM accounts WHERE phone=?", (phone,)).fetchone()
            if row is None:
                account_id = "acc_" + uuid.uuid4().hex[:16]
                db.execute("INSERT INTO accounts(id, phone, language, balance, created) VALUES (?,?,?,?,?)",
                           (account_id, phone, language, trial, now))
                confirmed, balance = 1, trial
            else:
                account_id, balance, confirmed = row["id"], row["balance"], 0
            db.execute("INSERT INTO tokens(hash, account_id, device, confirmed, created) VALUES (?,?,?,?,?)",
                       (hash_token(token), account_id, device[:64], confirmed, now))
        return account_id, token, balance

    def caller(self, token: str) -> Caller | None:
        with self._tx() as db:
            row = db.execute(
                "SELECT a.id, a.phone, a.balance, a.verified, t.confirmed, t.hash FROM tokens t "
                "JOIN accounts a ON a.id = t.account_id WHERE t.hash=? AND t.revoked=0",
                (hash_token(token),)).fetchone()
        if row is None:
            return None
        return Caller(row["id"], row["phone"], row["balance"], bool(row["verified"]), bool(row["confirmed"]), row["hash"])

    def charge(self, account_id: str, cost: int, path: str, model: str) -> int:
        """Take [cost] off the balance (it may go a little below zero on the last call). Returns the new balance."""
        with self._tx() as db:
            db.execute("UPDATE accounts SET balance = balance - ? WHERE id=?", (cost, account_id))
            db.execute("INSERT INTO usage(account_id, path, model, cost, created) VALUES (?,?,?,?,?)",
                       (account_id, path, model, cost, time.time()))
            return db.execute("SELECT balance FROM accounts WHERE id=?", (account_id,)).fetchone()[0]

    # ------------------------------------------------------------------ top-ups
    def new_topup(self, caller: Caller, amount: int, method: str, provider: str) -> str:
        topup_id = "top_" + uuid.uuid4().hex[:20]
        now = time.time()
        with self._tx() as db:
            db.execute("INSERT INTO topups(id, account_id, token_hash, phone, amount, method, provider, status, created, updated) "
                       "VALUES (?,?,?,?,?,?,?, 'pending', ?, ?)",
                       (topup_id, caller.account_id, caller.token_hash, caller.phone, amount, method, provider, now, now))
        return topup_id

    def topup(self, topup_id: str):
        with self._tx() as db:
            return db.execute("SELECT * FROM topups WHERE id=?", (topup_id,)).fetchone()

    def pending_topups(self, older_than: float = 0) -> list:
        with self._tx() as db:
            return db.execute("SELECT * FROM topups WHERE status='pending' AND updated <= ?",
                              (time.time() - older_than,)).fetchall()

    def set_provider_ref(self, topup_id: str, ref: str, poll_url: str = "") -> None:
        with self._tx() as db:
            db.execute("UPDATE topups SET provider_ref=?, poll_url=?, updated=? WHERE id=?", (ref, poll_url, time.time(), topup_id))

    def finish_topup(self, topup_id: str, status: str, message: str = "") -> bool:
        """Mark a top-up paid or failed. Credits the account exactly once. Returns True if it just got paid."""
        assert status in ("paid", "failed", "pending")
        with self._tx() as db:
            # Postgres: FOR UPDATE holds this row, so two checks at once can't both credit it.
            row = db.execute("SELECT * FROM topups WHERE id=?" + self._lock_row, (topup_id,)).fetchone()
            if row is None or row["status"] != "pending":
                return False
            db.execute("UPDATE topups SET status=?, message=?, updated=? WHERE id=?", (status, message[:200], time.time(), topup_id))
            if status != "paid" or row["credited"]:
                return False
            db.execute("UPDATE topups SET credited=1 WHERE id=?", (topup_id,))
            db.execute("UPDATE accounts SET balance = balance + ? WHERE id=?", (row["amount"], row["account_id"]))
            first = not db.execute("SELECT verified FROM accounts WHERE id=?", (row["account_id"],)).fetchone()[0]
            db.execute("UPDATE accounts SET verified=1 WHERE id=?", (row["account_id"],))
            # The device that paid has proved the number: it may spend.
            db.execute("UPDATE tokens SET confirmed=1 WHERE hash=?", (row["token_hash"],))
            if first:
                # First proof of ownership: tokens made before it by someone who never paid are cut off.
                db.execute("UPDATE tokens SET revoked=1 WHERE account_id=? AND hash<>?",
                           (row["account_id"], row["token_hash"]))
            return True
