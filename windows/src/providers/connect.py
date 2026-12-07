"""Opening a connection to an online provider (any OpenAI-compatible API)."""

from __future__ import annotations

import logging
import os
from typing import Any

log = logging.getLogger("inzwi.providers")

KEEPALIVE_S = float(os.getenv("INZWI_KEEPALIVE_S", os.getenv("CAIMEX_KEEPALIVE_S", "120")))


def keepalive_http_client() -> Any | None:
    """HTTP client that keeps the connection open between turns. The SDK default drops idle
    connections after 5 s, so every voice turn paid a fresh TLS handshake (measured ~0.15-0.25 s
    per call). None (SDK default) if the SDK's HTTP layer can't be configured."""
    try:
        from openai import DefaultHttpxClient

        try:
            import httpx2 as httpx  # the HTTP library this openai SDK uses
        except ImportError:  # pragma: no cover - older SDKs use httpx
            import httpx  # type: ignore[no-redef]
        return DefaultHttpxClient(limits=httpx.Limits(max_connections=1000, max_keepalive_connections=100,
                                                      keepalive_expiry=KEEPALIVE_S))
    except Exception as exc:  # pragma: no cover - never block start-up on this
        log.debug("keep-alive HTTP client unavailable: %s", exc)
        return None


def open_client(base_url: str, api_key: str) -> Any:
    """An ``openai.OpenAI`` client. No SDK retries: the brain walks its own fallback chain, and SDK
    retries on top doubled every timeout (worst case ~108 s of silence when a provider hangs).
    Raises if the SDK is missing; the caller turns that into "not available"."""
    from openai import OpenAI

    # Local servers (Ollama) need no key, but the SDK insists on one.
    return OpenAI(base_url=base_url, api_key=api_key or "not-needed", max_retries=0,
                  http_client=keepalive_http_client())
