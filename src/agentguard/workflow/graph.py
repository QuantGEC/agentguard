"""AgentGuard LangGraph workflow graph.

Assembles the 6-node investment workflow with SQLite-backed durable state
(swap to AsyncPostgresSaver for production).

Graph structure:
  intake → research_agent → financial_check
      ↓ (violations)              ↓ (clean)
  audit_close ←── policy_check
                      ↓ (DENY)        ↓ (ALLOW)
                  audit_close      human_gate
                                       ↓
                                   audit_close
"""

from __future__ import annotations

from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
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

# SQLite path for dev checkpointing (Phase 2: swap to AsyncPostgresSaver)
CHECKPOINT_DB = "agentguard_checkpoints.db"


def build_graph() -> StateGraph:
    """Construct the StateGraph (not compiled — caller must compile with checkpointer)."""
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
    """Return a compiled graph with SQLite checkpointer (async context manager)."""
    async with AsyncSqliteSaver.from_conn_string(CHECKPOINT_DB) as checkpointer:
        graph = build_graph().compile(
            checkpointer=checkpointer,
            interrupt_before=["human_gate"],
        )
        yield graph, checkpointer
