"""Prometheus metrics endpoint for AgentGuard operational observability.

Exposes all registered metrics in Prometheus text exposition format at
``GET /metrics``.  Designed for scraping by Prometheus, Grafana Cloud,
Datadog Agent, or any OpenMetrics-compatible collector.

The endpoint requires no authentication because metric names contain no
PII or sensitive business data — only counters and gauges describing
control-plane activity.

Metrics are defined in :mod:`agentguard.observability.metrics` and
incremented by the workflow nodes as side-effects of normal processing.

Scrape configuration example (prometheus.yml)::

    scrape_configs:
      - job_name: agentguard
        static_configs:
          - targets: ["localhost:8000"]
        metrics_path: /metrics
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

# Import metric objects to ensure they are registered before generate_latest() runs.
# The side-effect of this import is intentional: it registers the metrics in the
# default prometheus_client registry so they appear in /metrics even before the
# first workflow is processed.
import agentguard.observability.metrics as _  # noqa: F401

router = APIRouter(tags=["observability"])


@router.get("/metrics", include_in_schema=False)
async def prometheus_metrics() -> Response:
    """Return all Prometheus metrics in text exposition format.

    Returns:
        :class:`fastapi.responses.Response` with ``Content-Type``
        ``text/plain; version=0.0.4; charset=utf-8``.
    """
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )
