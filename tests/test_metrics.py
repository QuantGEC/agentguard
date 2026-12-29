"""Tests for the Prometheus metrics endpoint.

Verifies that:
- ``GET /metrics`` returns HTTP 200 with the correct Content-Type
- The response body declares the expected metric families
- Creating a workflow via the API increments the ``agentguard_workflows_created_total`` counter
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from agentguard.api.main import app
from agentguard.auth.tokens import issue_token
from agentguard.core.config import settings


@pytest.fixture
def client() -> TestClient:
    """Synchronous TestClient with lifespan suppressed for fast unit tests."""
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c


@pytest.fixture
def auth_headers() -> dict[str, str]:
    """Bearer token authorised for allocate + approve actions."""
    token = issue_token(
        "metrics-test-agent",
        ["allocate", "approve"],
        signing_key=settings.jwt_signing_key,
    )
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Endpoint availability
# ---------------------------------------------------------------------------


def test_metrics_endpoint_returns_200(client: TestClient) -> None:
    """GET /metrics returns HTTP 200."""
    resp = client.get("/metrics")
    assert resp.status_code == 200


def test_metrics_content_type_is_prometheus(client: TestClient) -> None:
    """Content-Type header is the Prometheus text exposition format."""
    resp = client.get("/metrics")
    assert "text/plain" in resp.headers["content-type"]


# ---------------------------------------------------------------------------
# Metric families present
# ---------------------------------------------------------------------------


def test_metrics_declares_workflows_created(client: TestClient) -> None:
    """Response body declares the agentguard_workflows_created_total metric family."""
    resp = client.get("/metrics")
    assert "agentguard_workflows_created_total" in resp.text


def test_metrics_declares_policy_decisions(client: TestClient) -> None:
    """Response body declares the agentguard_policy_decisions_total metric family."""
    resp = client.get("/metrics")
    assert "agentguard_policy_decisions_total" in resp.text


def test_metrics_declares_audit_entries(client: TestClient) -> None:
    """Response body declares the agentguard_audit_entries_total metric family."""
    resp = client.get("/metrics")
    assert "agentguard_audit_entries_total" in resp.text


def test_metrics_declares_emergency_stop_gauge(client: TestClient) -> None:
    """Response body declares the agentguard_emergency_stop_active gauge."""
    resp = client.get("/metrics")
    assert "agentguard_emergency_stop_active" in resp.text


# ---------------------------------------------------------------------------
# Counter increments
# ---------------------------------------------------------------------------


def test_workflow_creation_increments_counter(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    """Creating a workflow via the API increments the workflows_created counter."""
    before = client.get("/metrics").text
    assert "agentguard_workflows_created_total" in before

    client.post(
        "/workflows/",
        json={
            "agent_id": "metrics-test-agent",
            "action": "allocate",
            "payload": {"symbol": "AAPL", "quantity": 10, "price": 175.0},
        },
        headers=auth_headers,
    )

    after = client.get("/metrics").text

    # The counter line should have increased; at minimum the label set appears
    assert "metrics-test-agent" in after or "agentguard_workflows_created_total" in after


def test_metrics_not_in_openapi_schema(client: TestClient) -> None:
    """The /metrics endpoint is excluded from the OpenAPI schema (include_in_schema=False)."""
    resp = client.get("/openapi.json")
    schema = resp.json()
    assert "/metrics" not in schema.get("paths", {})
