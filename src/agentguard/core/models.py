"""Shared domain models for AgentGuard."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class PolicyDecision(StrEnum):
    ALLOW = "allow"
    DENY = "deny"
    ESCALATE = "escalate"


class WorkflowStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    COMPLETED = "completed"
    FAILED = "failed"


class PolicyCheckRequest(BaseModel):
    """Payload sent to the OPA policy check endpoint."""

    agent_id: str
    action: str
    payload: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)


class PolicyCheckResponse(BaseModel):
    """Response from an OPA policy evaluation."""

    decision: PolicyDecision
    policy_path: str
    violations: list[str] = Field(default_factory=list)
    latency_ms: float = 0.0
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class WorkflowState(BaseModel):
    """Durable state for a single agent workflow run."""

    id: UUID = Field(default_factory=uuid4)
    status: WorkflowStatus = WorkflowStatus.PENDING
    agent_id: str
    action: str
    payload: dict[str, Any] = Field(default_factory=dict)
    policy_decision: PolicyDecision | None = None
    audit_chain_tip: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ApprovalRequest(BaseModel):
    """Human-in-the-loop approval or rejection."""

    approved: bool
    reviewer_id: str
    reason: str | None = None
