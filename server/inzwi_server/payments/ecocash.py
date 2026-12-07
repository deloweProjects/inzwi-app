"""EcoCash Open API, Online Payments (C2B). Docs: https://developers.ecocash.co.zw/docs/online-payments

Charge: POST {base}/transactions/amount/   (HTTP Basic: the portal username and password)
Status: GET  {base}/{msisdn}/transactions/amount/{clientCorrelator}
The customer approves on a USSD prompt with their EcoCash PIN.

The portal's own pages disagree on some details (amount as "2.00" or 2, response field names), so
every status word we have seen is mapped below; check against your sandbox before going live.
"""
from __future__ import annotations

import base64

import httpx

from . import Payment

PAID = {"completed", "success", "successful", "paid"}
FAILED = {"failed", "failure", "cancelled", "canceled", "declined", "expired", "rejected", "insufficient funds", "timeout"}


def read_status(data: dict) -> str:
    word = str(data.get("transactionOperationStatus") or data.get("status") or "").strip().lower()
    if word in PAID:
        return "paid"
    if word in FAILED or word.startswith("fail"):
        return "failed"
    return "pending"  # e.g. "PENDING SUBSCRIBER VALIDATION", or the "Charged" echo of our own request


class EcoCash:
    name = "ecocash"

    def __init__(self, cfg: dict, public_url: str, http: httpx.Client | None = None):
        self.cfg = cfg
        self.base = cfg.get("base_url", "").rstrip("/")
        self.public_url = public_url
        self.http = http or httpx.Client(timeout=20)
        auth = f"{cfg.get('username', '')}:{cfg.get('password', '')}".encode()
        self.headers = {"Authorization": "Basic " + base64.b64encode(auth).decode(), "Content-Type": "application/json"}

    def body(self, topup_id: str, msisdn: str, amount: str) -> dict:
        c = self.cfg
        return {
            "clientCorrelator": topup_id,
            "notifyUrl": f"{self.public_url}/callbacks/ecocash",
            "referenceCode": topup_id,
            "tranType": "MER",
            "endUserId": msisdn,
            "remarks": "Inzwi AI credit",
            "transactionOperationStatus": "Charged",
            "paymentAmount": {
                "charginginformation": {"amount": amount, "currency": "USD", "description": "Inzwi AI credit"},
                "chargeMetaData": {"channel": "WEB", "purchaseCategoryCode": "Online Payment", "onBeHalfOf": c.get("merchant_name", "Inzwi")},
            },
            "merchantCode": c.get("merchant_code", ""),
            "merchantPin": c.get("merchant_pin", ""),
            "merchantNumber": c.get("merchant_number", ""),
            "currencyCode": "USD",
            "countryCode": "ZW",
            "terminalID": c.get("terminal_id", ""),
            "location": c.get("location", ""),
            "superMerchantName": c.get("merchant_name", "Inzwi"),
            "merchantName": c.get("merchant_name", "Inzwi"),
        }

    def start(self, topup_id: str, msisdn: str, amount: str, method: str) -> Payment:
        try:
            r = self.http.post(f"{self.base}/transactions/amount/", json=self.body(topup_id, msisdn, amount), headers=self.headers)
        except httpx.HTTPError as e:
            return Payment("failed", message=f"ecocash unreachable: {e}")
        if r.status_code >= 400:
            return Payment("failed", message=f"ecocash {r.status_code}: {r.text[:150]}")
        data = r.json() if r.content else {}
        status = read_status(data)
        return Payment("failed" if status == "failed" else "pending",
                       ref=str(data.get("ecocashReference") or data.get("transactionId") or ""),
                       message=str(data.get("transactionOperationStatus") or data.get("status") or ""))

    def check(self, topup_id: str, msisdn: str, ref: str, poll_url: str) -> Payment:
        try:
            r = self.http.get(f"{self.base}/{msisdn}/transactions/amount/{topup_id}", headers=self.headers)
        except httpx.HTTPError as e:
            return Payment("pending", ref, message=f"lookup failed: {e}")
        if r.status_code == 404 or r.status_code >= 500:
            return Payment("pending", ref, message=f"lookup {r.status_code}")
        data = r.json() if r.content else {}
        return Payment(read_status(data), str(data.get("ecocashReference") or ref),
                       message=str(data.get("transactionOperationStatus") or data.get("status") or ""))
