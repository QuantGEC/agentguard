"""Phase 2 feature tests.

Covers the three Phase 2 additions:

1. PostgreSQL checkpointer selection — :func:`_make_checkpointer_cm` returns
   ``AsyncPostgresSaver`` in production mode and ``AsyncSqliteSaver`` in
   development mode.

2. Durable audit chain persistence — :func:`audit_close_node` batch-persists
   every chain entry to the configured :class:`PgAuditStore` at workflow close.

3. Violation webhook fan-out — :func:`dispatch_violation_webhook` POSTs the
   alert payload to ``AGENTGUARD_ALERT_WEBHOOK_URL`` when set; ``policy_check_node``
   calls it on every OPA DENY.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
import respx

from agentguard.alerts.violation import (
    ViolationAlert,
    dispatch_violation_webhook,
    emit_violation_alert,
)
from agentguard.audit.pg_store import PgAuditStore
from agentguard.workflow.nodes import audit_close_node, configure_audit_store

# ===========================================================================
# 1. Checkpointer selection
# ===========================================================================


def test_make_checkpointer_cm_calls_sqlite_saver_in_development() -> None:
    """_make_checkpointer_cm delegates to AsyncSqliteSaver.from_conn_string in dev mode."""
    from agentguard.core.config import Settings
    from agentguard.workflow.runner import _make_checkpointer_cm

    dev_settings = Settings(env="development", jwt_signing_key="x" * 32)
    mock_sqlite_cls = MagicMock()

    with (
        patch("agentguard.core.config.settings", dev_settings),
        patch("langgraph.checkpoint.sqlite.aio.AsyncSqliteSaver", mock_sqlite_cls),
    ):
        _make_checkpointer_cm(":memory:")

    mock_sqlite_cls.from_conn_string.assert_called_once_with(":memory:")


def test_make_checkpointer_cm_calls_postgres_saver_in_production() -> None:
    """_make_checkpointer_cm delegates to AsyncPostgresSaver.from_conn_string in production."""
    from agentguard.core.config import Settings
    from agentguard.workflow.runner import _make_checkpointer_cm

    prod_settings = Settings(
        env="production",
        jwt_signing_key="a" * 32,
        postgres_host="db.example.com",
        postgres_db="agentguard_prod",
        postgres_user="agentguard",
        postgres_password="hunter2_prod_x9z",
    )
    mock_pg_cls = MagicMock()

    with (
        patch("agentguard.core.config.settings", prod_settings),
        patch("langgraph.checkpoint.postgres.aio.AsyncPostgresSaver", mock_pg_cls),
    ):
        _make_checkpointer_cm(":memory:")

    # Called with the psycopg3-format DSN, not the SQLAlchemy asyncpg DSN
    call_args = mock_pg_cls.from_conn_string.call_args
    dsn = call_args.args[0]
    assert dsn.startswith("postgresql://")
    assert "+asyncpg" not in dsn
    assert "db.example.com" in dsn


def test_checkpoint_dsn_uses_psycopg3_scheme() -> None:
    """Settings.checkpoint_dsn returns a plain postgresql:// DSN (not asyncpg)."""
    from agentguard.core.config import Settings

    s = Settings(
        env="development",
        jwt_signing_key="k" * 32,
        postgres_user="greg",
        postgres_password="hunter2",
        postgres_host="pg.internal",
        postgres_port=5433,
        postgres_db="mydb",
    )
    assert s.checkpoint_dsn.startswith("postgresql://")
    assert "+asyncpg" not in s.checkpoint_dsn
    assert "pg.internal:5433/mydb" in s.checkpoint_dsn


def test_database_url_uses_asyncpg_scheme() -> None:
    """Settings.database_url returns a postgresql+asyncpg:// DSN for SQLAlchemy."""
    from agentguard.core.config import Settings

    s = Settings(
        env="development",
        jwt_signing_key="k" * 32,
        postgres_user="greg",
        postgres_password="hunter2",
        postgres_host="localhost",
        postgres_port=5432,
        postgres_db="mydb",
    )
    assert s.database_url.startswith("postgresql+asyncpg://")


# ===========================================================================
# 2. Durable audit chain persistence via PgAuditStore
# ===========================================================================


