"""What one AI call costs the user, in micro-dollars.

If the gateway reports a cost (`usage.cost`, as OpenRouter-style gateways do), that is used.
Otherwise tokens x the price table. Audio calls have a flat price. Then the markup is applied.
"""
from __future__ import annotations

from .db import micros

DEFAULT_PER_M = (1.0, 3.0)  # USD per million input / output tokens when a model isn't in the table
FLAT_USD = {"/audio/transcriptions": 0.003, "/audio/speech": 0.002}
OTHER_USD = 0.0005          # anything else that answers without token usage


def cost(path: str, model: str, data: dict | None, prices: dict, markup: float) -> int:
    usage = (data or {}).get("usage") or {}
    reported = usage.get("cost")
    if isinstance(reported, (int, float)) and reported >= 0:
        usd = float(reported)
    elif usage:
        p_in, p_out = prices.get(model) or prices.get("*") or DEFAULT_PER_M
        tokens_in = usage.get("prompt_tokens") or usage.get("input_tokens") or 0
        tokens_out = usage.get("completion_tokens") or usage.get("output_tokens") or 0
        usd = (tokens_in * p_in + tokens_out * p_out) / 1_000_000
    else:
        usd = FLAT_USD.get(path, OTHER_USD)
    return max(1, micros(usd * markup))
