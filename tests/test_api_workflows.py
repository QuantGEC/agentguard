"""Tests for the workflow API endpoints."""

from __future__ import annotations

import pytest
import respx
from fastapi.testclient import TestClient
from httpx import Response

from agentguard.api.main import app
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


@respx.mock
def test_create_workflow():
    respx.post(OPA_URL).mock(return_value=Response(200, json=OPA_ALLOW))
    with TestClient(app, raise_server_exceptions=True) as client:
        resp = client.post("/workflows/", json={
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
        })
    assert resp.status_code == 201
    body = resp.json()
    assert body["agent_id"] == "research-agent-1"
    assert body["workflow_id"] is not None


@respx.mock
def test_get_workflow():
    respx.post(OPA_URL).mock(return_value=Response(200, json=OPA_ALLOW))
    with TestClient(app, raise_server_exceptions=True) as client:
        create = client.post("/workflows/", json={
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
        })
        workflow_id = create.json()["workflow_id"]
        resp = client.get(f"/workflows/{workflow_id}")
    assert resp.status_code == 200
    assert resp.json()["workflow_id"] == workflow_id


def test_get_workflow_not_found():
    with TestClient(app, raise_server_exceptions=True) as client:
        resp = client.get("/workflows/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404
