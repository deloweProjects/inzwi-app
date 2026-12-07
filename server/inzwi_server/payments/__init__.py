"""Ways to take money: EcoCash Open API, Paynow (EcoCash and OneMoney), and a sandbox for development.

Every provider does two things: start a payment (the customer's phone then shows the PIN prompt),
and check it. The server never sees the customer's PIN.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class Payment:
    status: str            # pending | paid | failed
    ref: str = ""          # the provider's reference
    poll_url: str = ""
    message: str = ""


class Provider(Protocol):
    name: str

    def start(self, topup_id: str, msisdn: str, amount: str, method: str) -> Payment: ...

    def check(self, topup_id: str, msisdn: str, ref: str, poll_url: str) -> Payment: ...


def local_number(msisdn: str) -> str:
    """263771234567 -> 0771234567 (Paynow wants the local form)."""
    return "0" + msisdn[3:] if msisdn.startswith("263") else msisdn


def make(cfg, http=None) -> Provider:
    from .ecocash import EcoCash
    from .paynow import Paynow
    from .sandbox import Sandbox
    if cfg.payments == "ecocash":
        return EcoCash(cfg.ecocash, cfg.public_url, http)
    if cfg.payments == "paynow":
        return Paynow(cfg.paynow, cfg.public_url, http)
    return Sandbox(cfg.sandbox_delay)
