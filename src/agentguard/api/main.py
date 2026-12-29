"""AgentGuard FastAPI control plane.

Application entry-point.  Registers all routers, middleware, and the
lifespan context that starts and stops the LangGraph workflow runner.

Security middleware applied (in order):
    1. CORSMiddleware — allow cross-origin requests in development
    2. SlowAPIMiddleware — per-IP rate limiting (120 req/min global;
       20 req/min on write endpoints)

Observability:
    ``GET /metrics`` exposes Prometheus metrics for all registered counters
    and gauges.  No authentication required (no PII in metric labels).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from agentguard.api.middleware.rate_limit import limiter
from agentguard.api.routes import health, metrics, policies, workflows
from agentguard.workflow.runner import runner

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Start the workflow runner on startup; stop it on shutdown."""
    await runner.start()
    log.info("agentguard_started", version="0.1.0")
    yield
    await runner.stop()


app = FastAPI(
    title="AgentGuard",
    description="Independent control plane for agentic AI in financial services",
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(health.router)
app.include_router(metrics.router)
app.include_router(policies.router)
app.include_router(workflows.router)


if __name__ == "__main__":
    uvicorn.run("agentguard.api.main:app", host="0.0.0.0", port=8000, reload=False)  # nosec B104
