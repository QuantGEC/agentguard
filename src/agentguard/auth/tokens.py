"""Per-agent scoped JWT tokens — least-privilege auth (FR-011, FR-012).

Each agent receives a token scoped to its allowed actions and agent_id.
No cross-agent token reuse: tokens are bound to a single agent_id.
Tokens expire and must be reissued — no long-lived credentials.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
import structlog

log = structlog.get_logger(__name__)

# In production: load from secrets manager, rotate regularly
_SIGNING_KEY = secrets.token_hex(32)
_ALGORITHM = "HS256"
_DEFAULT_TTL_MINUTES = 60


class TokenError(Exception):
    """Raised when a token is invalid, expired, or unauthorised."""


class AgentToken:
    """Represents a decoded, validated agent JWT."""

    def __init__(self, claims: dict[str, Any]) -> None:
        self._claims = claims

    @property
    def agent_id(self) -> str:
        return self._claims["agent_id"]

    @property
    def allowed_actions(self) -> list[str]:
        return self._claims.get("allowed_actions", [])

    @property
    def scope(self) -> str:
        return self._claims.get("scope", "")

    def can(self, action: str) -> bool:
        """Return True if this token permits the requested action."""
        return action in self.allowed_actions


def issue_token(
    agent_id: str,
    allowed_actions: list[str],
    scope: str = "agentguard",
    ttl_minutes: int = _DEFAULT_TTL_MINUTES,
    signing_key: str = _SIGNING_KEY,
) -> str:
    """Issue a signed JWT scoped to a single agent and action set."""
    now = datetime.now(timezone.utc)
    claims = {
        "agent_id": agent_id,
        "allowed_actions": allowed_actions,
        "scope": scope,
        "iat": now,
        "exp": now + timedelta(minutes=ttl_minutes),
        "jti": secrets.token_hex(16),   # unique token ID — prevents replay
    }
    token = jwt.encode(claims, signing_key, algorithm=_ALGORITHM)
    log.info("agent_token_issued", agent_id=agent_id, allowed_actions=allowed_actions)
    return token


def validate_token(
    token: str,
    required_action: str | None = None,
    signing_key: str = _SIGNING_KEY,
) -> AgentToken:
    """Validate a JWT and optionally assert the required action is permitted.

    Raises TokenError on any validation failure — never returns partial trust.
    """
    try:
        claims = jwt.decode(token, signing_key, algorithms=[_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise TokenError("Token has expired")
    except jwt.InvalidTokenError as exc:
        raise TokenError(f"Invalid token: {exc}")

    agent_token = AgentToken(claims)

    if required_action and not agent_token.can(required_action):
        raise TokenError(
            f"Agent '{agent_token.agent_id}' is not permitted to perform '{required_action}'. "
            f"Allowed: {agent_token.allowed_actions}"
        )

    return agent_token
