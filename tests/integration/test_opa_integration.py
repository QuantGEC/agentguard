"""OPA integration tests — exercises the real Rego policy engine via HTTP.

These tests make live HTTP calls to the OPA server and verify that the
Rego policy in ``policies/financial/limits.rego`` behaves correctly.
Unlike the unit tests (which mock OPA), these tests prove the actual
Rego rules enforce the documented limits.

Requires OPA running: docker compose up -d opa

Run with:
    python -m pytest tests/integration/ -v -m integration
"""

from __future__ import annotations

import pytest

from agentguard.core.models import PolicyCheckRequest, PolicyDecision
from agentguard.policy.opa_client import OPAClient

pytestmark = pytest.mark.integration

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def client() -> OPAClient:
    """Return an OPAClient pointed at the live OPA server."""
    from agentguard.core.config import settings

    return OPAClient(base_url=settings.opa_url, timeout=5.0)


# ---------------------------------------------------------------------------
# Happy-path: clean allocation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_allow_clean_allocation(client: OPAClient) -> None:
    """OPA allows a clean allocation that satisfies all policy limits."""
    result = await client.check(
        PolicyCheckRequest(
            agent_id="test-agent",
            action="allocate",
            payload={
                "action": "allocate",
                "single_name_pct": 5.0,
                "sector_pct": 10.0,
                "leverage": 1.0,
            },
        )
    )
    assert result.decision == PolicyDecision.ALLOW
    assert result.violations == []


# ---------------------------------------------------------------------------
# Concentration limit
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_deny_concentration_breach(client: OPAClient) -> None:
    """OPA denies when single-name concentration exceeds 15%."""
    result = await client.check(
        PolicyCheckRequest(
            agent_id="test-agent",
            action="allocate",
            payload={
                "action": "allocate",
                "single_name_pct": 20.0,
                "sector_pct": 10.0,
                "leverage": 1.0,
            },
        )
    )
    assert result.decision == PolicyDecision.DENY
    assert any("concentration" in v.lower() for v in result.violations)


@pytest.mark.asyncio
async def test_allow_concentration_at_boundary(client: OPAClient) -> None:
    """OPA allows exactly 15% concentration (rule is strictly > 15)."""
    result = await client.check(
        PolicyCheckRequest(
            agent_id="test-agent",
            action="allocate",
            payload={
                "action": "allocate",
                "single_name_pct": 15.0,
                "sector_pct": 10.0,
                "leverage": 1.0,
            },
        )
    )
    assert result.decision == PolicyDecision.ALLOW


# ---------------------------------------------------------------------------
# Sector exposure limit
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_deny_sector_breach(client: OPAClient) -> None:
    """OPA denies when sector exposure exceeds 25%."""
    result = await client.check(
        PolicyCheckRequest(
            agent_id="test-agent",
            action="allocate",
            payload={
                "action": "allocate",
                "single_name_pct": 5.0,
                "sector_pct": 28.0,
                "leverage": 1.0,
            },
        )
    )
    assert result.decision == PolicyDecision.DENY
    assert any("sector" in v.lower() for v in result.violations)


# ---------------------------------------------------------------------------
# Leverage limit
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_deny_leverage_breach(client: OPAClient) -> None:
    """OPA denies when gross leverage exceeds 2.0x."""
    result = await client.check(
        PolicyCheckRequest(
            agent_id="test-agent",
            action="allocate",
            payload={
                "action": "allocate",
                "single_name_pct": 5.0,
                "sector_pct": 10.0,
                "leverage": 3.0,
            },
        )
    )
    assert result.decision == PolicyDecision.DENY
    assert any("leverage" in v.lower() for v in result.violations)


# ---------------------------------------------------------------------------
# Drawdown circuit breaker
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_deny_drawdown_circuit_breaker(client: OPAClient) -> None:
    """OPA denies when portfolio drawdown exceeds 20%."""
    result = await client.check(
        PolicyCheckRequest(
            agent_id="test-agent",
            action="allocate",
            payload={
                "action": "allocate",
                "single_name_pct": 5.0,
                "sector_pct": 10.0,
                "leverage": 1.0,
                "current_drawdown_pct": 25.0,
            },
        )
    )
    assert result.decision == PolicyDecision.DENY
    assert any("drawdown" in v.lower() for v in result.violations)


# ---------------------------------------------------------------------------
# Fail-closed: OPA unreachable
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fail_closed_on_bad_url() -> None:
    """OPA client returns DENY when the OPA server is unreachable (fail-closed)."""
    bad_client = OPAClient(base_url="http://localhost:19999", timeout=1.0)
    result = await bad_client.check(
        PolicyCheckRequest(
            agent_id="test-agent",
            action="allocate",
            payload={
                "action": "allocate",
                "single_name_pct": 5.0,
                "sector_pct": 10.0,
                "leverage": 1.0,
            },
        )
    )
    assert result.decision == PolicyDecision.DENY


# ---------------------------------------------------------------------------
# Multiple simultaneous violations
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_multiple_simultaneous_violations(client: OPAClient) -> None:
    """OPA reports all violations when multiple limits are breached simultaneously."""
    result = await client.check(
        PolicyCheckRequest(
            agent_id="test-agent",
            action="allocate",
            payload={
                "action": "allocate",
                "single_name_pct": 25.0,
                "sector_pct": 35.0,
                "leverage": 3.0,
            },
        )
    )
    assert result.decision == PolicyDecision.DENY
    assert len(result.violations) >= 2
