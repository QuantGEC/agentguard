"""Tests for the workflow API endpoints."""

from __future__ import annotations

import pytest
import respx
from fastapi.testclient import TestClient
from httpx import Response

from agentguard.api.main import app
from agentguard.auth.tokens import issue_token
from agentguard.core.config import settings
from agentguard.workflow.runner import runner

OPA_URL = f"{settings.opa_url}/v1/data/agentguard/financial"
OPA_ALLOW = {"result": {"allow": True, "violations": []}}


@pytest.fixture(autouse=True)
async def start_runner():
    """Start the workflow runner with an in-memory checkpoint store for each test."""
    original_db = runner._checkpoint_db
    runner._checkpoint_db = ":memory:"
    await runner.start()
    yield
    await runner.stop()
    runner._checkpoint_db = original_db


def _allocate_headers(agent_id: str = "research-agent-1") -> dict[str, str]:
    """Return Authorization headers with a token scoped to allocate for *agent_id*."""
    token = issue_token(agent_id, ["allocate", "rebalance"])
    return {"Authorization": f"Bearer {token}"}


def _approve_headers(agent_id: str = "alice-compliance") -> dict[str, str]:
    """Return Authorization headers with a token scoped to approve for *agent_id*."""
    token = issue_token(agent_id, ["approve"])
    return {"Authorization": f"Bearer {token}"}


@respx.mock
def test_create_workflow():
    """POST /workflows/ with valid auth returns 201 and correct body."""
    respx.post(OPA_URL).mock(return_value=Response(200, json=OPA_ALLOW))
    with TestClient(app, raise_server_exceptions=True) as client:
        resp = client.post(
            "/workflows/",
            json={
                "agent_id": "research-agent-1",
                "action": "allocate",
                "payload": {
                    "symbol": "AAPL",
                    "quantity": 100,
                    "price": 150.0,
                    "portfolio_nav": 1_000_000,
                    "concentration_pct": 1.5,
                    "sector_exposure_pct": 5.0,
                    "leverage": 1.0,
                },
            },
            headers=_allocate_headers("research-agent-1"),
        )
    assert resp.status_code == 201
    body = resp.json()
    assert body["agent_id"] == "research-agent-1"
    assert body["workflow_id"] is not None


@respx.mock
def test_get_workflow():
    """POST then GET returns the same workflow_id with status 200."""
    respx.post(OPA_URL).mock(return_value=Response(200, json=OPA_ALLOW))
    with TestClient(app, raise_server_exceptions=True) as client:
        create = client.post(
            "/workflows/",
            json={
                "agent_id": "research-agent-1",
                "action": "allocate",
                "payload": {
                    "symbol": "AAPL",
                    "quantity": 100,
                    "price": 150.0,
                    "portfolio_nav": 1_000_000,
                    "concentration_pct": 1.5,
                    "sector_exposure_pct": 5.0,
                    "leverage": 1.0,
                },
            },
            headers=_allocate_headers("research-agent-1"),
        )
        workflow_id = create.json()["workflow_id"]
        resp = client.get(
            f"/workflows/{workflow_id}",
            headers=_allocate_headers("research-agent-1"),
        )
    assert resp.status_code == 200
    assert resp.json()["workflow_id"] == workflow_id


def test_get_workflow_not_found(allocate_headers: dict[str, str]):
    """GET /workflows/<unknown-id> returns 404 for a valid authenticated request."""
    with TestClient(app, raise_server_exceptions=True) as client:
        resp = client.get(
            "/workflows/00000000-0000-0000-0000-000000000000",
            headers=allocate_headers,
        )
    assert resp.status_code == 404


def test_requires_bearer_token_on_create():
    """POST /workflows/ with no Authorization header must be rejected as unauthenticated.

    ``HTTPBearer(auto_error=True)`` rejects requests that lack a valid Bearer
    credential before the route handler is invoked.  FastAPI returns HTTP 403
    on older versions and HTTP 401 on newer versions; either is an acceptable
    "not authenticated" response — both are tested here.
    """
    with TestClient(app, raise_server_exceptions=True) as client:
        resp = client.post(
            "/workflows/",
            json={
                "agent_id": "research-agent-1",
                "action": "allocate",
                "payload": {},
            },
        )
    assert resp.status_code in (401, 403), (
        f"Expected 401 or 403 for unauthenticated request, got {resp.status_code}"
    )
