"""A pretend wallet for development: payments succeed after a few seconds (numbers ending 0000 fail)."""
from __future__ import annotations

import time

from . import Payment


class Sandbox:
    name = "sandbox"

    def __init__(self, delay: float = 6.0, clock=time.time):
        self.delay = delay
        self.clock = clock
        self._started: dict[str, float] = {}

    def start(self, topup_id: str, msisdn: str, amount: str, method: str) -> Payment:
        self._started[topup_id] = self.clock()
        return Payment("pending", ref="sbx-" + topup_id[-8:], message="sandbox: pretend PIN prompt sent")

    def check(self, topup_id: str, msisdn: str, ref: str, poll_url: str) -> Payment:
        started = self._started.get(topup_id)
        if started is None:
            return Payment("failed", ref, message="sandbox: unknown payment (server restarted?)")
        if self.clock() - started < self.delay:
            return Payment("pending", ref)
        if msisdn.endswith("0000"):
            return Payment("failed", ref, message="sandbox: wrong PIN")
        return Payment("paid", ref, message="sandbox: paid")
