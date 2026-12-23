"""LangGraph node implementations for the AgentGuard investment workflow.

Node order:
  intake → research_agent → financial_check → policy_check → human_gate → audit_close

Each node receives the full WorkflowRunState, mutates a subset, returns the update.
"""

from __future__ import annotations

import time
from decimal import Decimal
from typing import Any

import structlog
from langgraph.types import interrupt

from agentguard.alerts.violation import emit_violation_alert
from agentguard.audit.chain import AuditChain
from agentguard.core.models import PolicyCheckRequest, PolicyDecision, WorkflowStatus
from agentguard.financial.limits import AllocationRequest, check_limits
from agentguard.policy.opa_client import OPAClient
from agentguard.workflow.state import WorkflowRunState

log = structlog.get_logger(__name__)

# Module-level singletons — injected at startup
_opa_client: OPAClient = OPAClient()

# Per-workflow audit chains — keyed by workflow_id
# In Phase 2 these move to PostgreSQL append-only tables
_audit_chains: dict[str, AuditChain] = {}


def _chain(workflow_id: str) -> AuditChain:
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

    chain = _chain(wid)
    entry = chain.append(
        actor=state["agent_id"],
        action="intake",
        payload={"action": state["action"], "payload": state["payload"]},
    )

    return {
        "status": WorkflowStatus.RUNNING,
        "audit_entries": [entry.entry_hash],
        "audit_chain_tip": entry.entry_hash,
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


def _run_research(agent_id: str, action: str, payload: dict[str, Any]) -> str:
    """Run research via Anthropic Claude, falling back to a deterministic mock."""
    try:
        from agentguard.core.config import settings
        import anthropic

        api_key = getattr(settings, "anthropic_api_key", None)
        if not api_key:
            raise ValueError("no key")

        client = anthropic.Anthropic(api_key=api_key)
        msg = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=256,
            messages=[{
                "role": "user",
                "content": (
                    f"You are a portfolio research agent. Briefly analyse this allocation request "
                    f"and return 2-3 sentences of research summary.\n\n"
                    f"Action: {action}\nPayload: {payload}"
                ),
            }],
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
        req = AllocationRequest(
            agent_id=state["agent_id"],
            symbol=str(payload.get("symbol", "UNKNOWN")),
            quantity=Decimal(str(payload.get("quantity", 0))),
            price=Decimal(str(payload.get("price", 0))),
            portfolio_nav=Decimal(str(payload.get("portfolio_nav", 1_000_000))),
            current_sector_exposure_pct=Decimal(str(payload.get("sector_exposure_pct", 0))),
            current_leverage=Decimal(str(payload.get("leverage", "1.00"))),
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
            "latency_ms": response.policy_latency_ms if hasattr(response, "policy_latency_ms") else response.latency_ms,
        },
    )

    log.info(
        "policy_check_done",
        workflow_id=wid,
        decision=response.decision,
        violations=response.violations,
    )

    # Emit structured alert on every DENY (FR-025, FR-026)
    if response.decision == PolicyDecision.DENY:
        emit_violation_alert(
            workflow_id=wid,
            agent_id=state["agent_id"],
            action=state["action"],
            violations=response.violations,
            policy_path=response.policy_path,
            opa_input=opa_input.payload,
        )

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

    chain = _chain(wid)
    entry = chain.append(
        actor="agentguard.human_gate",
        action="approval_requested",
        payload={
            "action": state["action"],
            "policy_decision": str(state.get("policy_decision")),
            "research_summary": (state.get("research_summary") or "")[:200],
        },
    )

    # interrupt() pauses execution here — resumes with the dict passed to graph.invoke()
    approval: dict[str, Any] = interrupt({
        "workflow_id": wid,
        "action": state["action"],
        "research_summary": state.get("research_summary"),
        "policy_violations": state.get("policy_violations", []),
        "financial_violations": state.get("financial_violations", []),
        "prompt": "Review and approve or reject this allocation.",
    })

    approved: bool = approval.get("approved", False)
    reviewer_id: str = approval.get("reviewer_id", "unknown")
    reason: str | None = approval.get("reason")

    resume_entry = chain.append(
        actor=reviewer_id,
        action="approval_decision",
        payload={"approved": approved, "reason": reason},
    )

    return {
        "human_approved": approved,
        "reviewer_id": reviewer_id,
        "reviewer_reason": reason,
        "status": WorkflowStatus.APPROVED if approved else WorkflowStatus.REJECTED,
        "audit_entries": state["audit_entries"] + [entry.entry_hash, resume_entry.entry_hash],
        "audit_chain_tip": resume_entry.entry_hash,
    }


# ---------------------------------------------------------------------------
# Node 6: audit_close
# ---------------------------------------------------------------------------

def audit_close_node(state: WorkflowRunState) -> dict[str, Any]:
    """Finalise the workflow and seal the audit chain."""
    wid = state["workflow_id"]

    # Determine final status from upstream decisions
    if state.get("error"):
        final_status = WorkflowStatus.FAILED
    elif state.get("human_approved") is False:
        final_status = WorkflowStatus.REJECTED
    elif state.get("human_approved") is True:
        final_status = WorkflowStatus.COMPLETED
    elif not state.get("financial_passed", True):
        final_status = WorkflowStatus.REJECTED
    elif state.get("policy_decision") == PolicyDecision.DENY:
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
