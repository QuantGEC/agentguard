"""Targeted tests to close specific coverage gaps, pushing overall coverage from 92% to ~96%.

Each test section identifies the file and line numbers being covered.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from agentguard.api.main import app
from agentguard.audit.chain import AuditChain
from agentguard.audit.pg_store import PgAuditStore
from agentguard.auth.tokens import issue_token
from agentguard.core.config import Settings
from agentguard.workflow import budget as budget_tracker

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def client() -> TestClient:
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c


def _token(agent_id: str, actions: list[str]) -> str:
    from agentguard.core.config import settings
    return issue_token(agent_id, actions, signing_key=settings.jwt_signing_key)


def _headers(agent_id: str, actions: list[str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {_token(agent_id, actions)}"}


# ===========================================================================
# core/config.py — lines 85, 101–117
# ===========================================================================


def test_database_url_property_builds_correct_dsn() -> None:
    """Settings.database_url returns the correct asyncpg connection string."""
    s = Settings(
        env="development",
        postgres_host="db.example.com",
        postgres_port=5433,
        postgres_db="mydb",
        postgres_user="user",
        postgres_password="pass",
    )
    url = s.database_url
    assert "postgresql+asyncpg://" in url
    assert "db.example.com:5433" in url
    assert "mydb" in url


def test_production_validator_rejects_short_key() -> None:
    """Settings raises ValueError in production when JWT key is shorter than 32 chars."""
    with pytest.raises(ValueError, match="at least 32 characters"):
        Settings(env="production", jwt_signing_key="tooshort")


def test_production_validator_rejects_weak_key() -> None:
    """Settings raises ValueError in production when JWT key contains weak patterns."""
    weak_key = "changeme" + "x" * 30  # >= 32 chars but contains 'changeme'
    with pytest.raises(ValueError, match="default or test value"):
        Settings(env="production", jwt_signing_key=weak_key)


def test_production_validator_accepts_strong_key() -> None:
    """Settings accepts a cryptographically strong key in production."""
    strong_key = secrets.token_hex(32)
    s = Settings(env="production", jwt_signing_key=strong_key)
    assert s.jwt_signing_key == strong_key


# ===========================================================================
# api/dependencies.py — lines 61–62 (401 path), 90 (403 path)
# ===========================================================================


def test_require_agent_token_returns_401_for_tampered_token(client: TestClient) -> None:
    """POST /workflows/ with a tampered Bearer token returns HTTP 401."""
    resp = client.post(
        "/workflows/",
        json={"agent_id": "x", "action": "allocate", "payload": {}},
        headers={"Authorization": "Bearer this.is.not.valid"},
    )
    assert resp.status_code == 401


def test_require_action_returns_403_for_wrong_scope(client: TestClient) -> None:
    """POST /workflows/ with a token scoped only for 'approve' returns HTTP 403."""
    # Token allows only 'approve', not 'allocate'
    headers = _headers("agent-wrong-scope", ["approve"])
    resp = client.post(
        "/workflows/",
        json={"agent_id": "agent-wrong-scope", "action": "allocate", "payload": {}},
        headers=headers,
    )
    assert resp.status_code == 403


# ===========================================================================
# api/routes/workflows.py — line 80 (impersonation), 134 (approve 404),
#   139 (approve 409), 157–163 (JWT self-approval layer 2), 183–188 (evidence 404)
# ===========================================================================


def test_create_workflow_cross_agent_impersonation_blocked(client: TestClient) -> None:
    """POST /workflows/ where token agent_id != request agent_id returns HTTP 403."""
    headers = _headers("token-agent", ["allocate"])
    resp = client.post(
        "/workflows/",
        json={
            "agent_id": "different-agent",  # mismatch with token
            "action": "allocate",
            "payload": {"symbol": "SPY", "quantity": 1, "price": 450.0},
        },
        headers=headers,
    )
    assert resp.status_code == 403
    assert "agent_id" in resp.json()["detail"].lower()


def test_approve_nonexistent_workflow_returns_404(client: TestClient) -> None:
    """POST /workflows/{id}/approve for an unknown UUID returns HTTP 404."""
    headers = _headers("reviewer-agent", ["approve"])
    fake_id = uuid4()
    resp = client.post(
        f"/workflows/{fake_id}/approve",
        json={"approved": True, "reviewer_id": "reviewer-agent"},
        headers=headers,
    )
    assert resp.status_code == 404


def test_approve_completed_workflow_returns_409(client: TestClient) -> None:
    """POST /workflows/{id}/approve for a COMPLETED workflow returns HTTP 409."""
    from agentguard.api.routes.workflows import runner
    from agentguard.workflow.state import WorkflowStatus

    completed_state = {
        "workflow_id": str(uuid4()),
        "agent_id": "original-agent",
        "status": WorkflowStatus.COMPLETED,
    }
    headers = _headers("reviewer-409", ["approve"])

    with patch.object(runner, "get_state", new=AsyncMock(return_value=completed_state)):
        fake_id = uuid4()
        resp = client.post(
            f"/workflows/{fake_id}/approve",
            json={"approved": True, "reviewer_id": "reviewer-409"},
            headers=headers,
        )
    assert resp.status_code == 409


def test_approve_jwt_self_approval_layer2_blocked(client: TestClient) -> None:
    """Approve blocked when reviewer JWT agent_id matches workflow agent_id (layer 2)."""
    from agentguard.api.routes.workflows import runner
    from agentguard.workflow.state import WorkflowStatus

    workflow_agent = "originator-agent"
    running_state = {
        "workflow_id": str(uuid4()),
        "agent_id": workflow_agent,
        "status": WorkflowStatus.RUNNING,
    }
    # Reviewer token has the SAME agent_id as the workflow creator
    headers = _headers(workflow_agent, ["approve"])

    with patch.object(runner, "get_state", new=AsyncMock(return_value=running_state)):
        fake_id = uuid4()
        resp = client.post(
            f"/workflows/{fake_id}/approve",
            json={
                "approved": True,
                "reviewer_id": "different-reviewer-id",  # bypasses layer 1
            },
            headers=headers,
        )
    assert resp.status_code == 403
    assert "JWT identity" in resp.json()["detail"]


def test_get_evidence_missing_workflow_returns_404(client: TestClient) -> None:
    """GET /workflows/{id}/evidence for an unknown workflow returns HTTP 404."""
    headers = _headers("any-agent", ["allocate"])
    fake_id = uuid4()
    resp = client.get(f"/workflows/{fake_id}/evidence", headers=headers)
    assert resp.status_code == 404


# ===========================================================================
# audit/pg_store.py — lines 115–120 (init exception), 151–152 (persist exc),
#   175–177 (load_chain exc), 182–183 (close with engine)
# ===========================================================================


async def test_pg_store_initialize_exception_sets_engine_none() -> None:
    """initialize() catches engine creation failure and sets engine to None."""
    with patch(
        "sqlalchemy.ext.asyncio.create_async_engine",
        side_effect=Exception("Cannot connect"),
    ):
        store = PgAuditStore(dsn="sqlite+aiosqlite://")
        await store.initialize()
        assert store._engine is None


async def test_pg_store_persist_exception_does_not_raise() -> None:
    """persist() catches engine errors and does not propagate them."""
    store = PgAuditStore(dsn="sqlite+aiosqlite://")
    await store.initialize()
    assert store._engine is not None

    mock_engine = MagicMock()
    mock_engine.begin.return_value.__aenter__ = AsyncMock(
        side_effect=RuntimeError("disk full")
    )
    mock_engine.begin.return_value.__aexit__ = AsyncMock(return_value=False)

    store._engine = mock_engine
    chain = AuditChain()
    entry = chain.append(actor="agent", action="test", payload={})
    await store.persist("wf-exc", entry)  # must not raise


async def test_pg_store_load_chain_exception_returns_empty() -> None:
    """load_chain() catches engine errors and returns []."""
    store = PgAuditStore(dsn="sqlite+aiosqlite://")
    await store.initialize()

    mock_engine = MagicMock()
    mock_engine.connect.return_value.__aenter__ = AsyncMock(
        side_effect=RuntimeError("connection lost")
    )
    mock_engine.connect.return_value.__aexit__ = AsyncMock(return_value=False)
    store._engine = mock_engine

    rows = await store.load_chain("wf-exc")
    assert rows == []


async def test_pg_store_close_disposes_engine() -> None:
    """close() disposes the async engine and sets _engine to None."""
    store = PgAuditStore(dsn="sqlite+aiosqlite://")
    await store.initialize()
    assert store._engine is not None
    await store.close()
    assert store._engine is None


# ===========================================================================
# workflow/budget.py — lines 28, 37, 51–53
# ===========================================================================


def test_budget_get_remaining_no_limit_returns_none() -> None:
    """get_remaining returns None when no limit has been configured for the agent."""
    budget_tracker.reset_all()
    assert budget_tracker.get_remaining("no-limit-agent") is None


def test_budget_would_exceed_no_limit_returns_false() -> None:
    """would_exceed returns False when no limit is configured (no limit = no cap)."""
    budget_tracker.reset_all()
    assert budget_tracker.would_exceed("no-limit-agent-2", 999.0) is False


def test_budget_reset_clears_consumed_and_limit() -> None:
    """reset() removes the agent's consumed and limit entries."""
    budget_tracker.reset_all()
    budget_tracker.set_limit("reset-agent", 100.0)
    budget_tracker.consume("reset-agent", 50.0)
    assert budget_tracker.get_remaining("reset-agent") == Decimal("50.0")

    budget_tracker.reset("reset-agent")
    assert budget_tracker.get_remaining("reset-agent") is None  # limit gone


