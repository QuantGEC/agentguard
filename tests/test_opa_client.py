"""Tests for the OPA client — including fail-closed behavior."""

from __future__ import annotations

import pytest
import respx
from httpx import Response

from agentguard.core.models import PolicyCheckRequest, PolicyDecision
from agentguard.policy.opa_client import OPAClient

OPA_URL = "http://opa-test:8181"


def make_client() -> OPAClient:
    return OPAClient(base_url=OPA_URL, timeout=1.0)


def make_request(single_name_pct: float = 5.0, leverage: float = 1.0) -> PolicyCheckRequest:
    return PolicyCheckRequest(
        agent_id="test-agent",
        action="allocate",
        payload={
            "action": "allocate",
            "single_name_pct": single_name_pct,
            "sector_pct": single_name_pct,
            "leverage": leverage,
        },
    )


@respx.mock
async def test_allow_when_opa_returns_allow():
    respx.post(f"{OPA_URL}/v1/data/agentguard/financial").mock(
        return_value=Response(200, json={"result": {"allow": True, "violations": []}})
    )
    client = make_client()
    result = await client.check(make_request())
    assert result.decision == PolicyDecision.ALLOW
    assert result.violations == []


@respx.mock
async def test_deny_when_opa_returns_deny():
    respx.post(f"{OPA_URL}/v1/data/agentguard/financial").mock(
        return_value=Response(
            200,
            json={
                "result": {
                    "allow": False,
                    "violations": ["single-name concentration 20.00% exceeds 15% limit"],
                }
            },
        )
    )
    client = make_client()
    result = await client.check(make_request(single_name_pct=20.0))
    assert result.decision == PolicyDecision.DENY
    assert len(result.violations) == 1


@respx.mock
async def test_fail_closed_on_timeout():
    respx.post(f"{OPA_URL}/v1/data/agentguard/financial").mock(
        side_effect=__import__("httpx").TimeoutException("timeout")
    )
    client = make_client()
    result = await client.check(make_request())
    assert result.decision == PolicyDecision.DENY
    assert any("timeout" in v.lower() for v in result.violations)


@respx.mock
async def test_fail_closed_on_500():
    respx.post(f"{OPA_URL}/v1/data/agentguard/financial").mock(
        return_value=Response(500, text="internal error")
    )
    client = make_client()
    result = await client.check(make_request())
    assert result.decision == PolicyDecision.DENY


@respx.mock
async def test_fail_closed_on_connection_error():
    respx.post(f"{OPA_URL}/v1/data/agentguard/financial").mock(
        side_effect=Exception("connection refused")
    )
    client = make_client()
    result = await client.check(make_request())
    assert result.decision == PolicyDecision.DENY
