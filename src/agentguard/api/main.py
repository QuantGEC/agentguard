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
from agentguard.audit.pg_store import PgAuditStore
from agentguard.core.config import settings
from agentguard.workflow.nodes import configure_audit_store
from agentguard.workflow.runner import runner

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and shutdown.

    Startup order:

    1. Initialise the :class:`~agentguard.audit.pg_store.PgAuditStore` and
       inject it into the workflow nodes via :func:`configure_audit_store`.
       Uses ``settings.audit_db`` — SQLite in development, PostgreSQL in
       production (set ``AGENTGUARD_AUDIT_DB``).  Failures are non-fatal:
       the store silently degrades to no-op if the DB is unavailable.

    2. Start the :class:`~agentguard.workflow.runner.WorkflowRunner`, which
       opens the LangGraph checkpointer and compiles the workflow graph.

    Shutdown is the reverse: runner stops first (drains in-flight graph
    invocations), then the audit store is closed.
    """
    # Phase 2: durable audit chain persistence
    audit_store = PgAuditStore(dsn=settings.audit_db)
    await audit_store.initialize()
    configure_audit_store(audit_store)

    await runner.start()
    log.info("agentguard_started", version="0.1.0")
    yield
    await runner.stop()
    await audit_store.close()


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