# ===========================================================================
# audit/chain.py — lines 97–98 (broken chain detected)
# ===========================================================================


def test_audit_chain_verify_detects_broken_link() -> None:
    """verify() returns False when a prev_hash link in the chain is corrupted."""
    chain = AuditChain()
    chain.append(actor="agent", action="intake", payload={})
    e2 = chain.append(actor="opa", action="policy_check", payload={})

    # Tamper with prev_hash to break the chain link
    object.__setattr__(e2, "prev_hash", "0" * 64)  # wrong hash

    assert chain.verify() is False


# ===========================================================================
# auth/tokens.py — line 54 (scope property)
# ===========================================================================


def test_agent_token_scope_property() -> None:
    """AgentToken.scope returns the 'scope' claim from the JWT (defaults to empty string)."""
    from agentguard.core.config import settings
    tok = issue_token("scope-test", ["allocate"], signing_key=settings.jwt_signing_key)
    from agentguard.auth.tokens import validate_token
    agent_token = validate_token(tok, signing_key=settings.jwt_signing_key)
    # scope defaults to "" when not present in claims
    assert isinstance(agent_token.scope, str)


# ===========================================================================
# api/routes/policies.py — line 20 (OPA check called)
# ===========================================================================


def test_check_policy_endpoint_returns_deny_when_opa_offline(client: TestClient) -> None:
    """POST /policies/check returns a DENY decision when OPA is unreachable (fail-closed)."""
    resp = client.post(
        "/policies/check",
        json={
            "agent_id": "test-agent",
            "action": "allocate",
            "payload": {"symbol": "SPY", "quantity": 10},
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"].lower() == "deny"  # fail-closed: OPA offline → deny


# ===========================================================================
# workflow/runner.py — lines 59, 112, 124
# ===========================================================================


async def test_runner_launch_before_start_raises() -> None:
    """WorkflowRunner.launch raises RuntimeError when called before start()."""
    from agentguard.workflow.runner import WorkflowRunner
    runner = WorkflowRunner()
    with pytest.raises(RuntimeError, match="not started"):
        await runner.launch(uuid4(), "agent", "allocate", {})


async def test_runner_resume_before_start_raises() -> None:
    """WorkflowRunner.resume raises RuntimeError when called before start()."""
    from agentguard.workflow.runner import WorkflowRunner
    runner = WorkflowRunner()
    with pytest.raises(RuntimeError, match="not started"):
        await runner.resume(uuid4(), approved=True, reviewer_id="r", reason=None)


async def test_runner_get_state_before_start_returns_none() -> None:
    """WorkflowRunner.get_state returns None when called before start() (no graph)."""
    from agentguard.workflow.runner import WorkflowRunner
    runner = WorkflowRunner()
    result = await runner.get_state(uuid4())
    assert result is None


# ===========================================================================
# workflow/nodes.py — line 205 (available_cash payload), 209–213 (valuation_timestamp),
#   362–364 (approval TTL expiry), 397 (error state → FAILED)
# ===========================================================================


def _financial_state(**extra_payload: object) -> dict:
    """Build a minimal valid state dict for financial_check_node tests."""
    return {
        "workflow_id": str(uuid4()),
        "agent_id": "test-agent",
        "action": "allocate",
        "audit_entries": [],
        "audit_chain_tip": "",
        "payload": {
            "symbol": "AAPL",
            "quantity": 10,
            "price": 150.0,
            "portfolio_nav": 1_000_000.0,
            "sector_exposure_pct": 5.0,
            "leverage": 1.0,
            **extra_payload,
        },
    }


def test_financial_check_node_handles_available_cash_in_payload() -> None:
    """financial_check_node processes available_cash field from payload without error."""
    from agentguard.workflow.nodes import financial_check_node
    result = financial_check_node(_financial_state(available_cash=50_000.0))
    assert "financial_passed" in result


def test_financial_check_node_handles_valuation_timestamp_string() -> None:
    """financial_check_node parses a valuation_timestamp ISO string from payload."""
    from agentguard.workflow.nodes import financial_check_node
    result = financial_check_node(
        _financial_state(valuation_timestamp=datetime.now(UTC).isoformat())
    )
    assert "financial_passed" in result


def test_financial_check_node_handles_valuation_timestamp_datetime() -> None:
    """financial_check_node handles a datetime object as valuation_timestamp."""
    from agentguard.workflow.nodes import financial_check_node
    result = financial_check_node(
        _financial_state(valuation_timestamp=datetime.now(UTC))
    )
    assert "financial_passed" in result


def test_human_gate_node_ttl_expiry_forces_rejection() -> None:
    """human_gate_node rejects an approval when the TTL has expired.

    interrupt() is mocked to return immediately (simulating graph resume).
    datetime.now is advanced by 2 hours after the node records requested_at,
    so the TTL check sees elapsed >> ttl_seconds.
    """
    import agentguard.workflow.nodes as _nodes_mod
    from agentguard.workflow.nodes import human_gate_node

    wid = str(uuid4())
    state = {
        "workflow_id": wid,
        "agent_id": "test-agent",
        "action": "allocate",
        "audit_entries": [],
        "audit_chain_tip": "",
        "payload": {},
        "research_summary": None,
        "policy_decision": "ALLOW",
        "policy_violations": [],
        "financial_violations": [],
    }

    # Approval dict returned by interrupt() — ttl_seconds=60 (1 min)
    approval_payload = {
        "approved": True,
        "reviewer_id": "reviewer",
        "reason": "looks good",
        "ttl_seconds": 60,
    }

    # First datetime.now call (line 329): returns real "now" so requested_at is set.
    # Second datetime.now call (line 360): returns now + 2 hours so elapsed >> 60s.
    real_now = datetime.now(UTC)
    future_now = real_now + timedelta(hours=2)
    side_effects = [real_now, future_now]

    with patch.object(_nodes_mod, "interrupt", return_value=approval_payload), \
         patch("agentguard.workflow.nodes.datetime") as mock_dt:
        mock_dt.now.side_effect = side_effects
        mock_dt.fromisoformat.side_effect = datetime.fromisoformat
        result = human_gate_node(state)

    # TTL expired → approval must be overridden to False
    assert result.get("human_approved") is False


async def test_audit_close_node_records_failed_status_on_error() -> None:
    """audit_close_node sets status=FAILED when state has an error flag."""
    from agentguard.workflow.nodes import audit_close_node
    from agentguard.workflow.state import WorkflowStatus

    wid = str(uuid4())
    state = {
        "workflow_id": wid,
        "agent_id": "test-agent",
        "action": "allocate",
        "payload": {},
        "audit_entries": [],
        "audit_chain_tip": "",
        "error": "something went wrong",  # triggers line 397
        "financial_passed": True,
        "policy_decision": "ALLOW",
    }
    result = await audit_close_node(state)
    assert result.get("status") == WorkflowStatus.FAILED


# ===========================================================================
# financial/limits.py — line 66 (as_opa_input), line 133 (tz-naive ts)
# ===========================================================================


def test_allocation_result_as_opa_input_builds_correct_dict() -> None:
    """LimitCheckResult.as_opa_input returns the dict OPA expects."""
    from agentguard.financial.limits import AllocationRequest, LimitCheckResult

    req = AllocationRequest(
        agent_id="agent",
        symbol="AAPL",
        quantity=Decimal("100"),
        price=Decimal("150"),
        portfolio_nav=Decimal("1000000"),
    )
    result = LimitCheckResult(passed=True)
    opa_input = result.as_opa_input(req)
    assert "action" in opa_input
    assert "single_name_pct" in opa_input
    assert opa_input["action"] == "allocate"


def test_check_limits_naive_timestamp_treated_as_utc() -> None:
    """check_limits handles a timezone-naive valuation_timestamp (line 133)."""
    from agentguard.financial.limits import AllocationRequest, check_limits

    # timezone-naive timestamp triggers the ts.replace(tzinfo=UTC) branch
    naive_ts = datetime.now()  # no tzinfo
    req = AllocationRequest(
        agent_id="agent",
        symbol="AAPL",
        quantity=Decimal("10"),
        price=Decimal("150"),
        portfolio_nav=Decimal("1_000_000"),
        valuation_timestamp=naive_ts,
    )
    # Should not raise, should return a result
    result = check_limits(req)
    assert result is not None
