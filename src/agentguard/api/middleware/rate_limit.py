"""Rate limiting middleware for AgentGuard API endpoints.

Uses slowapi (a Starlette-compatible limiter) to enforce per-IP request budgets,
protecting the workflow creation and approval endpoints from API abuse.

Default limits:
    Global       — 120 requests / minute per IP (all endpoints)
    Write ops    — 20 requests / minute per IP (POST /workflows/, POST /workflows/{id}/approve)

Usage in route handlers::

    from fastapi import Request
    from agentguard.api.middleware.rate_limit import limiter

    @router.post("/workflows/")
    @limiter.limit("20/minute")
    async def create_workflow(request: Request, ...) -> WorkflowSummary:
        ...

Application setup (in main.py)::

    from slowapi import _rate_limit_exceeded_handler
    from slowapi.errors import RateLimitExceeded
    from slowapi.middleware import SlowAPIMiddleware
    from agentguard.api.middleware.rate_limit import limiter

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)
"""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

#: Shared limiter singleton — imported by route handlers and by main.py.
limiter: Limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["120/minute"],
)
