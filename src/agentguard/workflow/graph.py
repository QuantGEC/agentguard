"""AgentGuard LangGraph workflow graph.

Assembles the 6-node investment workflow with durable checkpointed state.
The checkpointer backend is selected at runtime by
:func:`agentguard.workflow.runner._make_checkpointer_cm`:

* Development / CI — ``AsyncSqliteSaver`` (local file, no external deps)
* Production      — ``AsyncPostgresSaver`` (PostgreSQL, multi-replica safe)

Graph structure::

  intake → research_agent → financial_check
                                  ↓ (clean)       ↓ (violations)
                            policy_check  →   audit_close
                                  ↓ (ALLOW)
                             human_gate
                                  ↓
                             audit_close
"""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from agentguard.workflow.nodes import (
    audit_close_node,
    financial_check_node,
    human_gate_node,
    intake_node,
    policy_check_node,
    research_agent_node,
    route_after_financial_check,
    route_after_policy_check,
)
from agentguard.workflow.state import WorkflowRunState

#: Default SQLite checkpoint file used in development and CI.
CHECKPOINT_DB = "agentguard_checkpoints.db"


def build_graph() -> StateGraph:
    """Construct and return an *uncompiled* :class:`~langgraph.graph.StateGraph`.

    The graph must be compiled with a checkpointer before use::

        graph = build_graph().compile(
            checkpointer=checkpointer,
            interrupt_before=["human_gate"],
        )

    Callers should use :class:`~agentguard.workflow.runner.WorkflowRunner`
    rather than compiling the graph directly — the runner manages the full
    checkpointer lifecycle.

    Returns:
        An uncompiled ``StateGraph[WorkflowRunState]``.
    """
    g = StateGraph(WorkflowRunState)

    g.add_node("intake", intake_node)
    g.add_node("research_agent", research_agent_node)
    g.add_node("financial_check", financial_check_node)
    g.add_node("policy_check", policy_check_node)
    g.add_node("human_gate", human_gate_node)
    g.add_node("audit_close", audit_close_node)

    g.add_edge(START, "intake")
    g.add_edge("intake", "research_agent")
    g.add_edge("research_agent", "financial_check")

    g.add_conditional_edges(
        "financial_check",
        route_after_financial_check,
        {"policy_check": "policy_check", "audit_close": "audit_close"},
    )

    g.add_conditional_edges(
        "policy_check",
        route_after_policy_check,
        {"human_gate": "human_gate", "audit_close": "audit_close"},
    )

    g.add_edge("human_gate", "audit_close")
    g.add_edge("audit_close", END)

    return g


async def get_compiled_graph():
    """Async generator that yields ``(graph, checkpointer)`` for standalone use.

    Uses the same environment-aware checkpointer as :class:`WorkflowRunner`.
    Intended for scripts, notebooks, and integration tests that need direct
    graph access without the full application stack.

    Yields:
        Tuple of ``(compiled_graph, checkpointer)`` inside an async context.

    Example::

        async for graph, _ in get_compiled_graph():
            result = await graph.ainvoke(initial_state, config=config)
    """
    from agentguard.workflow.runner import _make_checkpointer_cm

    async with _make_checkpointer_cm(CHECKPOINT_DB) as checkpointer:
        graph = build_graph().compile(
            checkpointer=checkpointer,
            interrupt_before=["human_gate"],
        )
        yield graph, checkpointer
