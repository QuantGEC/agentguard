"""AgentGuard FastAPI control plane."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

import structlog
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agentguard.api.routes import health, policies, workflows
from agentguard.workflow.runner import runner

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(policies.router)
app.include_router(workflows.router)


if __name__ == "__main__":
    uvicorn.run("agentguard.api.main:app", host="0.0.0.0", port=8000, reload=False)
