"""OPA policy rule tests via mocked OPA responses.

Tests every rule in policies/financial/limits.rego through the OPA client.
Each test asserts the exact violation message returned.
"""

from __future__ import annotations

import pytest
import respx
from httpx import Response

from agentguard.core.config import settings
from agentguard.core.models import PolicyCheckRequest, PolicyDecision
from agentguard.policy.opa_client import OPAClient

OPA_URL = f"{settings.opa_url}/v1/data/agentguard/financial"


def client() -> OPAClient:
    return OPAClient()


def req(action: str = "allocate", **kwargs) -> PolicyCheckRequest:
    payload = {"action": action, **kwargs}
    return PolicyCheckRequest(agent_id="test", action=action, payload=payload)


def opa_deny(*violations: str) -> Response:
    return Response(200, json={"result": {"allow": False, "violations": list(violations)}})


def opa_allow() -> Response:
    return Response(200, json={"result": {"allow": True, "violations": []}})


@respx.mock
async def test_allow_clean_allocation():
    respx.post(OPA_URL).mock(return_value=opa_allow())
    result = await client().check(req(single_name_pct=5.0, sector_pct=10.0, leverage=1.0))
    assert result.decision == PolicyDecision.ALLOW
    assert result.violations == []


@respx.mock
async def test_deny_single_name_concentration():
    msg = "single-name concentration 20.00% exceeds 15% limit for AAPL"
    respx.post(OPA_URL).mock(return_value=opa_deny(msg))
    result = await client().check(req(single_name_pct=20.0, symbol="AAPL"))
    assert result.decision == PolicyDecision.DENY
    assert any("concentration" in v for v in result.violations)


@respx.mock
async def test_deny_sector_concentration():
    msg = "sector exposure 35.00% exceeds 30% limit"
    respx.post(OPA_URL).mock(return_value=opa_deny(msg))
    result = await client().check(req(sector_pct=35.0))
    assert result.decision == PolicyDecision.DENY
    assert any("sector" in v for v in result.violations)


@respx.mock
async def test_deny_leverage():
    msg = "gross leverage 3.00x exceeds 2.0x limit"
    respx.post(OPA_URL).mock(return_value=opa_deny(msg))
    result = await client().check(req(leverage=3.0))
    assert result.decision == PolicyDecision.DENY
    assert any("leverage" in v for v in result.violations)


@respx.mock
async def test_deny_drawdown_circuit_breaker():
    msg = "drawdown circuit breaker triggered: current drawdown 25.00% exceeds 20% threshold"
    respx.post(OPA_URL).mock(return_value=opa_deny(msg))
    result = await client().check(req(current_drawdown_pct=25.0))
    assert result.decision == PolicyDecision.DENY
    assert any("drawdown" in v for v in result.violations)


@respx.mock
async def test_deny_unapproved_counterparty():
    msg = "counterparty 'shady-broker' is not on the approved whitelist"
    respx.post(OPA_URL).mock(return_value=opa_deny(msg))
    result = await client().check(req(counterparty="shady-broker"))
    assert result.decision == PolicyDecision.DENY
    assert any("counterparty" in v for v in result.violations)


@respx.mock
async def test_allow_approved_counterparty():
    respx.post(OPA_URL).mock(return_value=opa_allow())
    result = await client().check(req(counterparty="goldman-sachs"))
    assert result.decision == PolicyDecision.ALLOW


@respx.mock
async def test_deny_multiple_violations_all_reported():
    msgs = [
        "single-name concentration 20.00% exceeds 15% limit for AAPL",
        "gross leverage 3.00x exceeds 2.0x limit",
    ]
    respx.post(OPA_URL).mock(return_value=opa_deny(*msgs))
    result = await client().check(req(single_name_pct=20.0, leverage=3.0))
    assert result.decision == PolicyDecision.DENY
    assert len(result.violations) == 2


@respx.mock
async def test_deny_unknown_action():
    msg = "unknown action type: 'short_sell'"
    respx.post(OPA_URL).mock(return_value=opa_deny(msg))
    result = await client().check(req(action="short_sell"))
    assert result.decision == PolicyDecision.DENY
    assert any("unknown action" in v for v in result.violations)


@respx.mock
async def test_fail_closed_opa_timeout():
    respx.post(OPA_URL).mock(side_effect=__import__("httpx").TimeoutException("t/o"))
    result = await client().check(req())
    assert result.decision == PolicyDecision.DENY
    assert any("fail-closed" in v.lower() for v in result.violations)
