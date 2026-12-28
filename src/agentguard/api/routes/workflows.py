"""Workflow management endpoints — Phase 1 (LangGraph-backed)."""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from agentguard.api.dependencies import require_action, require_agent_token
from agentguard.auth.tokens import AgentToken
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
async def create_workflow(
    request: WorkflowCreateRequest,
    token: AgentToken = Depends(require_agent_token),
) -> WorkflowSummary:
    """Launch a new investment workflow through the full 6-node pipeline.

    Requires a Bearer JWT scoped to the requested action.  The token's
    ``agent_id`` must match ``request.agent_id`` — tokens cannot be used to
    act on behalf of a different agent identity.
    """
    # Verify token is scoped for the requested action
    require_action(token, request.action)

    # Prevent cross-agent impersonation: JWT identity must match the request body
    if token.agent_id != request.agent_id:
        raise HTTPException(
            status_code=403,
            detail="Token agent_id does not match request agent_id",
        )

    workflow_id = uuid4()
    state = await runner.launch(
        workflow_id=workflow_id,
        agent_id=request.agent_id,
        action=request.action,
        payload=request.payload,
    )
    return _to_summary(state)


@router.get("/{workflow_id}", response_model=WorkflowSummary)
async def get_workflow(
    workflow_id: UUID,
    _token: AgentToken = Depends(require_agent_token),
) -> WorkflowSummary:
    """Retrieve current workflow state.

    Requires a valid Bearer JWT; any scoped token is accepted for read access.
    """
    state = await runner.get_state(workflow_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return _to_summary(state)


@router.post("/{workflow_id}/approve", response_model=WorkflowSummary)
async def approve_workflow(
    workflow_id: UUID,
    approval: ApprovalRequest,
    token: AgentToken = Depends(require_agent_token),
) -> WorkflowSummary:
    """Human approval gate — resume a workflow waiting at human_gate.

    The workflow must be in ``RUNNING`` or ``AWAITING_APPROVAL`` status
    (interrupted before the ``human_gate`` node).

    Self-approval is blocked at two independent layers:

    1. **Request-body check**: ``reviewer_id`` must differ from the workflow's
       ``agent_id`` stored in state (guards against direct API abuse).
    2. **JWT identity check**: the reviewer's JWT ``agent_id`` must differ from
       the workflow's originating ``agent_id`` (guards against token substitution).
    """
    # Verify the reviewer's token is scoped for the approve action
    require_action(token, "approve")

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

    # T-012 (layer 1): Self-approval prevention via request body — reviewer_id cannot
    # match the originating agent_id stored in workflow state
    if state.get("agent_id") == approval.reviewer_id:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Self-approval denied: reviewer '{approval.reviewer_id}' "
                f"is the same as the requesting agent"
            ),
        )

    # T-012 (layer 2): JWT identity self-approval check — the reviewer's token
    # agent_id must not match the workflow's originating agent_id
    if token.agent_id == state.get("agent_id"):
        raise HTTPException(
            status_code=403,
            detail=(
                "Self-approval denied: reviewer JWT identity matches the requesting agent"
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
async def get_evidence(
    workflow_id: UUID,
    _token: AgentToken = Depends(require_agent_token),
) -> EvidencePackage:
    """Export the full hash-chained audit trail for a workflow (EV-05).

    Requires a valid Bearer JWT; any scoped token is accepted for read access.
    """
    wid = str(workflow_id)
    chain = _audit_chains.get(wid)
    if chain is None:
        raise HTTPException(status_code=404, detail="No audit chain found for this workflow")

    return EvidencePackage(
        workflow_id=wid,
        chain_valid=chain.verify(),
        entries=chain.export(),
    )
