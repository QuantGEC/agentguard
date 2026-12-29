"""Prometheus metric definitions and increment helpers for AgentGuard.

All Prometheus ``Counter`` and ``Gauge`` objects are defined here as
module-level singletons.  Both the FastAPI ``/metrics`` route and the
workflow ``nodes.py`` import from this module — keeping the metric
definitions in one place and avoiding circular imports.

Metrics exposed:

    agentguard_workflows_created_total
        Counter, labels: agent_id, action.
        Incremented once per new workflow launched via the control plane.

    agentguard_policy_decisions_total
        Counter, labels: decision (ALLOW / DENY / REVIEW).
        Incremented once per OPA policy evaluation.

    agentguard_audit_entries_total
        Counter, no labels.
        Incremented for each entry appended to any audit chain.

    agentguard_workflows_approved_total
        Counter, labels: approved (true / false).
        Incremented when a human reviewer submits an approval decision.

    agentguard_emergency_stop_active
        Gauge, no labels. 1 when the emergency stop circuit-breaker is
        active, 0 otherwise.

Usage::

    from agentguard.observability.metrics import record_workflow_created
    record_workflow_created(agent_id="pm-agent-1", action="allocate")
"""

from __future__ import annotations

from prometheus_client import Counter, Gauge

# ---------------------------------------------------------------------------
# Metric definitions
# ---------------------------------------------------------------------------

workflows_created: Counter = Counter(
    "agentguard_workflows_created_total",
    "Total workflows launched through the control plane",
    ["agent_id", "action"],
)

policy_decisions: Counter = Counter(
    "agentguard_policy_decisions_total",
    "Total OPA policy evaluation decisions",
    ["decision"],
)

audit_entries_total: Counter = Counter(
    "agentguard_audit_entries_total",
    "Total entries appended across all audit chains",
)

workflows_approved: Counter = Counter(
    "agentguard_workflows_approved_total",
    "Total human approval decisions recorded",
    ["approved"],
)

emergency_stop_active: Gauge = Gauge(
    "agentguard_emergency_stop_active",
    "1 when the emergency stop circuit-breaker is active, 0 otherwise",
)

# ---------------------------------------------------------------------------
# Increment helpers — thin wrappers so callers never touch prometheus_client
# directly, making it easy to swap the metrics backend in future.
# ---------------------------------------------------------------------------


def record_workflow_created(agent_id: str, action: str) -> None:
    """Increment the workflows_created counter for the given agent and action."""
    try:
        workflows_created.labels(agent_id=agent_id, action=action).inc()
    except Exception:  # noqa: BLE001
        pass  # metrics must never break the workflow


def record_policy_decision(decision: str) -> None:
    """Increment the policy_decisions counter for the given decision string."""
    try:
        policy_decisions.labels(decision=str(decision)).inc()
    except Exception:  # noqa: BLE001
        pass


def record_audit_entry() -> None:
    """Increment the audit_entries_total counter."""
    try:
        audit_entries_total.inc()
    except Exception:  # noqa: BLE001
        pass


def record_approval_decision(approved: bool) -> None:
    """Increment the workflows_approved counter."""
    try:
        workflows_approved.labels(approved=str(approved).lower()).inc()
    except Exception:  # noqa: BLE001
        pass


def set_emergency_stop(active: bool) -> None:
    """Set the emergency_stop_active gauge to 1 (active) or 0 (clear)."""
    try:
        emergency_stop_active.set(1 if active else 0)
    except Exception:  # noqa: BLE001
        pass
