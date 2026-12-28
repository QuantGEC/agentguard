"""Performance NFR tests — in-process latency benchmarks.

Policy check < 50ms p99, audit write < 20ms in-process.
These are micro-benchmarks that bypass network I/O (OPA is mocked).
They verify that AgentGuard's own code (hashing, Decimal math, chain ops)
adds minimal overhead to the critical path.
"""

from __future__ import annotations

import statistics
import time
from decimal import Decimal

import pytest

from agentguard.audit.chain import AuditChain
from agentguard.core.config import settings
from agentguard.core.models import PolicyCheckRequest
from agentguard.financial.limits import AllocationRequest, check_limits
from agentguard.policy.opa_client import OPAClient

OPA_URL = f"{settings.opa_url}/v1/data/agentguard/financial"
OPA_ALLOW = {"result": {"allow": True, "violations": []}}

# NFR targets
POLICY_CHECK_P99_MS = 50.0
AUDIT_WRITE_P99_MS = 20.0
FINANCIAL_CHECK_P99_MS = 5.0

ITERATIONS = 100


# ---------------------------------------------------------------------------
# Audit chain write latency
# ---------------------------------------------------------------------------

def test_audit_chain_append_p99_under_20ms():
    """Audit chain append must complete in < 20ms p99 (in-process, no I/O)."""
    chain = AuditChain()
    latencies: list[float] = []

    for i in range(ITERATIONS):
        t0 = time.perf_counter()
        chain.append(
            actor=f"agent-{i}",
            action="policy_check",
            payload={"decision": "allow", "latency_ms": 1.5, "iteration": i},
        )
        latencies.append((time.perf_counter() - t0) * 1000)

    p99 = sorted(latencies)[int(ITERATIONS * 0.99)]
    mean = statistics.mean(latencies)
    print(f"\nAudit append: mean={mean:.3f}ms, p99={p99:.3f}ms")
    assert p99 < AUDIT_WRITE_P99_MS, (
        f"Audit chain append p99={p99:.2f}ms exceeds {AUDIT_WRITE_P99_MS}ms NFR"
    )


def test_audit_chain_verify_p99_under_50ms():
    """Chain verify (SHA-256 re-computation) must complete in < 50ms for 100-entry chain."""
    chain = AuditChain()
    for i in range(100):
        chain.append(f"actor-{i}", f"action-{i}", {"i": i})

    latencies: list[float] = []
    for _ in range(20):
        t0 = time.perf_counter()
        valid = chain.verify()
        latencies.append((time.perf_counter() - t0) * 1000)
    assert valid

    p99 = sorted(latencies)[int(len(latencies) * 0.99)]
    print(f"\nChain verify (100 entries): mean={statistics.mean(latencies):.3f}ms, p99={p99:.3f}ms")
    assert p99 < POLICY_CHECK_P99_MS, (
        f"Audit chain verify p99={p99:.2f}ms exceeds {POLICY_CHECK_P99_MS}ms NFR"
    )


# ---------------------------------------------------------------------------
# Financial limit check latency (Decimal math)
# ---------------------------------------------------------------------------

def test_financial_check_p99_under_5ms():
    """Financial limit check (pure Decimal math) must complete in < 5ms p99."""
    latencies: list[float] = []

    for i in range(ITERATIONS):
        req = AllocationRequest(
            agent_id="agent",
            symbol="MSFT",
            quantity=Decimal(str(100 + i)),
            price=Decimal("300.00"),
            portfolio_nav=Decimal("1000000"),
            current_sector_exposure_pct=Decimal("5.0"),
            current_leverage=Decimal("1.2"),
        )
        t0 = time.perf_counter()
        check_limits(req)
        latencies.append((time.perf_counter() - t0) * 1000)

    p99 = sorted(latencies)[int(ITERATIONS * 0.99)]
    mean = statistics.mean(latencies)
    print(f"\nFinancial check: mean={mean:.3f}ms, p99={p99:.3f}ms")
    assert p99 < FINANCIAL_CHECK_P99_MS, (
        f"Financial check p99={p99:.2f}ms exceeds {FINANCIAL_CHECK_P99_MS}ms NFR"
    )


# ---------------------------------------------------------------------------
# OPA client latency (mocked — measures serialization + HTTP request overhead)
# ---------------------------------------------------------------------------

def test_opa_request_serialization_p99_under_5ms():
    """OPA client Python-side serialization (no I/O) must be < 5ms p99.

    The 50ms production NFR includes real network + OPA execution time.
    This benchmark isolates our Python code's contribution (Pydantic
    serialization, dict construction) which must be < 5ms on its own.
    """
    import json as _json

    latencies: list[float] = []

    for i in range(ITERATIONS):
        req = PolicyCheckRequest(
            agent_id=f"agent-{i}",
            action="allocate",
            payload={
                "action": "allocate",
                "single_name_pct": 5.0,
                "sector_pct": 10.0,
                "leverage": 1.0,
            },
        )
        t0 = time.perf_counter()
        # Benchmark just the serialization path (no I/O)
        body = req.model_dump()
        _ = _json.dumps({"input": body["payload"]})
        latencies.append((time.perf_counter() - t0) * 1000)

    p99 = sorted(latencies)[int(ITERATIONS * 0.99)]
    mean = statistics.mean(latencies)
    print(f"\nOPA serialization (no I/O): mean={mean:.3f}ms, p99={p99:.3f}ms")
    assert p99 < 5.0, (
        f"OPA Python serialization p99={p99:.2f}ms — our code adds too much overhead"
    )


# ---------------------------------------------------------------------------
# Hash chain: concentration_pct Decimal exactness under repeated load
# ---------------------------------------------------------------------------

def test_financial_decimal_no_drift_under_load():
    """Decimal math must not accumulate float drift over 1000 iterations."""
    # 1/3 of $1M NAV = $333,333.33 position
    errors = 0
    for _ in range(1000):
        req = AllocationRequest(
            agent_id="agent",
            symbol="MSFT",
            quantity=Decimal("333333"),
            price=Decimal("1.00"),
            portfolio_nav=Decimal("1000000"),
        )
        pct = req.concentration_pct()
        # 333333 / 1000000 * 100 = 33.3333%
        expected = Decimal("33.3333")
        if pct != expected:
            errors += 1
    assert errors == 0, f"Decimal drift detected in {errors}/1000 iterations"
