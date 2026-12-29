"""FastAPI dependency providers for AgentGuard authentication and authorisation.

These reusable dependencies enforce JWT Bearer authentication on every protected
endpoint and provide per-action permission checks derived from the token's
``allowed_actions`` claim.

Usage::

    from agentguard.api.dependencies import require_agent_token, require_action

    @router.post("/workflows/")
    async def create_workflow(
        request: WorkflowCreateRequest,
        token: AgentToken = Depends(require_agent_token),
    ) -> WorkflowSummary:
        require_action(token, request.action)
        ...
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from agentguard.auth.tokens import AgentToken, TokenError, validate_token

_bearer_scheme = HTTPBearer(auto_error=True)


async def require_agent_token(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer_scheme),
) -> AgentToken:
    """FastAPI dependency: extract and validate a Bearer JWT from the Authorization header.

    Verifies the token signature using the active ``settings.jwt_signing_key``,
    checks expiry, and returns the decoded :class:`~agentguard.auth.tokens.AgentToken`
    on success.

    Args:
        credentials: Injected by FastAPI from the ``Authorization: Bearer <token>``
            header.  ``HTTPBearer(auto_error=True)`` returns HTTP 403 automatically
            when the header is absent or malformed before this function is called.

    Returns:
        The decoded and validated :class:`~agentguard.auth.tokens.AgentToken`.

    Raises:
        :class:`fastapi.HTTPException` (401): When the token is expired, tampered,
            signed with the wrong key, or otherwise invalid.

    Usage::

        @router.post("/workflows/")
        async def create_workflow(token: AgentToken = Depends(require_agent_token)):
            ...
    """
    from agentguard.core.config import settings

    try:
        return validate_token(credentials.credentials, signing_key=settings.jwt_signing_key)
    except TokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def require_action(
    token: AgentToken,
    action: str,
    detail: str | None = None,
) -> None:
    """Assert that the token permits ``action``, raising HTTP 403 if not.

    This is a plain function (not a FastAPI dependency) so it can be called
    imperatively inside route handlers after the token has been obtained.

    Args:
        token: The validated agent token obtained from :func:`require_agent_token`.
        action: The action string to check against ``token.allowed_actions``.
        detail: Optional custom error message.  When omitted, a descriptive
            message including the agent_id and allowed actions is generated.

    Raises:
        :class:`fastapi.HTTPException` (403): When the token does not permit
            ``action``.
    """
    if not token.can(action):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail
            or (
                f"Agent '{token.agent_id}' is not permitted to perform '{action}'. "
                f"Token allows: {token.allowed_actions}"
            ),
        )
