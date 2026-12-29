"""Locust load test for the AgentGuard control plane API.

Simulates concurrent AI agents submitting allocation workflows and a monitoring
process polling the health endpoint.  Provides empirical latency data for the
p50 / p95 / p99 SLOs documented in the architecture NFRs.

Target SLOs
-----------
    POST /workflows/   p50 < 200 ms, p95 < 500 ms, p99 < 1 000 ms
    GET  /health       p99 < 50 ms
    Error rate         < 1 %
    HTTP 429 (rate limited) counted as success — expected under load

Usage
-----
Install locust (included in dev dependencies)::

    pip install locust

Run headless for 60 seconds with 20 concurrent users::

    locust -f scripts/load_test.py \\
        --host=http://localhost:8000 \\
        --users=20 \\
        --spawn-rate=5 \\
        --run-time=60s \\
        --headless \\
        --html=evidence/load-test-report.html

Run with the Locust web UI for interactive control::

    locust -f scripts/load_test.py --host=http://localhost:8000

Requires
--------
The AgentGuard API server must be running::

    docker compose up -d
    uvicorn agentguard.api.main:app --reload
"""

from __future__ import annotations

from locust import HttpUser, between, task

from agentguard.auth.tokens import issue_token
from agentguard.core.config import settings

# ---------------------------------------------------------------------------
# Shared tokens — generated once at module load, reused across all users.
# Signed with the same key the server uses so tokens validate correctly.
# TTL is long enough to outlast a 60-second load test.
# ---------------------------------------------------------------------------
_AGENT_TOKEN: str = issue_token(
    agent_id="load-test-agent",
    allowed_actions=["allocate", "approve"],
    ttl_minutes=120,
    signing_key=settings.jwt_signing_key,
)

_REVIEWER_TOKEN: str = issue_token(
    agent_id="load-test-reviewer",
    allowed_actions=["approve"],
    ttl_minutes=120,
    signing_key=settings.jwt_signing_key,
)

_AGENT_HEADERS: dict[str, str] = {"Authorization": f"Bearer {_AGENT_TOKEN}"}

# ---------------------------------------------------------------------------
# Workflow payload — a low-concentration, within-limits allocation.
# Most runs will pass policy and go to the human gate (not auto-complete)
# which exercises the full pipeline path.
# ---------------------------------------------------------------------------
_WORKFLOW_PAYLOAD: dict = {
    "agent_id": "load-test-agent",
    "action": "allocate",
    "payload": {
        "symbol": "SPY",
        "quantity": 50,
        "price": 450.0,
        "portfolio_nav": 1_000_000.0,
        "concentration_pct": 2.25,
        "sector_exposure_pct": 10.0,
        "leverage": 1.0,
    },
}


class WorkflowUser(HttpUser):
    """Simulates an AI agent submitting allocation requests at a moderate rate.

    Task weights:
        create_workflow  (weight 10) — primary scenario
        health_check     (weight  3) — lightweight health probe
        get_docs         (weight  1) — verify API docs are served
    """

    wait_time = between(0.5, 2.0)

    @task(10)
    def create_workflow(self) -> None:
        """POST /workflows/ and validate the response."""
        with self.client.post(
            "/workflows/",
            json=_WORKFLOW_PAYLOAD,
            headers=_AGENT_HEADERS,
            catch_response=True,
            name="/workflows/ [POST]",
        ) as resp:
            if resp.status_code == 201:
                resp.success()
            elif resp.status_code == 429:
                resp.success()  # Rate limit is expected under sustained load
            else:
                resp.failure(
                    f"Unexpected {resp.status_code}: {resp.text[:120]}"
                )

    @task(3)
    def health_check(self) -> None:
        """GET /health — verify the control plane is alive."""
        self.client.get("/health", name="/health [GET]")

    @task(1)
    def get_metrics(self) -> None:
        """GET /metrics — verify Prometheus scrape endpoint responds."""
        self.client.get("/metrics", name="/metrics [GET]")


class MonitoringUser(HttpUser):
    """Simulates a monitoring agent polling the health endpoint at low frequency.

    Models an external uptime checker or Prometheus scraper.
    """

    wait_time = between(5.0, 15.0)

    @task
    def health_probe(self) -> None:
        """GET /health — lightweight availability check."""
        self.client.get("/health", name="/health [monitor]")
