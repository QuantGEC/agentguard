"""Tests for the workflow management endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from agentguard.api.main import app

client = TestClient(app)


def test_create_workflow():
    resp = client.post("/workflows/", json={
        "agent_id": "research-agent-1",
        "action": "allocate",
        "payload": {"symbol": "AAPL"},
    })
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "pending"
    assert body["agent_id"] == "research-agent-1"


def test_get_workflow():
    create = client.post("/workflows/", json={
        "agent_id": "research-agent-1",
        "action": "allocate",
    })
    workflow_id = create.json()["id"]

    resp = client.get(f"/workflows/{workflow_id}")
    assert resp.status_code == 200
    assert resp.json()["id"] == workflow_id


def test_get_workflow_not_found():
    resp = client.get("/workflows/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404
