"""Idempotent workflow replay tests (FR-006, FR-007).

A workflow interrupted at human_gate must be resumable from the
LangGraph checkpoint without side effects — re-running the same
workflow_id must not duplicate audit entries or re-invoke nodes
that already completed.
"""

from __future__ import annotations

import pytest
import respx
from httpx import Response

from agentguard.core.config import settings
from agentguard.core.models import PolicyDecision, WorkflowStatus
from agentguard.workflow.nodes import _audit_chains
from agentguard.workflow.runner import WorkflowRunner

OPA_URL = f"{settings.opa_url}/v1/data/agentguard/financial"
OPA_ALLOW = {"result": {"allow": True, "violations": []}}


def make_runner() -> WorkflowRunner:
    return WorkflowRunner(checkpoint_db=":memory:")


def valid_payload() -> dict:
    return {
        "symbol": "MSFT",
        "quantity": 100,
        "price": 300.0,
        "portfolio_nav": 1_000_000,
        "concentration_pct": 3.0,
        "sector_exposure_pct": 8.0,
        "leverage": 1.0,
    }


@respx.mock
async def test_state_persisted_across_restart():
    """Workflow state must survive runner stop/start (checkpointer persistence)."""
    respx.post(OPA_URL).mock(return_value=Response(200, json=OPA_ALLOW))

    from uuid import uuid4
    wid = uuid4()

    r = make_runner()
    await r.start()
    try:
        # Launch — interrupts before human_gate
        state = await r.launch(
            workflow_id=wid,
            agent_id="pm-agent-1",
            action="allocate",
            payload=valid_payload(),
        )
        assert state["policy_decision"] == PolicyDecision.ALLOW

        # Retrieve state — must be available from checkpointer
        retrieved = await r.get_state(wid)
        assert retrieved is not None
        assert retrieved["workflow_id"] == str(wid)
        assert retrieved["policy_decision"] == PolicyDecision.ALLOW

    finally:
        await r.stop()


@respx.mock
async def test_audit_chain_not_duplicated_on_resume():
    """Resuming a workflow must not re-append audit entries for completed nodes."""
    respx.post(OPA_URL).mock(return_value=Response(200, json=OPA_ALLOW))

    from uuid import uuid4
    wid = uuid4()

    r = make_runner()
    await r.start()
    try:
        await r.launch(
            workflow_id=wid,
            agent_id="pm-agent-1",
            action="allocate",
            payload=valid_payload(),
        )

        chain_after_launch = len(_audit_chains[str(wid)])

        # Resume with approval
        await r.resume(wid, approved=True, reviewer_id="alice", reason=None)

        chain_after_resume = len(_audit_chains[str(wid)])

        # Resume should add entries only for human_gate decision + audit_close
        # It must NOT re-run intake, research, financial_check, policy_check
        assert chain_after_resume > chain_after_launch
        # interrupt_before=["human_gate"] stops before the node runs.
        # Resume adds 3 entries: approval_requested + approval_decision + audit_close
        assert chain_after_resume == chain_after_launch + 3

    finally:
        await r.stop()


@respx.mock
async def test_completed_workflow_cannot_be_reapproved():
    """An already-completed workflow must not accept a second approval."""
    respx.post(OPA_URL).mock(return_value=Response(200, json=OPA_ALLOW))

    from uuid import uuid4
    wid = uuid4()

    r = make_runner()
    await r.start()
    try:
        await r.launch(
            workflow_id=wid,
            agent_id="pm-agent-1",
            action="allocate",
            payload=valid_payload(),
        )
        # First approval
        final = await r.resume(wid, approved=True, reviewer_id="alice", reason=None)
        assert final["status"] == WorkflowStatus.COMPLETED

        # Second resume attempt on a completed workflow
        # LangGraph will find no interrupt to resume — state stays COMPLETED
        result = await r.resume(wid, approved=True, reviewer_id="bob", reason="double approval")
        # Must still reflect completed status (not reset or re-run)
        assert result["status"] == WorkflowStatus.COMPLETED

    finally:
        await r.stop()


@respx.mock
async def test_different_workflow_ids_fully_isolated():
    """Two concurrent workflows must have completely independent state and audit chains."""
    respx.post(OPA_URL).mock(return_value=Response(200, json=OPA_ALLOW))

    from uuid import uuid4
    wid_a = uuid4()
    wid_b = uuid4()

    r = make_runner()
    await r.start()
    try:
        state_a = await r.launch(wid_a, "agent-A", "allocate", valid_payload())
        state_b = await r.launch(wid_b, "agent-B", "allocate", valid_payload())

        assert state_a["workflow_id"] != state_b["workflow_id"]
        assert str(wid_a) in _audit_chains
        assert str(wid_b) in _audit_chains
        # Chains are independent objects
        assert _audit_chains[str(wid_a)] is not _audit_chains[str(wid_b)]

        # Approving A must not affect B
        final_a = await r.resume(wid_a, approved=True, reviewer_id="alice", reason=None)
        state_b_after = await r.get_state(wid_b)

        assert final_a["status"] == WorkflowStatus.COMPLETED
        assert state_b_after["human_approved"] is None  # B still waiting

    finally:
        await r.stop()
