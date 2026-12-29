"""Workflow runner — manages graph lifecycle and approval resumption.

Checkpointer selection
-----------------------
The runner selects a durable checkpointer at startup based on
``AGENTGUARD_ENV``:

* ``"production"`` — :class:`langgraph.checkpoint.postgres.aio.AsyncPostgresSaver`
  backed by the PostgreSQL instance configured via the ``AGENTGUARD_POSTGRES_*``
  environment variables.  Provides crash-safe, multi-replica state storage.

* Any other value (default ``"development"``) — ``AsyncSqliteSaver`` writing
  to a local SQLite file (``agentguard_checkpoints.db``).  Zero external
  dependencies; suitable for local development and CI.

To point a non-production environment at PostgreSQL, set
``AGENTGUARD_ENV=staging`` **and** the ``AGENTGUARD_POSTGRES_*`` variables.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import structlog
from langgraph.types import Command

from agentguard.core.models import WorkflowStatus
from agentguard.workflow import budget as budget_tracker
from agentguard.workflow.graph import CHECKPOINT_DB, build_graph
from agentguard.workflow.state import WorkflowRunState

log = structlog.get_logger(__name__)


def _make_checkpointer_cm(checkpoint_db: str):  # type: ignore[return]
    """Return an async context manager for the appropriate checkpointer.

    In production the PostgreSQL checkpointer is used; in all other
    environments a local SQLite file is used so the app starts without
    any external dependencies.

    Args:
        checkpoint_db: SQLite file path, used in non-production environments.

    Returns:
        An async context manager whose ``__aenter__`` yields the checkpointer
        instance and whose ``__aexit__`` releases all connections.
    """
    from agentguard.core.config import settings

    if settings.env == "production":
        from langgraph.checkpoint.postgres.aio import (
            AsyncPostgresSaver,  # type: ignore[import-untyped]
        )

        log.info("checkpointer_postgres", dsn_host=settings.postgres_host)
        return AsyncPostgresSaver.from_conn_string(settings.checkpoint_dsn)

    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    log.info("checkpointer_sqlite", path=checkpoint_db)
    return AsyncSqliteSaver.from_conn_string(checkpoint_db)


class WorkflowRunner:
    """Owns the compiled LangGraph graph and checkpointer for the app lifetime.

    Lifecycle::

        runner = WorkflowRunner()
        await runner.start()   # called by FastAPI lifespan on startup
        ...
        await runner.stop()    # called by FastAPI lifespan on shutdown

    In production the graph is compiled against a PostgreSQL checkpointer;
    in development a local SQLite file is used instead.

    All public methods are safe to call concurrently — the underlying
    LangGraph compiled graph is thread/coroutine-safe after compilation.
    """

    def __init__(self, checkpoint_db: str = CHECKPOINT_DB) -> None:
        self._checkpoint_db = checkpoint_db
        self._cm = None           # async context manager from _make_checkpointer_cm
        self._checkpointer = None
        self._graph = None

    async def start(self) -> None:
        """Open the checkpointer connection and compile the LangGraph graph.

        Must be called exactly once before :meth:`launch` or :meth:`resume`.
        The FastAPI lifespan context manager handles this automatically.
        """
        self._cm = _make_checkpointer_cm(self._checkpoint_db)
        self._checkpointer = await self._cm.__aenter__()
        self._graph = build_graph().compile(
            checkpointer=self._checkpointer,
            interrupt_before=["human_gate"],
        )
        log.info("workflow_runner_started", checkpoint_db=self._checkpoint_db)

    async def stop(self) -> None:
        """Close the checkpointer and release all connections.

        Called by the FastAPI lifespan on application shutdown.
        """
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
        """Start a new workflow and run it until completion or the human gate.

        The graph executes synchronously up to the ``human_gate`` node, where
        LangGraph's ``interrupt()`` suspends execution and persists state.
        The caller should inspect ``result["status"]`` to determine whether
        the workflow is awaiting approval or has already completed.

        Args:
            workflow_id: Globally unique workflow identifier (UUID).
            agent_id: Identifier of the agent submitting the allocation.
            action: Action type, e.g. ``"allocate"``.
            payload: Raw allocation payload dict.
            estimated_cost_usd: Optional cost estimate for budget enforcement.
                Pass ``0.0`` (default) to skip the budget check.

        Returns:
            The final :class:`~agentguard.workflow.state.WorkflowRunState`
            after the graph run (which may be an interrupted-at-human-gate state).

        Raises:
            RuntimeError: If called before :meth:`start`, or if the agent's
                budget would be exceeded.
        """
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

        # T-022: Idempotency guard — if this workflow already has a checkpoint,
        # return the existing state rather than re-running the graph.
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
        """Resume a workflow that is interrupted at the human approval gate.

        Delivers the reviewer's decision to the suspended ``human_gate`` node
        via LangGraph's ``Command(resume=...)`` mechanism, then continues
        execution through ``audit_close``.

        Args:
            workflow_id: UUID of the workflow to resume.
            approved: ``True`` to approve, ``False`` to reject.
            reviewer_id: Identifier of the human reviewer.
            reason: Optional free-text justification for the decision.

        Returns:
            The completed :class:`~agentguard.workflow.state.WorkflowRunState`.

        Raises:
            RuntimeError: If called before :meth:`start`.
        """
        if self._graph is None:
            raise RuntimeError("WorkflowRunner not started")

        config = {"configurable": {"thread_id": str(workflow_id)}}
        result = await self._graph.ainvoke(
            Command(resume={"approved": approved, "reviewer_id": reviewer_id, "reason": reason}),
            config=config,
        )
        return result  # type: ignore[return-value]

    async def get_state(self, workflow_id: UUID) -> WorkflowRunState | None:
        """Retrieve the current persisted state snapshot for a workflow.

        Returns ``None`` when the runner has not been started or when no
        checkpoint exists for the given workflow ID.

        Args:
            workflow_id: UUID of the workflow to query.

        Returns:
            The last persisted :class:`~agentguard.workflow.state.WorkflowRunState`,
            or ``None`` if the workflow does not exist.
        """
        if self._graph is None:
            return None
        config = {"configurable": {"thread_id": str(workflow_id)}}
        snapshot = await self._graph.aget_state(config)
        if snapshot is None or not snapshot.values:
            return None
        return snapshot.values  # type: ignore[return-value]


# Global singleton — started/stopped by the FastAPI lifespan in api/main.py
runner = WorkflowRunner()
