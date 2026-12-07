"""Paynow express checkout: EcoCash or OneMoney without leaving the app.
Docs: https://developers.paynow.co.zw/docs/paynow/initiate_mobile_transaction

Start: POST https://www.paynow.co.zw/interface/remotetransaction (form-encoded, SHA512 hash)
Check: POST to the pollurl Paynow gave back. Paynow also POSTs updates to our resulturl.
"""
from __future__ import annotations

import hashlib
import hmac
from urllib.parse import parse_qsl

import httpx

from . import Payment, local_number

INIT_URL = "https://www.paynow.co.zw/interface/remotetransaction"
PAID = {"paid", "awaiting delivery", "delivered"}
FAILED = {"cancelled", "failed", "disputed", "refunded", "error"}


def make_hash(values: list[tuple[str, str]], key: str) -> str:
    joined = "".join(v for k, v in values if k.lower() != "hash")
    return hashlib.sha512((joined + key).encode("utf-8")).hexdigest().upper()


def parse(text: str) -> list[tuple[str, str]]:
    return parse_qsl(text, keep_blank_values=True)


def hash_ok(values: list[tuple[str, str]], key: str) -> bool:
    given = dict((k.lower(), v) for k, v in values).get("hash", "")
    return bool(given) and hmac.compare_digest(given.upper(), make_hash(values, key))


def read_status(word: str) -> str:
    w = word.strip().lower()
    return "paid" if w in PAID else "failed" if w in FAILED else "pending"


class Paynow:
    name = "paynow"

    def __init__(self, cfg: dict, public_url: str, http: httpx.Client | None = None):
        self.id = cfg.get("integration_id", "")
        self.key = cfg.get("integration_key", "")
        self.email = cfg.get("auth_email", "")
        self.public_url = public_url
        self.http = http or httpx.Client(timeout=20)

    def start(self, topup_id: str, msisdn: str, amount: str, method: str) -> Payment:
        values = [
            ("id", self.id), ("reference", topup_id), ("amount", amount), ("additionalinfo", "Inzwi AI credit"),
            ("returnurl", f"{self.public_url}/paid"), ("resulturl", f"{self.public_url}/callbacks/paynow"),
            ("authemail", self.email), ("phone", local_number(msisdn)),
            ("method", "onemoney" if method == "onemoney" else "ecocash"), ("status", "Message"),
        ]
        values.append(("hash", make_hash(values, self.key)))
        try:
            r = self.http.post(INIT_URL, data=dict(values))
        except httpx.HTTPError as e:
            return Payment("failed", message=f"paynow unreachable: {e}")
        reply = parse(r.text)
        fields = dict((k.lower(), v) for k, v in reply)
        if fields.get("status", "").lower() == "error":
            return Payment("failed", message=fields.get("error", "paynow error"))
        if fields.get("status", "").lower() != "ok" or not hash_ok(reply, self.key):
            return Payment("failed", message="paynow: unexpected reply")
        return Payment("pending", ref=fields.get("paynowreference", ""), poll_url=fields.get("pollurl", ""))

    def check(self, topup_id: str, msisdn: str, ref: str, poll_url: str) -> Payment:
        if not poll_url:
            return Payment("failed", ref, message="no poll url")
        try:
            r = self.http.post(poll_url)
        except httpx.HTTPError as e:
            return Payment("pending", ref, poll_url, message=f"poll failed: {e}")
        return self.read_update(r.text, ref, poll_url)

    def read_update(self, text: str, ref: str = "", poll_url: str = "") -> Payment:
        values = parse(text)
        if not hash_ok(values, self.key):
            return Payment("pending", ref, poll_url, message="paynow: bad hash ignored")
        f = dict((k.lower(), v) for k, v in values)
        return Payment(read_status(f.get("status", "")), f.get("paynowreference", ref), f.get("pollurl", poll_url), f.get("status", ""))
