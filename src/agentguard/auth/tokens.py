"""Per-agent scoped JWT tokens — least-privilege auth (FR-011, FR-012).

Each agent receives a token scoped to its allowed actions and agent_id.
No cross-agent token reuse: tokens are bound to a single agent_id.
Tokens expire and must be reissued — no long-lived credentials.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import structlog

log = structlog.get_logger(__name__)

_ALGORITHM = "HS256"
_DEFAULT_TTL_MINUTES = 60


def _default_signing_key() -> str:
    """Return the active signing key from application settings (lazy import).

    Using a lazy import avoids a circular dependency at module load time:
    config → (no deps), tokens → config (only when called).
    """
    from agentguard.core.config import settings  # noqa: PLC0415 — intentional lazy import

    return settings.jwt_signing_key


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
    signing_key: str | None = None,
) -> str:
    """Issue a signed JWT scoped to a single agent and action set.

    Args:
        agent_id: Unique identifier for the agent receiving this token.
        allowed_actions: List of action strings the token authorises.
        scope: Logical scope / audience string (default ``"agentguard"``).
        ttl_minutes: Token lifetime in minutes (default 60).
        signing_key: HMAC-SHA256 signing key. Defaults to
            ``settings.jwt_signing_key`` via :func:`_default_signing_key`.

    Returns:
        A compact, URL-safe JWT string.
    """
    key = signing_key if signing_key is not None else _default_signing_key()
    now = datetime.now(UTC)
    claims = {
        "agent_id": agent_id,
        "allowed_actions": allowed_actions,
        "scope": scope,
        "iat": now,
        "exp": now + timedelta(minutes=ttl_minutes),
        "jti": secrets.token_hex(16),   # unique token ID — prevents replay
    }
    token = jwt.encode(claims, key, algorithm=_ALGORITHM)
    log.info("agent_token_issued", agent_id=agent_id, allowed_actions=allowed_actions)
    return token


def validate_token(
    token: str,
    required_action: str | None = None,
    signing_key: str | None = None,
) -> AgentToken:
    """Validate a JWT and optionally assert the required action is permitted.

    Args:
        token: Compact JWT string to validate.
        required_action: If provided, raises :exc:`TokenError` unless the
            decoded token permits this action.
        signing_key: HMAC-SHA256 signing key used to verify the signature.
            Defaults to ``settings.jwt_signing_key`` via
            :func:`_default_signing_key`.

    Returns:
        An :class:`AgentToken` representing the validated claims.

    Raises:
        TokenError: On any validation failure — never returns partial trust.
    """
    key = signing_key if signing_key is not None else _default_signing_key()
    try:
        claims = jwt.decode(token, key, algorithms=[_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("Token has expired") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError(f"Invalid token: {exc}") from exc

    agent_token = AgentToken(claims)

    if required_action and not agent_token.can(required_action):
        raise TokenError(
            f"Agent '{agent_token.agent_id}' is not permitted to perform '{required_action}'. "
            f"Allowed: {agent_token.allowed_actions}"
        )

    return agent_token
