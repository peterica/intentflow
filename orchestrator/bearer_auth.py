"""Constant-time Bearer token comparison for configured API keys."""

import hashlib
import hmac

from fastapi import Request


def bearer_matches(request: Request, keys: list[str]) -> bool:
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    token_digest = hashlib.sha256(token.strip().encode()).digest()
    matched = False
    for key in keys:
        matched |= hmac.compare_digest(token_digest, hashlib.sha256(key.encode()).digest())
    return scheme.lower() == "bearer" and matched
