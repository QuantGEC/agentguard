"""Session-scoped fixture that skips the entire integration suite
when the OPA service is not reachable.

Run integration tests with:
    docker compose up -d opa
    python -m pytest tests/integration/ -v -m integration
"""

from __future__ import annotations

import httpx
import pytest

from agentguard.core.config import settings


@pytest.fixture(scope="session", autouse=True)
def require_opa() -> None:
    """Skip all integration tests when OPA is not reachable."""
    try:
        httpx.get(f"{settings.opa_url}/health", timeout=1.0)
    except Exception:
        pytest.skip(
            "OPA not reachable — start services with: docker compose up -d opa\n"
            f"Expected OPA at: {settings.opa_url}"
        )
