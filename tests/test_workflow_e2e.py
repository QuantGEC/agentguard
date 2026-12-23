"""End-to-end workflow tests — Phase 1 done criteria.

Tests the full 6-node pipeline:
  intake → research_agent → financial_check → policy_check → human_gate → audit_close

Uses respx to mock OPA so tests run without a live OPA sidecar.
"""

from __future__ import annotations

import pytest
import respx
from httpx import Response

from agentguard.core.config import settings
from agentguard.core.models import PolicyDecision, WorkflowStatus
from agentguard.workflow.nodes import _audit_chains
from agentguard.workflow.runner import WorkflowRunner

OPA_ALLOW = {"result": {"allow": True, "violations": []}}
OPA_DENY = {
    "result": {
        "allow": False,
        "violations": ["single-name concentration 20.00% exceeds 15% limit"],
    }
}

OPA_URL = f"{settings.opa_url}/v1/data/agentguard/financial"


def make_runner() -> WorkflowRunner:
    # Use :memory: so each test gets a fresh, isolated SQLite checkpoint store
    return WorkflowRunner(checkpoint_db=":memory:")


def valid_payload() -> dict:
    return {
        "symbol": "AAPL",
        "quantity": 100,
        "price": 150.00,
        "portfolio_nav": 1_000_000,
        "concentration_pct": 1.5,
        "sector_exposure_pct": 5.0,
        "leverage": 1.0,
    }


def violating_payload() -> dict:
    """Payload that breaches single-name concentration limit."""
    return {
        "symbol": "AAPL",
        "quantity": 1500,
        "price": 150.00,
        "portfolio_nav": 1_000_000,
        "concentration_pct": 22.5,
        "sector_exposure_pct": 22.5,
        "leverage": 1.0,
    }


# ---------------------------------------------------------------------------
# Happy path: OPA ALLOW → reaches human_gate → approved → COMPLETED
# ---------------------------------------------------------------------------

@respx.mock
async def test_happy_path_full_workflow():
    respx.post(OPA_URL).mock(return_value=Response(200, json=OPA_ALLOW))

    r = make_runner()
    await r.start()
    try:
        from uuid import uuid4
        wid = uuid4()

        # Launch — should run through intake, research, financial_check, policy_check
        # then interrupt before human_gate
        state = await r.launch(
            workflow_id=wid,
            agent_id="pm-agent-1",
            action="allocate",
            payload=valid_payload(),
        )

        # After interrupt: policy ALLOW, waiting for human
        assert state["policy_decision"] == PolicyDecision.ALLOW
        assert state["financial_passed"] is True
        assert state["human_approved"] is None

        # Resume with approval
        final = await r.resume(
            workflow_id=wid,
            approved=True,
            reviewer_id="trader-alice",
            reason="Reviewed and approved within limits",
        )

        assert final["status"] == WorkflowStatus.COMPLETED
        assert final["human_approved"] is True
        assert final["reviewer_id"] == "trader-alice"

        # Audit chain must be intact
        chain = _audit_chains[str(wid)]
        assert chain.verify() is True
        assert len(chain) >= 6  # one entry per node at minimum

    finally:
        await r.stop()


# ---------------------------------------------------------------------------
# Rejection path: OPA ALLOW → human rejects → REJECTED
# ---------------------------------------------------------------------------

@respx.mock
async def test_human_rejection():
    respx.post(OPA_URL).mock(return_value=Response(200, json=OPA_ALLOW))

    r = make_runner()
    await r.start()
    try:
        from uuid import uuid4
        wid = uuid4()

        await r.launch(
            workflow_id=wid,
            agent_id="pm-agent-1",
            action="allocate",
            payload=valid_payload(),
        )

        final = await r.resume(
            workflow_id=wid,
            approved=False,
            reviewer_id="risk-officer-bob",
            reason="Position sizing inconsistent with current risk appetite",
        )

        assert final["status"] == WorkflowStatus.REJECTED
        assert final["human_approved"] is False
        assert _audit_chains[str(wid)].verify() is True

    finally:
        await r.stop()


# ---------------------------------------------------------------------------
# OPA deny path: bypasses human_gate entirely → REJECTED
# ---------------------------------------------------------------------------

@respx.mock
async def test_opa_deny_skips_human_gate():
    respx.post(OPA_URL).mock(return_value=Response(200, json=OPA_DENY))

    r = make_runner()
    await r.start()
    try:
        from uuid import uuid4
        wid = uuid4()

        # With OPA DENY, graph routes directly to audit_close — no interrupt
        state = await r.launch(
            workflow_id=wid,
            agent_id="pm-agent-1",
            action="allocate",
            payload=valid_payload(),
        )

        assert state["policy_decision"] == PolicyDecision.DENY
        assert state["status"] == WorkflowStatus.REJECTED
        assert state["human_approved"] is None  # never reached human gate
        assert len(state["policy_violations"]) > 0
        assert _audit_chains[str(wid)].verify() is True

    finally:
        await r.stop()


# ---------------------------------------------------------------------------
# Financial check deny: bypasses OPA and human_gate → REJECTED
# ---------------------------------------------------------------------------

@respx.mock
async def test_financial_violation_skips_opa_and_human():
    # OPA should NOT be called if financial check fails
    respx.post(OPA_URL).mock(return_value=Response(200, json=OPA_ALLOW))

    r = make_runner()
    await r.start()
    try:
        from uuid import uuid4
        wid = uuid4()

        # 225% concentration — far beyond 15% limit
        state = await r.launch(
            workflow_id=wid,
            agent_id="pm-agent-1",
            action="allocate",
            payload=violating_payload(),
        )

        assert state["financial_passed"] is False
        assert len(state["financial_violations"]) > 0
        assert state["status"] == WorkflowStatus.REJECTED
        # Policy check skipped — policy_decision should be None
        assert state["policy_decision"] is None
        assert _audit_chains[str(wid)].verify() is True

    finally:
        await r.stop()


# ---------------------------------------------------------------------------
# Fail-closed: OPA unreachable → REJECTED (never approved)
# ---------------------------------------------------------------------------

@respx.mock
async def test_fail_closed_opa_unreachable():
    respx.post(OPA_URL).mock(side_effect=Exception("connection refused"))

    r = make_runner()
    await r.start()
    try:
        from uuid import uuid4
        wid = uuid4()

        state = await r.launch(
            workflow_id=wid,
            agent_id="pm-agent-1",
            action="allocate",
            payload=valid_payload(),
        )

        assert state["policy_decision"] == PolicyDecision.DENY
        assert state["status"] == WorkflowStatus.REJECTED
        assert any("fail-closed" in v.lower() for v in state["policy_violations"])

    finally:
        await r.stop()


# ---------------------------------------------------------------------------
# Audit chain integrity: tamper detection
# ---------------------------------------------------------------------------

@respx.mock
async def test_audit_chain_tamper_detected():
    respx.post(OPA_URL).mock(return_value=Response(200, json=OPA_ALLOW))

    r = make_runner()
    await r.start()
    try:
        from uuid import uuid4
        wid = uuid4()

        await r.launch(
            workflow_id=wid,
            agent_id="pm-agent-1",
            action="allocate",
            payload=valid_payload(),
        )
        await r.resume(wid, approved=True, reviewer_id="trader-alice", reason=None)

        chain = _audit_chains[str(wid)]
        assert chain.verify() is True

        # Tamper with entry 2 payload hash
        chain._entries[1].payload_hash = "deadbeef" * 8  # type: ignore[attr-defined]
        assert chain.verify() is False

    finally:
        await r.stop()
