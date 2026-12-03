"""Shared-secret authentication for incoming requests."""

import hmac
from typing import Mapping


def extract_token(headers: Mapping[str, str]) -> str:
    """Read the secret from `X-Webhook-Secret` or `Authorization: Bearer`."""
    direct = headers.get("X-Webhook-Secret", "").strip()
    if direct:
        return direct
    auth = headers.get("Authorization", "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def is_authorized(headers: Mapping[str, str], secret: str) -> bool:
    """Constant-time comparison; an unset secret never authorizes."""
    if not secret:
        return False
    token = extract_token(headers)
    return bool(token) and hmac.compare_digest(token, secret)
