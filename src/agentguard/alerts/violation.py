"""Structured policy violation alerts (FR-025, FR-026).

Every OPA DENY emits a structured alert payload logged at ERROR level via
structlog so the event surfaces automatically in any log aggregator (Datadog,
Splunk, CloudWatch).  The structured fields are SIEM-indexable.

Fan-out to external channels
-----------------------------
Set ``AGENTGUARD_ALERT_WEBHOOK_URL`` to enable HTTP fan-out on every DENY.
The webhook receives a ``POST`` with a JSON body matching :meth:`ViolationAlert.to_dict`.
Common targets:

* PagerDuty Events API v2 — ``https://events.pagerduty.com/v2/enqueue``
* Slack Incoming Webhooks — ``https://hooks.slack.com/services/…``
* Splunk HEC — ``https://<host>:8088/services/collector/event``
* Any SIEM ingest endpoint

The fan-out is best-effort: failures are logged at WARNING level and never
propagate to the caller so the governance decision is never blocked by an
alerting outage.

Design
------
* :func:`emit_violation_alert` is **synchronous** — it only emits the structlog
  event and returns the :class:`ViolationAlert` dataclass.
* :func:`dispatch_violation_webhook` is **async** — call it from an async
  context (e.g. the ``policy_check_node`` LangGraph node) with ``await``.
* The two functions are intentionally separate so ``emit_violation_alert`` can
  be called safely from sync code without an event loop.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import structlog

log = structlog.get_logger(__name__)


@dataclass(frozen=True)
class ViolationAlert:
    """Immutable snapshot of a policy violation event.

    Attributes:
        workflow_id: UUID string of the workflow that triggered the DENY.
        agent_id: Identifier of the agent that submitted the allocation.
        action: Action type, e.g. ``"allocate"``.
        violations: Human-readable list of policy rules that were breached.
        policy_path: OPA policy path that returned the DENY decision.
        opa_input: The exact input payload sent to OPA for auditability.
        detected_at: UTC timestamp of when the violation was detected.
    """

    workflow_id: str
    agent_id: str
    action: str
    violations: list[str]
    policy_path: str
    opa_input: dict[str, Any]
    detected_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-compatible dict suitable for webhook delivery.

        Returns:
            Dict with an ``"event"`` discriminator key plus all alert fields.
        """
        return {
            "event": "policy_violation",
            "workflow_id": self.workflow_id,
            "agent_id": self.agent_id,
            "action": self.action,
            "violations": self.violations,
            "policy_path": self.policy_path,
            "opa_input": self.opa_input,
            "detected_at": self.detected_at.isoformat(),
        }


def emit_violation_alert(
    workflow_id: str,
    agent_id: str,
    action: str,
    violations: list[str],
    policy_path: str,
    opa_input: dict[str, Any],
) -> ViolationAlert:
    """Build and immediately log a :class:`ViolationAlert` via structlog.

    Logs at ``ERROR`` level so the event surfaces in any log aggregator.
    Does **not** perform HTTP fan-out — call :func:`dispatch_violation_webhook`
    separately for that.

    Args:
        workflow_id: UUID string of the owning workflow.
        agent_id: Identifier of the submitting agent.
        action: Action type, e.g. ``"allocate"``.
        violations: List of human-readable rule violation messages.
        policy_path: OPA policy path that issued the DENY.
        opa_input: Exact OPA input payload (for audit trail).

    Returns:
        The constructed :class:`ViolationAlert` instance.
    """
    alert = ViolationAlert(
        workflow_id=workflow_id,
        agent_id=agent_id,
        action=action,
        violations=violations,
        policy_path=policy_path,
        opa_input=opa_input,
    )

    d = alert.to_dict()
    log.error(
        "policy_violation_alert",
        **{k: v for k, v in d.items() if k != "event"},
        alert_type=d["event"],
    )

    return alert


async def dispatch_violation_webhook(alert: ViolationAlert, webhook_url: str) -> None:
    """POST the alert payload to the configured webhook endpoint asynchronously.

    Uses an :class:`httpx.AsyncClient` with a 5-second timeout.  Any
    transport error or non-2xx response is logged at ``WARNING`` level and
    silently swallowed — an alerting outage must never block the governance
    decision that has already been recorded.

    Args:
        alert: The :class:`ViolationAlert` to deliver.
        webhook_url: HTTP(S) endpoint that will receive the ``POST`` request.

    Example::

        alert = emit_violation_alert(...)
        await dispatch_violation_webhook(alert, settings.alert_webhook_url)
    """
    import httpx

    payload = alert.to_dict()
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(webhook_url, json=payload)
            response.raise_for_status()
        log.info(
            "violation_webhook_delivered",
            workflow_id=alert.workflow_id,
            status_code=response.status_code,
            url=webhook_url,
        )
    except Exception as exc:
        log.warning(
            "violation_webhook_failed",
            workflow_id=alert.workflow_id,
            url=webhook_url,
            error=str(exc),
        )
