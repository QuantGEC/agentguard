"""LangGraph workflow state definition."""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from langgraph.graph.message import add_messages
from typing_extensions import TypedDict

from agentguard.core.models import PolicyDecision, WorkflowStatus


class WorkflowRunState(TypedDict):
    """Mutable state threaded through all 6 workflow nodes."""

    # Identity
    workflow_id: str          # UUID as str (LangGraph thread_id)
    agent_id: str
    action: str
    payload: dict[str, Any]

    # Research
    research_summary: str | None
    research_latency_ms: float

    # Financial check
    financial_passed: bool
    financial_violations: list[str]

    # Policy (OPA)
    policy_decision: PolicyDecision | None
    policy_violations: list[str]
    policy_latency_ms: float

    # Human gate
    human_approved: bool | None
    reviewer_id: str | None
    reviewer_reason: str | None

    # Audit
    audit_entries: list[str]   # entry hashes, in order
    audit_chain_tip: str

    # Lifecycle
    status: WorkflowStatus
    error: str | None
