"""Workflow management endpoints — Phase 1 (LangGraph-backed)."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel

from agentguard.core.models import ApprovalRequest, WorkflowStatus
from agentguard.workflow.nodes import _audit_chains
from agentguard.workflow.runner import runner

router = APIRouter(prefix="/workflows")


class WorkflowCreateRequest(BaseModel):
    agent_id: str
    action: str
    payload: dict[str, Any] = {}


class WorkflowSummary(BaseModel):
    workflow_id: str
    agent_id: str = ""
    status: WorkflowStatus
    policy_decision: str | None = None
    financial_passed: bool = True
    financial_violations: list[str] = []
    policy_violations: list[str] = []
    human_approved: bool | None = None
    reviewer_id: str | None = None
    audit_chain_tip: str | None = None
    audit_chain_length: int = 0


class EvidencePackage(BaseModel):
    workflow_id: str
    chain_valid: bool
    entries: list[dict[str, Any]]


def _to_summary(state: dict[str, Any]) -> WorkflowSummary:
    wid = state.get("workflow_id", "")
    chain = _audit_chains.get(wid)
    return WorkflowSummary(
        workflow_id=wid,
        agent_id=state.get("agent_id", ""),
        status=state.get("status", WorkflowStatus.PENDING),
        policy_decision=str(state["policy_decision"]) if state.get("policy_decision") else None,
        financial_passed=state.get("financial_passed", True),
        financial_violations=state.get("financial_violations", []),
        policy_violations=state.get("policy_violations", []),
        human_approved=state.get("human_approved"),
        reviewer_id=state.get("reviewer_id"),
        audit_chain_tip=state.get("audit_chain_tip"),
        audit_chain_length=len(chain) if chain else 0,
    )


@router.post("/", response_model=WorkflowSummary, status_code=201)
async def create_workflow(request: WorkflowCreateRequest) -> WorkflowSummary:
    """Launch a new investment workflow through the full 6-node pipeline."""
    workflow_id = uuid4()
    state = await runner.launch(
        workflow_id=workflow_id,
        agent_id=request.agent_id,
        action=request.action,
        payload=request.payload,
    )
    return _to_summary(state)


@router.get("/{workflow_id}", response_model=WorkflowSummary)
async def get_workflow(workflow_id: UUID) -> WorkflowSummary:
    """Retrieve current workflow state."""
    state = await runner.get_state(workflow_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return _to_summary(state)


@router.post("/{workflow_id}/approve", response_model=WorkflowSummary)
async def approve_workflow(workflow_id: UUID, approval: ApprovalRequest) -> WorkflowSummary:
    """Human approval gate — resume a workflow waiting at human_gate.

    The workflow must be in awaiting_approval status (interrupted before human_gate node).
    """
    # Verify workflow exists and is waiting
    state = await runner.get_state(workflow_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Workflow not found")

    current_status = state.get("status", WorkflowStatus.PENDING)
    # Interrupted workflows are still RUNNING (interrupted before human_gate)
    if current_status not in (WorkflowStatus.RUNNING, WorkflowStatus.AWAITING_APPROVAL):
        raise HTTPException(
            status_code=409,
            detail=f"Workflow status is '{current_status}', cannot approve",
        )

    # T-012: Self-approval prevention — requester cannot approve their own workflow
    if state.get("agent_id") == approval.reviewer_id:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Self-approval denied: reviewer '{approval.reviewer_id}' "
                f"is the same as the requesting agent"
            ),
        )

    result = await runner.resume(
        workflow_id=workflow_id,
        approved=approval.approved,
        reviewer_id=approval.reviewer_id,
        reason=approval.reason,
    )
    return _to_summary(result)


@router.get("/{workflow_id}/evidence", response_model=EvidencePackage)
async def get_evidence(workflow_id: UUID) -> EvidencePackage:
    """Export the full hash-chained audit trail for a workflow (EV-05)."""
    wid = str(workflow_id)
    chain = _audit_chains.get(wid)
    if chain is None:
        raise HTTPException(status_code=404, detail="No audit chain found for this workflow")

    return EvidencePackage(
        workflow_id=wid,
        chain_valid=chain.verify(),
        entries=chain.export(),
    )
