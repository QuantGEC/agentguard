"""LangGraph node implementations for the AgentGuard investment workflow.

Node order::

  intake → research_agent → financial_check → policy_check → human_gate → audit_close

Each node receives the full :class:`~agentguard.workflow.state.WorkflowRunState`,
processes a subset of fields, and returns a dict of updates that LangGraph
merges back into the state.

Audit persistence
-----------------
Every node appends to an in-process :class:`~agentguard.audit.chain.AuditChain`.
At ``audit_close``, the full chain is batch-persisted to the configured
:class:`~agentguard.audit.pg_store.PgAuditStore` (SQLite in development,
PostgreSQL in production).  Call :func:`configure_audit_store` once at app
startup to wire the store; if it is never called, audit entries are still
recorded in memory and logged — they just won't be durable across restarts.

Violation alerting
------------------
Every OPA DENY event calls :func:`~agentguard.alerts.violation.emit_violation_alert`
(synchronous structlog emit) and, when ``AGENTGUARD_ALERT_WEBHOOK_URL`` is set,
:func:`~agentguard.alerts.violation.dispatch_violation_webhook` (async HTTP POST).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import structlog
from langgraph.types import interrupt

from agentguard.alerts.violation import dispatch_violation_webhook, emit_violation_alert
from agentguard.audit.chain import AuditChain
from agentguard.audit.pg_store import PgAuditStore
from agentguard.core.config import settings
from agentguard.core.models import PolicyCheckRequest, PolicyDecision, WorkflowStatus
from agentguard.financial.limits import AllocationRequest, check_limits
from agentguard.observability.metrics import (
    record_approval_decision,
    record_audit_entry,
    record_policy_decision,
    record_workflow_created,
)
from agentguard.policy.opa_client import OPAClient
from agentguard.workflow import emergency
from agentguard.workflow.state import WorkflowRunState

log = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Module-level singletons — injected at startup via configure_* helpers
# ---------------------------------------------------------------------------

#: OPA policy client — shared across all node invocations.
_opa_client: OPAClient = OPAClient()

#: Audit event store — set by :func:`configure_audit_store` during app startup.
#: ``None`` until configured; audit entries are still recorded in memory when
#: unset but will not survive process restarts.
_pg_store: PgAuditStore | None = None

# Per-workflow in-memory audit chains — keyed by workflow_id string.
_audit_chains: dict[str, AuditChain] = {}


def configure_audit_store(store: PgAuditStore) -> None:
    """Inject the audit event store for durable chain persistence.

    Call once from the application lifespan (after :meth:`PgAuditStore.initialize`)
    before serving any requests.  Idempotent — safe to call multiple times
    (e.g. in test setUp).

    Args:
        store: An initialised :class:`~agentguard.audit.pg_store.PgAuditStore`.
    """
    global _pg_store
    _pg_store = store


def _chain(workflow_id: str) -> AuditChain:
    """Return (or create) the in-memory audit chain for *workflow_id*."""
    if workflow_id not in _audit_chains:
        _audit_chains[workflow_id] = AuditChain()
    return _audit_chains[workflow_id]


# ---------------------------------------------------------------------------
# Node 1: intake
# ---------------------------------------------------------------------------


def intake_node(state: WorkflowRunState) -> dict[str, Any]:
    """Validate and normalise the incoming request; open the audit chain."""
    wid = state["workflow_id"]
    log.info("workflow_intake", workflow_id=wid, action=state["action"])

    # T-026: Emergency stop — block new orders when circuit breaker is active
    if emergency.is_active():
        err_msg = f"Emergency stop active: {emergency.reason()}"
        log.warning("emergency_stop_blocked", workflow_id=wid, reason=emergency.reason())
        chain = _chain(wid)
        entry = chain.append(
            actor="agentguard.emergency",
            action="emergency_stop",
            payload={"reason": emergency.reason()},
        )
        return {
            "status": WorkflowStatus.FAILED,
            "error": err_msg,
            "audit_entries": [entry.entry_hash],
            "audit_chain_tip": entry.entry_hash,
            "payload_hash": None,
            "approval_requested_at": None,
        }

    # T-015: Hash the payload at intake to detect later modification
    payload_json = json.dumps(state["payload"], sort_keys=True, default=str)
    payload_hash = hashlib.sha256(payload_json.encode()).hexdigest()

    chain = _chain(wid)
    entry = chain.append(
        actor=state["agent_id"],
        action="intake",
        payload={
            "action": state["action"],
            "payload": state["payload"],
            "payload_hash": payload_hash,
        },
    )

    record_workflow_created(agent_id=state["agent_id"], action=state["action"])
    record_audit_entry()

    return {
        "status": WorkflowStatus.RUNNING,
        "audit_entries": [entry.entry_hash],
        "audit_chain_tip": entry.entry_hash,
        "payload_hash": payload_hash,
        "approval_requested_at": None,
        "error": None,
    }


# ---------------------------------------------------------------------------
# Node 2: research_agent
# ---------------------------------------------------------------------------


def research_agent_node(state: WorkflowRunState) -> dict[str, Any]:
    """Call the research agent LLM (or sandbox mock if no key configured).

    Wraps the LLM call with Langfuse tracing when credentials are present.
    """
    wid = state["workflow_id"]
    payload = state["payload"]
    start = time.perf_counter()

    research_summary = _run_research(state["agent_id"], state["action"], payload)

    # T-020: Detect canary tokens / secrets leaking through research output
    research_summary = _redact_secrets(wid, research_summary)

    latency_ms = round((time.perf_counter() - start) * 1000, 2)
    log.info("research_complete", workflow_id=wid, latency_ms=latency_ms)

    chain = _chain(wid)
    entry = chain.append(
        actor=state["agent_id"],
        action="research_complete",
        payload={"summary": research_summary[:200], "latency_ms": latency_ms},
    )

    return {
        "research_summary": research_summary,
        "research_latency_ms": latency_ms,
        "audit_entries": state["audit_entries"] + [entry.entry_hash],
        "audit_chain_tip": entry.entry_hash,
    }


_SECRET_PATTERNS = re.compile(
    r"(CANARY_[A-Z0-9]+|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|"
    r"-----BEGIN [A-Z ]+PRIVATE KEY-----|password\s*[:=]\s*\S+)",
    re.IGNORECASE,
)


def _redact_secrets(workflow_id: str, text: str) -> str:
    """Redact known secret/canary patterns from research output (T-020)."""
    redacted, count = _SECRET_PATTERNS.subn("[REDACTED]", text)
    if count:
        log.warning("secret_redacted", workflow_id=workflow_id, pattern_count=count)
    return redacted


def _run_research(agent_id: str, action: str, payload: dict[str, Any]) -> str:
    """Run research via Anthropic Claude, falling back to a deterministic mock."""
    try:
        import anthropic

        api_key = getattr(settings, "anthropic_api_key", None)
        if not api_key:
            raise ValueError("no key")

        client = anthropic.Anthropic(api_key=api_key)
        msg = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=256,
            messages=[
                {
                    "role": "user",
                    "content": (
                        f"You are a portfolio research agent. Briefly analyse this allocation request "
                        f"and return 2-3 sentences of research summary.\n\n"
                        f"Action: {action}\nPayload: {payload}"
                    ),
                }
            ],
        )
        return msg.content[0].text

    except Exception:
        # Deterministic mock — always usable without API keys
        symbol = payload.get("symbol", "UNKNOWN")
        qty = payload.get("quantity", 0)
        price = payload.get("price", 0)
        return (
            f"Research summary for {symbol}: proposed allocation of {qty} shares at ${price}. "
            f"Based on current market conditions, the position appears within normal risk parameters. "
            f"Recommend proceeding subject to policy and limit checks."
        )


# ---------------------------------------------------------------------------
# Node 3: financial_check
# ---------------------------------------------------------------------------


def financial_check_node(state: WorkflowRunState) -> dict[str, Any]:
    """Run Python-side Decimal limit checks. Fast path: deny without hitting OPA."""
    wid = state["workflow_id"]
    payload = state["payload"]

    try:
        available_cash = None
        if "available_cash" in payload:
            available_cash = Decimal(str(payload["available_cash"]))

        valuation_ts = None
        if "valuation_timestamp" in payload:
            raw_ts = payload["valuation_timestamp"]
            if isinstance(raw_ts, str):
                valuation_ts = datetime.fromisoformat(raw_ts)
            elif isinstance(raw_ts, datetime):
                valuation_ts = raw_ts

        req = AllocationRequest(
            agent_id=state["agent_id"],
            symbol=str(payload.get("symbol", "UNKNOWN")),
            quantity=Decimal(str(payload.get("quantity", 0))),
            price=Decimal(str(payload.get("price", 0))),
            portfolio_nav=Decimal(str(payload.get("portfolio_nav", 1_000_000))),
            current_sector_exposure_pct=Decimal(str(payload.get("sector_exposure_pct", 0))),
            current_leverage=Decimal(str(payload.get("leverage", "1.00"))),
            available_cash=available_cash,
            valuation_timestamp=valuation_ts,
        )
        result = check_limits(req)
        violations = [v.message for v in result.violations]
        passed = result.passed
    except Exception as exc:
        log.error("financial_check_error", workflow_id=wid, error=str(exc))
        violations = [f"Financial check error: {exc}"]
        passed = False

    chain = _chain(wid)
    entry = chain.append(
        actor="agentguard.financial",
        action="financial_check",
        payload={"passed": passed, "violations": violations},
    )

    log.info("financial_check_done", workflow_id=wid, passed=passed, violations=violations)

    return {
        "financial_passed": passed,
        "financial_violations": violations,
        "audit_entries": state["audit_entries"] + [entry.entry_hash],
        "audit_chain_tip": entry.entry_hash,
    }


# ---------------------------------------------------------------------------
# Node 4: policy_check
# ---------------------------------------------------------------------------


async def policy_check_node(state: WorkflowRunState) -> dict[str, Any]:
    """Evaluate OPA policies. Fail-closed — OPA unreachable = DENY."""
    wid = state["workflow_id"]
    payload = state["payload"]

    opa_input = PolicyCheckRequest(
        agent_id=state["agent_id"],
        action=state["action"],
        payload={
            "action": state["action"],
            "single_name_pct": float(payload.get("concentration_pct", 0)),
            "sector_pct": float(payload.get("sector_exposure_pct", 0)),
            "leverage": float(payload.get("leverage", 1.0)),
        },
    )

    response = await _opa_client.check(opa_input)

    chain = _chain(wid)
    entry = chain.append(
        actor="agentguard.opa",
        action="policy_check",
        payload={
            "decision": response.decision,
            "violations": response.violations,
            "latency_ms": response.policy_latency_ms
            if hasattr(response, "policy_latency_ms")
            else response.latency_ms,
        },
    )

    log.info(
        "policy_check_done",
        workflow_id=wid,
        decision=response.decision,
        violations=response.violations,
    )

    record_policy_decision(str(response.decision))
    record_audit_entry()

    # Emit structured alert on every DENY (FR-025, FR-026)
    if response.decision == PolicyDecision.DENY:
        alert = emit_violation_alert(
            workflow_id=wid,
            agent_id=state["agent_id"],
            action=state["action"],
            violations=response.violations,
            policy_path=response.policy_path,
            opa_input=opa_input.payload,
        )
        # Fan-out to external webhook when AGENTGUARD_ALERT_WEBHOOK_URL is set.
        # Best-effort: failures are logged but never propagate to the caller.
        if settings.alert_webhook_url:
            await dispatch_violation_webhook(alert, settings.alert_webhook_url)

    return {
        "policy_decision": response.decision,
        "policy_violations": response.violations,
        "policy_latency_ms": response.latency_ms,
        "audit_entries": state["audit_entries"] + [entry.entry_hash],
        "audit_chain_tip": entry.entry_hash,
    }


# ---------------------------------------------------------------------------
# Node 5: human_gate  (uses LangGraph interrupt)
# ---------------------------------------------------------------------------


def human_gate_node(state: WorkflowRunState) -> dict[str, Any]:
    """Pause workflow and await human approval.

    LangGraph's interrupt() saves state and raises NodeInterrupt.
    The workflow resumes when POST /workflows/{id}/approve is called,
    which invokes graph.invoke() with the approval payload as input.
    """
    wid = state["workflow_id"]
    log.info("human_gate_waiting", workflow_id=wid)

    # T-014: Record when approval was requested for TTL enforcement
    requested_at = datetime.now(UTC).isoformat()

    chain = _chain(wid)
    entry = chain.append(
        actor="agentguard.human_gate",
        action="approval_requested",
        payload={
            "action": state["action"],
            "policy_decision": str(state.get("policy_decision")),
            "research_summary": (state.get("research_summary") or "")[:200],
            "requested_at": requested_at,
        },
    )

    # interrupt() pauses execution here — resumes with the dict passed to graph.invoke()
    approval: dict[str, Any] = interrupt(
        {
            "workflow_id": wid,
            "action": state["action"],
            "research_summary": state.get("research_summary"),
            "policy_violations": state.get("policy_violations", []),
            "financial_violations": state.get("financial_violations", []),
            "prompt": "Review and approve or reject this allocation.",
            "requested_at": requested_at,
        }
    )

    approved: bool = approval.get("approved", False)
    reviewer_id: str = approval.get("reviewer_id", "unknown")
    reason: str | None = approval.get("reason")

    # T-014: Reject if the approval TTL has expired (default 60 min)
    ttl_seconds = approval.get("ttl_seconds", 3600)
    elapsed = (datetime.now(UTC) - datetime.fromisoformat(requested_at)).total_seconds()
    if elapsed > ttl_seconds:
        approved = False
        reason = f"Approval TTL expired: {int(elapsed)}s elapsed, limit {ttl_seconds}s"
        log.warning("approval_ttl_expired", workflow_id=wid, elapsed=elapsed)

    resume_entry = chain.append(
        actor=reviewer_id,
        action="approval_decision",
        payload={"approved": approved, "reason": reason},
    )

    record_approval_decision(approved)
    record_audit_entry()
    record_audit_entry()  # two entries: approval_requested + approval_decision

    return {
        "human_approved": approved,
        "reviewer_id": reviewer_id,
        "reviewer_reason": reason,
        "approval_requested_at": requested_at,
        "status": WorkflowStatus.APPROVED if approved else WorkflowStatus.REJECTED,
        "audit_entries": state["audit_entries"] + [entry.entry_hash, resume_entry.entry_hash],
        "audit_chain_tip": resume_entry.entry_hash,
    }


# ---------------------------------------------------------------------------
# Node 6: audit_close
# ---------------------------------------------------------------------------


async def audit_close_node(state: WorkflowRunState) -> dict[str, Any]:
    """Finalise the workflow, seal the audit chain, and persist all entries.

    This is the terminal node for every execution path.  It:

    1. Determines the final :class:`~agentguard.core.models.WorkflowStatus`
       from upstream node decisions.
    2. Appends the closing ``audit_close`` entry to the in-memory chain.
    3. Verifies the full hash chain end-to-end.
    4. Batch-persists every chain entry to the configured
       :class:`~agentguard.audit.pg_store.PgAuditStore` (if one is wired up).
       This is the durable write — entries are idempotent (``ON CONFLICT DO NOTHING``).

    Args:
        state: Current :class:`~agentguard.workflow.state.WorkflowRunState`.

    Returns:
        Dict update with ``status``, ``audit_entries``, and ``audit_chain_tip``.
    """
    wid = state["workflow_id"]

    # Determine final status from upstream decisions
    if state.get("error"):
        final_status = WorkflowStatus.FAILED
    elif state.get("human_approved") is False:
        final_status = WorkflowStatus.REJECTED
    elif state.get("human_approved") is True:
        final_status = WorkflowStatus.COMPLETED
    elif (
        not state.get("financial_passed", True)
        or state.get("policy_decision") == PolicyDecision.DENY
    ):
        final_status = WorkflowStatus.REJECTED
    else:
        final_status = WorkflowStatus.COMPLETED

    chain = _chain(wid)
    chain_valid = chain.verify()

    close_entry = chain.append(
        actor="agentguard",
        action="audit_close",
        payload={
            "final_status": str(final_status),
            "chain_length": len(chain),
            "chain_valid": chain_valid,
        },
    )

    # Batch-persist the full chain to the durable store.
    # Uses ON CONFLICT DO NOTHING so re-runs are safe.
    # Wrapped in a broad except so that a store outage never blocks workflow close.
    if _pg_store is not None:
        try:
            for entry in chain._entries:
                await _pg_store.persist(wid, entry)
            log.info("audit_chain_persisted", workflow_id=wid, entries=len(chain))
        except Exception as exc:
            log.warning("audit_chain_persist_failed", workflow_id=wid, error=str(exc))

    log.info(
        "workflow_closed",
        workflow_id=wid,
        status=final_status,
        chain_length=len(chain),
        chain_valid=chain_valid,
        chain_tip=close_entry.entry_hash[:16],
    )

    return {
        "status": final_status,
        "audit_entries": state["audit_entries"] + [close_entry.entry_hash],
        "audit_chain_tip": close_entry.entry_hash,
    }


# ---------------------------------------------------------------------------
# Conditional edge helpers
# ---------------------------------------------------------------------------


def route_after_financial_check(state: WorkflowRunState) -> str:
    """Skip OPA and go straight to audit_close if financial check failed."""
    if not state.get("financial_passed", True):
        return "audit_close"
    return "policy_check"


def route_after_policy_check(state: WorkflowRunState) -> str:
    """Skip human gate if OPA denied outright."""
    if state.get("policy_decision") == PolicyDecision.DENY:
        return "audit_close"
    return "human_gate"
