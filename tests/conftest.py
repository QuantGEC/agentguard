"""Shared test fixtures."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from httpx import AsyncClient

from agentguard.api.main import app
from agentguard.auth.tokens import issue_token


@pytest.fixture
def client() -> TestClient:
    """Synchronous HTTPX test client for the FastAPI application."""
    return TestClient(app)


@pytest.fixture
async def async_client():
    """Async HTTPX test client (use with pytest-asyncio)."""
    async with AsyncClient(app=app, base_url="http://test") as ac:
        yield ac


# ---------------------------------------------------------------------------
# JWT token fixtures — scoped to specific roles for auth-protected endpoints
# ---------------------------------------------------------------------------


@pytest.fixture
def allocate_token() -> str:
    """Short-lived JWT scoped to allocation actions for the test research agent."""
    return issue_token("research-agent-1", ["allocate", "rebalance"])


@pytest.fixture
def approve_token() -> str:
    """Short-lived JWT scoped to the approve action for the compliance reviewer."""
    return issue_token("alice-compliance", ["approve"])


@pytest.fixture
def allocate_headers(allocate_token: str) -> dict[str, str]:
    """HTTP headers dict containing a Bearer token for allocation requests."""
    return {"Authorization": f"Bearer {allocate_token}"}


@pytest.fixture
def approve_headers(approve_token: str) -> dict[str, str]:
    """HTTP headers dict containing a Bearer token for approval requests."""
    return {"Authorization": f"Bearer {approve_token}"}
