"""Tests for the health endpoint."""

from __future__ import annotations

import respx
from fastapi.testclient import TestClient
from httpx import Response

from agentguard.api.main import app
from agentguard.core.config import settings


def test_health_returns_ok():
    with respx.mock:
        respx.get(f"{settings.opa_url}/health").mock(return_value=Response(200, json={}))
        client = TestClient(app)
        resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.1.0"


def test_health_reports_opa_unreachable_gracefully():
    with respx.mock:
        respx.get(f"{settings.opa_url}/health").mock(side_effect=Exception("unreachable"))
        client = TestClient(app)
        resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["opa"] == "unreachable"
