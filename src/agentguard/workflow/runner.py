"""Workflow runner — manages graph lifecycle and approval resumption."""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

import structlog
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command

from agentguard.core.models import WorkflowStatus
from agentguard.workflow import budget as budget_tracker
from agentguard.workflow.graph import CHECKPOINT_DB, build_graph
from agentguard.workflow.state import WorkflowRunState

log = structlog.get_logger(__name__)


class WorkflowRunner:
    """Owns the compiled LangGraph + checkpointer connection for the app lifetime."""

    def __init__(self, checkpoint_db: str = CHECKPOINT_DB) -> None:
        self._checkpoint_db = checkpoint_db
        self._cm = None          # _AsyncGeneratorContextManager
        self._checkpointer = None
        self._graph = None

    async def start(self) -> None:
        """Open checkpointer and compile graph. Call once at startup."""
        # from_conn_string is an @asynccontextmanager — store it, then enter it
        self._cm = AsyncSqliteSaver.from_conn_string(self._checkpoint_db)
        self._checkpointer = await self._cm.__aenter__()
        self._graph = build_graph().compile(
            checkpointer=self._checkpointer,
            interrupt_before=["human_gate"],
        )
        log.info("workflow_runner_started", checkpoint_db=self._checkpoint_db)

    async def stop(self) -> None:
        """Close checkpointer. Call at shutdown."""
        if self._cm is not None:
            await self._cm.__aexit__(None, None, None)
            self._cm = None
            self._checkpointer = None
            self._graph = None
        log.info("workflow_runner_stopped")

    async def launch(
        self,
        workflow_id: UUID,
        agent_id: str,
        action: str,
        payload: dict[str, Any],
        estimated_cost_usd: float = 0.0,
    ) -> WorkflowRunState:
        """Start a new workflow. Returns state after first run (may be interrupted at human_gate)."""
        if self._graph is None:
            raise RuntimeError("WorkflowRunner not started — call await runner.start() first")

        # T-028: Budget enforcement — block before graph execution
        if estimated_cost_usd > 0 and budget_tracker.would_exceed(agent_id, estimated_cost_usd):
            remaining = budget_tracker.get_remaining(agent_id)
            raise RuntimeError(
                f"Budget exceeded for agent '{agent_id}': "
                f"estimated ${estimated_cost_usd:.2f}, remaining ${remaining:.2f}"
            )

        initial: WorkflowRunState = {
            "workflow_id": str(workflow_id),
            "agent_id": agent_id,
            "action": action,
            "payload": payload,
            "research_summary": None,
            "research_latency_ms": 0.0,
            "financial_passed": True,
            "financial_violations": [],
            "policy_decision": None,
            "policy_violations": [],
            "policy_latency_ms": 0.0,
            "human_approved": None,
            "reviewer_id": None,
            "reviewer_reason": None,
            "audit_entries": [],
            "audit_chain_tip": "0" * 64,
            "payload_hash": None,
            "approval_requested_at": None,
            "status": WorkflowStatus.PENDING,
            "error": None,
        }

        config = {"configurable": {"thread_id": str(workflow_id)}}

        # T-022: Idempotency guard — if this workflow already exists, return existing state
        existing = await self._graph.aget_state(config)
        if existing is not None and existing.values:
            log.info("workflow_already_exists_returning_checkpoint", workflow_id=str(workflow_id))
            return existing.values  # type: ignore[return-value]

        result = await self._graph.ainvoke(initial, config=config)
        return result  # type: ignore[return-value]

    async def resume(
        self,
        workflow_id: UUID,
        approved: bool,
        reviewer_id: str,
        reason: str | None,
    ) -> WorkflowRunState:
        """Resume a workflow interrupted at human_gate."""
        if self._graph is None:
            raise RuntimeError("WorkflowRunner not started")

        config = {"configurable": {"thread_id": str(workflow_id)}}
        result = await self._graph.ainvoke(
            Command(resume={"approved": approved, "reviewer_id": reviewer_id, "reason": reason}),
            config=config,
        )
        return result  # type: ignore[return-value]

    async def get_state(self, workflow_id: UUID) -> WorkflowRunState | None:
        """Retrieve the current persisted state for a workflow."""
        if self._graph is None:
            return None
        config = {"configurable": {"thread_id": str(workflow_id)}}
        snapshot = await self._graph.aget_state(config)
        if snapshot is None or not snapshot.values:
            return None
        return snapshot.values  # type: ignore[return-value]


# Global singleton — started/stopped by FastAPI lifespan
runner = WorkflowRunner()
