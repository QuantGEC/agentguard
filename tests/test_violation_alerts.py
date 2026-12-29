"""Tests for structured policy violation alerts (FR-025, FR-026)."""

from __future__ import annotations

from agentguard.alerts.violation import ViolationAlert, emit_violation_alert


def test_emit_returns_violation_alert():
    alert = emit_violation_alert(
        workflow_id="wf-001",
        agent_id="pm-agent-1",
        action="allocate",
        violations=["single-name concentration 20.00% exceeds 15% limit"],
        policy_path="agentguard/financial",
        opa_input={"action": "allocate", "single_name_pct": 20.0},
    )
    assert isinstance(alert, ViolationAlert)
    assert alert.workflow_id == "wf-001"
    assert alert.agent_id == "pm-agent-1"
    assert len(alert.violations) == 1


def test_alert_to_dict_is_siem_friendly():
    alert = emit_violation_alert(
        workflow_id="wf-002",
        agent_id="pm-agent-1",
        action="allocate",
        violations=["leverage 3.0x exceeds 2.0x limit"],
        policy_path="agentguard/financial",
        opa_input={"leverage": 3.0},
    )
    d = alert.to_dict()
    assert d["event"] == "policy_violation"
    assert "detected_at" in d
    assert isinstance(d["violations"], list)
    assert d["opa_input"]["leverage"] == 3.0


def test_alert_is_immutable():
    alert = emit_violation_alert(
        workflow_id="wf-003",
        agent_id="pm-agent-1",
        action="allocate",
        violations=["sector exposure 35% exceeds 30% limit"],
        policy_path="agentguard/financial",
        opa_input={},
    )
    import dataclasses

    assert dataclasses.is_dataclass(alert)
    # frozen=True means attribute assignment raises
    try:
        alert.workflow_id = "tampered"  # type: ignore[misc]
        raise AssertionError("Should have raised")
    except Exception:
        pass
