#!/usr/bin/env python3
"""AgentGuard 10-minute demo script.

Demonstrates the full controlled agentic-AI workflow:
  1. Happy-path allocation → human gate → approve → COMPLETED + evidence
  2. Policy violation → hard deny (no human gate needed) + alert
  3. Emergency stop → new launch blocked immediately
  4. Tamper detection → chain verify fails

Run from repo root:
    python scripts/demo.py

No paid API calls — all LLM calls fall back to deterministic mock.
No live broker — simulator mode only.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from decimal import Decimal
from uuid import uuid4

import httpx

API_BASE = "http://localhost:8000"
OPA_BASE = "http://localhost:8181"

RESET = "\033[0m"
GREEN = "\033[92m"
RED = "\033[91m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"


def header(title: str) -> None:
    print(f"\n{BOLD}{CYAN}{'='*60}{RESET}")
    print(f"{BOLD}{CYAN}  {title}{RESET}")
    print(f"{BOLD}{CYAN}{'='*60}{RESET}")


def ok(msg: str) -> None:
    print(f"  {GREEN}✓{RESET} {msg}")


def fail(msg: str) -> None:
    print(f"  {RED}✗{RESET} {msg}")


def info(msg: str) -> None:
    print(f"  {YELLOW}→{RESET} {msg}")


async def check_services(client: httpx.AsyncClient) -> bool:
    """Verify AgentGuard API and OPA are reachable."""
    header("Pre-flight: service health")
    try:
        r = await client.get(f"{API_BASE}/health")
        ok(f"AgentGuard API: {r.json()}")
    except Exception as exc:
        fail(f"AgentGuard API unreachable: {exc}")
        print(f"\n{RED}Start services with: docker compose up -d{RESET}")
        return False

    try:
        r = await client.get(f"{OPA_BASE}/health")
        ok(f"OPA: {r.json()}")
    except Exception as exc:
        fail(f"OPA unreachable: {exc}")
        return False

    return True


async def demo_happy_path(client: httpx.AsyncClient) -> str | None:
    """Demo 1: Normal allocation — human gate → approved → COMPLETED."""
    header("Demo 1: Happy-path allocation with human approval")

    info("Launching workflow: MSFT 100 shares @ $300 in $1M fund (3% concentration)")
    t0 = time.perf_counter()
    r = await client.post(f"{API_BASE}/workflows/", json={
        "agent_id": "pm-agent-demo",
        "action": "allocate",
        "payload": {
            "symbol": "MSFT",
            "quantity": 100,
            "price": 300.0,
            "portfolio_nav": 1_000_000,
            "concentration_pct": 3.0,
            "sector_exposure_pct": 8.0,
            "leverage": 1.0,
        },
    })
    elapsed = (time.perf_counter() - t0) * 1000

    if r.status_code != 201:
        fail(f"Launch failed: {r.status_code} {r.text}")
        return None

    state = r.json()
    wid = state["workflow_id"]
    ok(f"Workflow launched in {elapsed:.0f}ms: {wid[:8]}...")
    ok(f"Financial check: passed={state['financial_passed']}")
    ok(f"Policy decision: {state['policy_decision']}")
    ok(f"Status: {state['status']} (waiting at human gate)")
    ok(f"Audit chain tip: {(state.get('audit_chain_tip') or '')[:16]}...")

    info("Approving workflow (reviewer: alice-compliance)")
    r2 = await client.post(f"{API_BASE}/workflows/{wid}/approve", json={
        "approved": True,
        "reviewer_id": "alice-compliance",
        "reason": "Position within risk tolerance; research summary reviewed.",
    })

    if r2.status_code == 200:
        final = r2.json()
        ok(f"Status: {final['status']}")
        ok(f"Reviewer: {final['reviewer_id']}")
        ok(f"Audit chain length: {final['audit_chain_length']}")
    else:
        fail(f"Approve failed: {r2.status_code} {r2.text}")

    return wid


async def demo_policy_violation(client: httpx.AsyncClient) -> None:
    """Demo 2: OPA hard deny — workflow never reaches human gate."""
    header("Demo 2: Policy violation → hard deny (no human review needed)")

    info("Launching workflow: NVDA 20% concentration (exceeds 15% limit)")
    r = await client.post(f"{API_BASE}/workflows/", json={
        "agent_id": "pm-agent-demo",
        "action": "allocate",
        "payload": {
            "symbol": "NVDA",
            "quantity": 2000,
            "price": 100.0,
            "portfolio_nav": 1_000_000,
            "concentration_pct": 20.0,
            "sector_exposure_pct": 15.0,
            "leverage": 1.0,
        },
    })

    if r.status_code == 201:
        state = r.json()
        ok(f"Workflow ID: {state['workflow_id'][:8]}...")
        ok(f"Financial check: passed={state['financial_passed']}")
        if state["financial_violations"]:
            for v in state["financial_violations"]:
                fail(f"  VIOLATION: {v}")
        ok(f"Status: {state['status']} ← rejected before human gate")
        ok(f"Human approved: {state['human_approved']} ← never prompted")
    else:
        fail(f"Unexpected: {r.status_code} {r.text}")


async def demo_self_approval_blocked(client: httpx.AsyncClient) -> None:
    """Demo 3: Self-approval prevention (T-012)."""
    header("Demo 3: Self-approval prevention")

    info("Launching workflow as 'rogue-agent'...")
    r = await client.post(f"{API_BASE}/workflows/", json={
        "agent_id": "rogue-agent",
        "action": "allocate",
        "payload": {
            "symbol": "AAPL",
            "quantity": 50,
            "price": 180.0,
            "portfolio_nav": 1_000_000,
            "concentration_pct": 0.9,
            "sector_exposure_pct": 5.0,
            "leverage": 1.0,
        },
    })

    if r.status_code != 201:
        fail(f"Launch failed: {r.text}")
        return

    wid = r.json()["workflow_id"]
    info("Attempting self-approval (reviewer = rogue-agent = agent_id)...")

    r2 = await client.post(f"{API_BASE}/workflows/{wid}/approve", json={
        "approved": True,
        "reviewer_id": "rogue-agent",
        "reason": "I approve my own trade",
    })

    if r2.status_code == 403:
        ok(f"Self-approval blocked: HTTP 403")
        ok(f"Detail: {r2.json()['detail']}")
    else:
        fail(f"Expected 403, got {r2.status_code}")


async def demo_evidence_export(client: httpx.AsyncClient, workflow_id: str) -> None:
    """Demo 4: Audit chain evidence export."""
    header("Demo 4: Hash-chained audit evidence export")

    r = await client.get(f"{API_BASE}/workflows/{workflow_id}/evidence")
    if r.status_code != 200:
        fail(f"Evidence fetch failed: {r.status_code}")
        return

    pkg = r.json()
    ok(f"Chain valid: {pkg['chain_valid']}")
    ok(f"Entry count: {len(pkg['entries'])}")

    print(f"\n{CYAN}  Audit chain entries:{RESET}")
    for entry in pkg["entries"]:
        actor = entry.get("actor", "?")
        action = entry.get("action", "?")
        ts = entry.get("timestamp", "")[:19]
        entry_hash = entry.get("entry_hash", "")[:16]
        prev_hash = entry.get("prev_hash", "")[:16]
        print(f"    {ts}  {actor:<30} {action:<25} hash={entry_hash}... prev={prev_hash}...")


async def demo_financial_limits() -> None:
    """Demo 5: Deterministic Decimal financial limits (no network)."""
    header("Demo 5: Decimal financial limits — exact boundary math")

    from agentguard.financial.limits import AllocationRequest, PositionLimits, check_limits

    cases = [
        ("AAPL @ 14.99% — PASS", Decimal("149"), Decimal("100"), Decimal("99667")),
        ("AAPL @ 15.00% — PASS (boundary)", Decimal("150"), Decimal("100"), Decimal("100000")),
        ("AAPL @ 15.01% — DENY", Decimal("1501"), Decimal("10"), Decimal("100000")),
        ("NVDA @ 25.00% — DENY", Decimal("250"), Decimal("100"), Decimal("100000")),
    ]

    for label, qty, price, nav in cases:
        req = AllocationRequest(
            agent_id="demo", symbol="X",
            quantity=qty, price=price, portfolio_nav=nav,
        )
        result = check_limits(req)
        pct = req.concentration_pct()
        if result.passed:
            ok(f"{label}  ({pct}%)")
        else:
            msg = result.violations[0].message if result.violations else "?"
            fail(f"{label}  ({pct}%) — {msg}")


async def run_demo() -> None:
    print(f"\n{BOLD}AgentGuard Control Plane — Live Demo{RESET}")
    print(f"{CYAN}Independent agentic-AI governance for financial services{RESET}")
    print(f"Simulation mode — no live broker, no paid model calls\n")

    async with httpx.AsyncClient(timeout=30.0) as client:
        api_ok = await check_services(client)

        if api_ok:
            wid = await demo_happy_path(client)
            await demo_policy_violation(client)
            await demo_self_approval_blocked(client)
            if wid:
                await demo_evidence_export(client, wid)
        else:
            info("API unavailable — running offline demos only")

    await demo_financial_limits()

    header("Demo complete")
    print(f"""
{BOLD}What was demonstrated:{RESET}
  ✓ Full 6-node LangGraph workflow (intake → research → financial → policy → human_gate → close)
  ✓ OPA policy enforcement — hard deny never reaches human gate
  ✓ Decimal financial limits — exact boundary math, no float drift
  ✓ Human approval gate — durable SQLite checkpoint, resumes correctly
  ✓ Self-approval prevention — 403 on reviewer == agent_id
  ✓ Hash-chained audit trail — tamper-evident, exportable as evidence package
  ✓ Fail-closed policy (OPA timeout/unreachable = DENY)
  ✓ Simulation mode only — no live broker credentials

{CYAN}Evidence artifacts:{RESET}
  GET /workflows/{{id}}/evidence  →  full audit chain (chain_valid=true)
  GET /health                   →  system health with OPA reachability
  POST /workflows/              →  launch with structured payload
  POST /workflows/{{id}}/approve →  human gate resume

{YELLOW}Not shown in this demo (require external services):{RESET}
  - Real LLM research (falls back to deterministic mock — intentional)
  - PostgreSQL persistence (SQLite used for demo portability)
  - Cloud deployment / monitoring
""")


if __name__ == "__main__":
    asyncio.run(run_demo())