async def test_audit_close_node_persists_chain_when_store_configured() -> None:
    """audit_close_node calls pg_store.persist for every chain entry when a store is wired."""
    mock_store = AsyncMock(spec=PgAuditStore)
    configure_audit_store(mock_store)

    wid = str(uuid4())
    state = {
        "workflow_id": wid,
        "agent_id": "test-agent",
        "action": "allocate",
        "payload": {},
        "audit_entries": [],
        "audit_chain_tip": "",
        "error": None,
        "financial_passed": True,
        "policy_decision": None,
        "human_approved": None,
    }
    result = await audit_close_node(state)

    # At least one persist call: the audit_close entry itself
    assert mock_store.persist.call_count >= 1

    # Every call gets the same workflow_id
    for call_args in mock_store.persist.call_args_list:
        assert call_args.args[0] == wid

    assert "status" in result
    assert "audit_chain_tip" in result


async def test_audit_close_node_does_not_raise_when_store_is_none() -> None:
    """audit_close_node completes normally when no store has been configured."""
    configure_audit_store(None)  # type: ignore[arg-type]

    wid = str(uuid4())
    state = {
        "workflow_id": wid,
        "agent_id": "test-agent",
        "action": "allocate",
        "payload": {},
        "audit_entries": [],
        "audit_chain_tip": "",
        "error": None,
        "financial_passed": True,
        "policy_decision": None,
        "human_approved": None,
    }
    result = await audit_close_node(state)
    assert "status" in result


async def test_audit_close_node_persist_failure_does_not_raise() -> None:
    """PgAuditStore.persist errors are swallowed so audit_close_node never fails."""
    mock_store = AsyncMock(spec=PgAuditStore)
    mock_store.persist.side_effect = RuntimeError("DB offline")
    configure_audit_store(mock_store)

    wid = str(uuid4())
    state = {
        "workflow_id": wid,
        "agent_id": "test-agent",
        "action": "allocate",
        "payload": {},
        "audit_entries": [],
        "audit_chain_tip": "",
        "error": None,
        "financial_passed": True,
        "policy_decision": None,
        "human_approved": None,
    }
    # PgAuditStore.persist catches its own errors — audit_close_node should not raise
    result = await audit_close_node(state)
    assert "status" in result


# ===========================================================================
# 3. Violation webhook fan-out
# ===========================================================================


@respx.mock
async def test_dispatch_violation_webhook_posts_alert_payload() -> None:
    """dispatch_violation_webhook POSTs the alert dict to the configured URL."""
    webhook_url = "https://hooks.example.com/deny-alerts"
    route = respx.post(webhook_url).mock(return_value=httpx.Response(200))

    alert = ViolationAlert(
        workflow_id="wf-001",
        agent_id="agent-x",
        action="allocate",
        violations=["concentration 20% exceeds 15% limit"],
        policy_path="agentguard/financial",
        opa_input={"symbol": "AAPL", "single_name_pct": 20.0},
    )

    await dispatch_violation_webhook(alert, webhook_url)

    assert route.called
    request = route.calls.last.request
    import json

    body = json.loads(request.content)
    assert body["event"] == "policy_violation"
    assert body["workflow_id"] == "wf-001"
    assert body["agent_id"] == "agent-x"
    assert "concentration 20%" in body["violations"][0]


@respx.mock
async def test_dispatch_violation_webhook_swallows_http_error() -> None:
    """dispatch_violation_webhook does not raise on non-2xx responses."""
    webhook_url = "https://hooks.example.com/deny-alerts"
    respx.post(webhook_url).mock(return_value=httpx.Response(503))

    alert = ViolationAlert(
        workflow_id="wf-002",
        agent_id="agent-y",
        action="allocate",
        violations=["leverage 3.0x exceeds 2.0x limit"],
        policy_path="agentguard/financial",
        opa_input={},
    )

    # Must not raise
    await dispatch_violation_webhook(alert, webhook_url)


@respx.mock
async def test_dispatch_violation_webhook_swallows_connection_error() -> None:
    """dispatch_violation_webhook does not raise on network failures."""
    webhook_url = "https://hooks.example.com/deny-alerts"
    respx.post(webhook_url).mock(side_effect=httpx.ConnectError("refused"))

    alert = ViolationAlert(
        workflow_id="wf-003",
        agent_id="agent-z",
        action="allocate",
        violations=["sector exposure 30% exceeds 25% limit"],
        policy_path="agentguard/financial",
        opa_input={},
    )

    # Must not raise
    await dispatch_violation_webhook(alert, webhook_url)


