"""Settings from the environment (and .env). Read once at start-up; tests build their own."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

from dotenv import load_dotenv


def _f(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "").split("#")[0].strip() or default)
    except ValueError:
        return default


@dataclass
class Config:
    db_path: str = "inzwi.db"
    public_url: str = "http://localhost:8787"
    caimex_key: str = ""
    caimex_base: str = "https://api.caimex.ai/v1"
    trial_usd: float = 0.10
    markup: float = 1.0
    min_topup_usd: float = 0.5
    max_topup_usd: float = 50.0
    prices: dict[str, list[float]] = field(default_factory=dict)
    payments: str = "sandbox"
    keep_awake: bool = False   # ping our own public address every few minutes (hosts that sleep when idle)
    sandbox_delay: float = 6.0
    ecocash: dict[str, str] = field(default_factory=dict)
    paynow: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "Config":
        load_dotenv()
        env = lambda k, d="": os.getenv(k, d).split(" #")[0].strip()  # noqa: E731
        try:
            prices = json.loads(env("INZWI_PRICES") or "{}")
        except json.JSONDecodeError:
            prices = {}
        return cls(
            # DATABASE_URL (a postgresql:// address, e.g. Neon) wins over the SQLite file.
            db_path=env("DATABASE_URL") or env("INZWI_DB", "inzwi.db"),
            # Render fills in RENDER_EXTERNAL_URL itself, so there it needs no setting.
            public_url=(env("INZWI_PUBLIC_URL") or env("RENDER_EXTERNAL_URL") or "http://localhost:8787").rstrip("/"),
            caimex_key=env("CAIMEX_API_KEY"),
            caimex_base=env("CAIMEX_BASE_URL", "https://api.caimex.ai/v1").rstrip("/"),
            trial_usd=_f("INZWI_TRIAL_USD", 0.10),
            markup=_f("INZWI_MARKUP", 1.0),
            min_topup_usd=_f("INZWI_MIN_TOPUP_USD", 0.5),
            max_topup_usd=_f("INZWI_MAX_TOPUP_USD", 50.0),
            prices=prices,
            payments=env("INZWI_PAYMENTS", "sandbox").lower(),
            keep_awake=env("INZWI_KEEP_AWAKE").lower() in ("1", "true", "yes"),
            sandbox_delay=_f("INZWI_SANDBOX_DELAY", 6.0),
            ecocash={k[8:].lower(): env(k) for k in (
                "ECOCASH_BASE_URL", "ECOCASH_USERNAME", "ECOCASH_PASSWORD", "ECOCASH_MERCHANT_CODE",
                "ECOCASH_MERCHANT_PIN", "ECOCASH_MERCHANT_NUMBER", "ECOCASH_MERCHANT_NAME",
                "ECOCASH_TERMINAL_ID", "ECOCASH_LOCATION")},
            paynow={k[7:].lower(): env(k) for k in (
                "PAYNOW_INTEGRATION_ID", "PAYNOW_INTEGRATION_KEY", "PAYNOW_AUTH_EMAIL")},
        )
