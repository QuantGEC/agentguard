"""Policy check endpoint — the primary control plane gate."""

from __future__ import annotations

from fastapi import APIRouter

from agentguard.core.models import PolicyCheckRequest, PolicyCheckResponse
from agentguard.policy.opa_client import OPAClient

router = APIRouter(prefix="/policies")
_opa = OPAClient()


@router.post("/check", response_model=PolicyCheckResponse)
async def check_policy(request: PolicyCheckRequest) -> PolicyCheckResponse:
    """Evaluate an agent action against OPA policies.

    Fail-closed: if OPA is unreachable, returns DENY.
    """
    return await _opa.check(request)
