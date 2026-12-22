"""Workflow management endpoints (Phase 1 stubs)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from agentguard.core.models import ApprovalRequest, WorkflowState, WorkflowStatus

router = APIRouter(prefix="/workflows")

# In-memory store for Phase 0 — replace with PostgreSQL in Phase 1
_workflows: dict[UUID, WorkflowState] = {}


@router.get("/{workflow_id}", response_model=WorkflowState)
async def get_workflow(workflow_id: UUID) -> WorkflowState:
    """Retrieve workflow state by ID."""
    if workflow_id not in _workflows:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return _workflows[workflow_id]


@router.post("/{workflow_id}/approve", response_model=WorkflowState)
async def approve_workflow(workflow_id: UUID, approval: ApprovalRequest) -> WorkflowState:
    """Human approval gate — approve or reject a pending workflow."""
    if workflow_id not in _workflows:
        raise HTTPException(status_code=404, detail="Workflow not found")

    workflow = _workflows[workflow_id]
    if workflow.status != WorkflowStatus.AWAITING_APPROVAL:
        raise HTTPException(
            status_code=409,
            detail=f"Workflow is {workflow.status}, not awaiting_approval",
        )

    new_status = WorkflowStatus.APPROVED if approval.approved else WorkflowStatus.REJECTED
    updated = workflow.model_copy(update={"status": new_status})
    _workflows[workflow_id] = updated
    return updated


class WorkflowCreateRequest(BaseModel):
    agent_id: str
    action: str
    payload: dict = {}


@router.post("/", response_model=WorkflowState, status_code=201)
async def create_workflow(request: WorkflowCreateRequest) -> WorkflowState:
    """Create and register a new workflow run."""
    workflow = WorkflowState(
        agent_id=request.agent_id,
        action=request.action,
        payload=request.payload,
    )
    _workflows[workflow.id] = workflow
    return workflow
