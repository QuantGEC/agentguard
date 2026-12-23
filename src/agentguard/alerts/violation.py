"""Structured policy violation alerts (FR-025, FR-026).

Every OPA DENY emits a structured alert payload logged at ERROR level
with structlog. In production this fan-outs to ops channels (PagerDuty,
Slack, SIEM). For Phase 2: structured log + audit chain entry.

The alert is immutable: it captures the exact OPA input, the violations,
and the workflow context at the moment of denial.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import structlog

log = structlog.get_logger(__name__)


@dataclass(frozen=True)
class ViolationAlert:
    """Immutable record of a policy violation event."""

    workflow_id: str
    agent_id: str
    action: str
    violations: list[str]
    policy_path: str
    opa_input: dict[str, Any]
    detected_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict[str, Any]:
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
    """Emit a structured alert for a policy violation.

    Logs at ERROR level so it surfaces in any log aggregator (Datadog,
    Splunk, CloudWatch). The structured fields are SIEM-indexable.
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
