"""Health check endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
from fastapi import APIRouter
from pydantic import BaseModel

from agentguard.core.config import settings

router = APIRouter()


class HealthResponse(BaseModel):
    status: str
    version: str
    opa: str
    timestamp: datetime


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Liveness + OPA reachability check."""
    import agentguard

    opa_status = "unreachable"
    try:
        async with httpx.AsyncClient(timeout=1.0) as client:
            resp = await client.get(f"{settings.opa_url}/health")
            if resp.status_code == 200:
                opa_status = "ok"
    except Exception:
        pass

    return HealthResponse(
        status="ok",
        version=agentguard.__version__,
        opa=opa_status,
        timestamp=datetime.now(timezone.utc),
    )
