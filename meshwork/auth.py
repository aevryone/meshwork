"""Authentication — HMAC-SHA256 token generation and validation."""

from __future__ import annotations

import hashlib
import hmac
import json


class AuthError(Exception):
    """Raised when authentication fails."""


def generate_token(auth_secret: str, agent_name: str, capabilities: list[str]) -> str:
    """Generate an HMAC-SHA256 token for an agent with given capabilities."""
    payload = json.dumps(
        {"agent": agent_name, "capabilities": sorted(capabilities)},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hmac.new(
        auth_secret.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def validate_token(
    auth_secret: str, token: str, agent_name: str, capabilities: list[str]
) -> bool:
    """Validate an HMAC-SHA256 token using constant-time comparison."""
    expected = generate_token(auth_secret, agent_name, capabilities)
    return hmac.compare_digest(token, expected)