def test_emit_violation_alert_returns_violation_alert() -> None:
    """emit_violation_alert builds and returns an immutable ViolationAlert."""
    alert = emit_violation_alert(
        workflow_id="wf-test",
        agent_id="agent-test",
        action="allocate",
        violations=["leverage 3.0x > 2.0x"],
        policy_path="agentguard/financial",
        opa_input={"leverage": 3.0},
    )
    assert isinstance(alert, ViolationAlert)
    assert alert.workflow_id == "wf-test"
    assert alert.to_dict()["event"] == "policy_violation"


def test_emit_violation_alert_to_dict_is_json_serialisable() -> None:
    """ViolationAlert.to_dict produces a payload that round-trips through JSON."""
    import json

    alert = emit_violation_alert(
        workflow_id="wf-json",
        agent_id="agent-json",
        action="allocate",
        violations=["sector 30% > 25%"],
        policy_path="agentguard/financial",
        opa_input={"sector_pct": 30.0},
    )
    serialised = json.dumps(alert.to_dict())
    recovered = json.loads(serialised)
    assert recovered["workflow_id"] == "wf-json"
    assert recovered["detected_at"]  # ISO timestamp present


async def test_policy_check_node_dispatches_webhook_on_deny(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """policy_check_node calls dispatch_violation_webhook when OPA returns DENY and webhook is set."""
    import agentguard.workflow.nodes as nodes_mod
    from agentguard.core.config import Settings
    from agentguard.core.models import PolicyDecision
    from agentguard.policy.opa_client import PolicyCheckResponse

    # Patch OPA client to return DENY
    deny_response = PolicyCheckResponse(
        decision=PolicyDecision.DENY,
        violations=["leverage 3.0x exceeds 2.0x"],
        policy_path="agentguard/financial",
        latency_ms=1.0,
    )
    mock_opa = AsyncMock()
    mock_opa.check.return_value = deny_response

    # Settings with webhook configured
    webhook_settings = Settings(
        env="development",
        jwt_signing_key="k" * 32,
        alert_webhook_url="https://hooks.example.com/alerts",
    )

    mock_dispatch = AsyncMock()

    wid = str(uuid4())
    state = {
        "workflow_id": wid,
        "agent_id": "test-agent",
        "action": "allocate",
        "payload": {
            "concentration_pct": 5.0,
            "sector_exposure_pct": 5.0,
            "leverage": 3.0,
        },
        "audit_entries": [],
        "audit_chain_tip": "",
    }

    with (
        patch.object(nodes_mod, "_opa_client", mock_opa),
        patch("agentguard.workflow.nodes.settings", webhook_settings),
        patch("agentguard.workflow.nodes.dispatch_violation_webhook", mock_dispatch),
    ):
        await nodes_mod.policy_check_node(state)

    mock_dispatch.assert_awaited_once()
    call_kwargs = mock_dispatch.call_args
    assert call_kwargs.args[1] == "https://hooks.example.com/alerts"


async def test_policy_check_node_skips_webhook_when_url_not_set() -> None:
    """policy_check_node does not call dispatch_violation_webhook when no URL is configured."""
    import agentguard.workflow.nodes as nodes_mod
    from agentguard.core.config import Settings
    from agentguard.core.models import PolicyDecision
    from agentguard.policy.opa_client import PolicyCheckResponse

    deny_response = PolicyCheckResponse(
        decision=PolicyDecision.DENY,
        violations=["leverage 3.0x exceeds 2.0x"],
        policy_path="agentguard/financial",
        latency_ms=1.0,
    )
    mock_opa = AsyncMock()
    mock_opa.check.return_value = deny_response

    no_webhook_settings = Settings(
        env="development",
        jwt_signing_key="k" * 32,
        alert_webhook_url=None,
    )

    mock_dispatch = AsyncMock()

    wid = str(uuid4())
    state = {
        "workflow_id": wid,
        "agent_id": "test-agent",
        "action": "allocate",
        "payload": {"concentration_pct": 5.0, "sector_exposure_pct": 5.0, "leverage": 3.0},
        "audit_entries": [],
        "audit_chain_tip": "",
    }

    with (
        patch.object(nodes_mod, "_opa_client", mock_opa),
        patch("agentguard.workflow.nodes.settings", no_webhook_settings),
        patch("agentguard.workflow.nodes.dispatch_violation_webhook", mock_dispatch),
    ):
        await nodes_mod.policy_check_node(state)

    mock_dispatch.assert_not_called()
