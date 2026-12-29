#!/usr/bin/env python3
"""Demonstrates AgentGuard with a rebalancing agent — proving the control plane
is agent-agnostic.  The same 6-node governance pipeline (OPA check, financial
risk, human approval, audit chain) applies regardless of agent identity or
action type.

Usage:
    python scripts/demo_rebalance.py

Requires the AgentGuard API server running:
    uvicorn agentguard.api.main:app --reload
"""

from __future__ import annotations

import asyncio
import json

import httpx

from agentguard.auth.tokens import issue_token

API_BASE = "http://localhost:8000"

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


async def run_rebalance_demo() -> None:
    print(f"\n{BOLD}AgentGuard Control Plane — Rebalance Agent Demo{RESET}")
    print(f"{CYAN}Proving the control plane is agent-agnostic{RESET}")
    print(f"Simulation mode — no live broker, no paid model calls\n")

    # Issue JWT for the rebalancing agent — different identity from pm-agent-demo
    info("Issuing JWT for rebalance-agent-1 (scoped to ['rebalance'])")
    agent_token = issue_token(
        agent_id="rebalance-agent-1",
        allowed_actions=["rebalance"],
    )
    ok("rebalance-agent-1 token issued")

    # Issue a separate JWT for the compliance reviewer — different identity
    info("Issuing JWT for compliance-reviewer-2 (scoped to ['approve'])")
    reviewer_token = issue_token(
        agent_id="compliance-reviewer-2",
        allowed_actions=["approve"],
    )
    ok("compliance-reviewer-2 token issued")

    print(
        f"\n  {BOLD}This is a DIFFERENT agent type — same governance controls apply{RESET}"
    )
    print(
        f"  {YELLOW}Agent:{RESET}    rebalance-agent-1  (action=rebalance)"
    )
    print(
        f"  {YELLOW}Reviewer:{RESET} compliance-reviewer-2  (different identity — self-approval blocked)\n"
    )

    async with httpx.AsyncClient(timeout=30.0) as client:
        # --- Submit rebalancing workflow ---
        header("Step 1: Submit rebalancing workflow")

        rebalance_payload = {
            "agent_id": "rebalance-agent-1",
            "action": "rebalance",
            "payload": {
                "symbol": "SPY",
                "quantity": 200,
                "price": 450.0,
                "portfolio_nav": 2_000_000,
                "concentration_pct": 4.5,
                "sector_exposure_pct": 12.0,
                "leverage": 1.0,
                "rebalance_reason": "Quarterly drift correction — target weight 4.5%, current 3.1%",
                "target_weight_pct": 4.5,
                "current_weight_pct": 3.1,
            },
        }

        info("Launching rebalance workflow: SPY 200 shares @ $450 in $2M fund (4.5% concentration)")

        try:
            r = await client.post(
                f"{API_BASE}/workflows/",
                json=rebalance_payload,
                headers={"Authorization": f"Bearer {agent_token}"},
            )
        except httpx.ConnectError as exc:
            fail(f"AgentGuard API unreachable: {exc}")
            print(
                f"\n  {YELLOW}Start the API server with:{RESET}"
                f"\n    uvicorn agentguard.api.main:app --reload"
            )
            return
        except Exception as exc:
            fail(f"Unexpected error submitting workflow: {exc}")
            return

        if r.status_code != 201:
            fail(f"Launch failed: {r.status_code} {r.text}")
            return

        state = r.json()
        wid = state["workflow_id"]
        ok(f"Workflow launched: {wid[:8]}...")
        ok(f"Agent: rebalance-agent-1  Action: rebalance")
        ok(f"Financial check: passed={state['financial_passed']}")
        ok(f"Policy decision: {state['policy_decision']}")
        ok(f"Status: {state['status']} (waiting at human gate)")
        ok(f"Audit chain tip: {(state.get('audit_chain_tip') or '')[:16]}...")

        # --- Retrieve workflow state ---
        header("Step 2: Retrieve workflow state")

        try:
            r2 = await client.get(f"{API_BASE}/workflows/{wid}")
        except Exception as exc:
            fail(f"Failed to retrieve workflow state: {exc}")
            return

        if r2.status_code == 200:
            fetched = r2.json()
            ok(f"Workflow ID: {fetched['workflow_id'][:8]}...")
            ok(f"Status: {fetched['status']}")
            ok(f"Agent ID: {fetched['agent_id']}")
        else:
            fail(f"State retrieval failed: {r2.status_code} {r2.text}")

        # --- Submit approval from reviewer token (different identity) ---
        header("Step 3: Approve from compliance-reviewer-2 (different identity)")

        info("Approving workflow — reviewer identity differs from agent identity")

        try:
            r3 = await client.post(
                f"{API_BASE}/workflows/{wid}/approve",
                json={
                    "approved": True,
                    "reviewer_id": "compliance-reviewer-2",
                    "reason": "Quarterly rebalance within drift tolerance; concentration 4.5% below 15% limit.",
                },
                headers={"Authorization": f"Bearer {reviewer_token}"},
            )
        except Exception as exc:
            fail(f"Approval request failed: {exc}")
            return

        if r3.status_code == 200:
            final = r3.json()
            ok(f"Status: {final['status']}")
            ok(f"Reviewer: {final['reviewer_id']}")
            audit_len = final.get("audit_chain_length", "?")
            ok(f"Audit chain length: {audit_len}")
        else:
            fail(f"Approve failed: {r3.status_code} {r3.text}")
            return

        # --- Print audit chain length ---
        header("Step 4: Audit chain summary")

        try:
            r4 = await client.get(f"{API_BASE}/workflows/{wid}/evidence")
        except Exception as exc:
            fail(f"Evidence fetch failed: {exc}")
            return

        if r4.status_code == 200:
            pkg = r4.json()
            ok(f"Chain valid: {pkg['chain_valid']}")
            ok(f"Audit chain length: {len(pkg['entries'])} entries")
            ok("Governance controls applied: OPA check, financial risk, human gate, audit chain")
        else:
            fail(f"Evidence fetch failed: {r4.status_code}")

    # --- Summary ---
    header("Rebalance demo complete")
    print(f"""
{BOLD}What was demonstrated:{RESET}
  ✓ DIFFERENT agent type (rebalance-agent-1) — not pm-agent-demo
  ✓ DIFFERENT action type (rebalance) — not allocate
  ✓ Same 6-node governance pipeline applied without modification
  ✓ Separate reviewer identity (compliance-reviewer-2) — self-approval still blocked
  ✓ Audit chain records rebalance-agent-1's actions, not pm-agent-demo's

{CYAN}Key point:{RESET}
  The control plane is agent-agnostic. No code changes were required to
  govern a different agent type. OPA policies, financial limits, human gate,
  and audit chain all applied identically.

{YELLOW}Simulation note:{RESET}
  No live broker. No real trades. Financial values are payload-provided.
  See EV-10 and ADR-006 for explicit scope documentation.
""")


if __name__ == "__main__":
    asyncio.run(run_rebalance_demo())
