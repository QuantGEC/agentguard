# EV-09: Decision and Approval Request

**Date:** 2026-12-27
**To:** Greg (project owner)
**From:** AgentGuard Phase 3 completion assessment

---

## Summary of current state

Phases 0–3 are complete. The AgentGuard control plane is a working, tested system:

- **99 tests passing**, 9 skipped (all with documented reasons), **0 failures**
- **94% test coverage** (gate: 80%)
- Full 6-node LangGraph workflow with durable checkpointing
- OPA fail-closed policy enforcement, hash-chained audit trail, JWT identity, human approval gate, emergency stop, budget enforcement, self-approval prevention, payload integrity, canary detection
- 32 T-scenario tests (23 implemented, 9 deferred to P1)
- Docker Compose stack (FastAPI + OPA + PostgreSQL)
- Runnable demo script (`scripts/demo.py`)

---

## Decisions requested

### 1. Reuse and scope confirmation

The scope implemented is: single-tenant, single-portfolio, demo-only (no live broker, no real client data, no cloud deployment). This is appropriate for the portfolio goal.

**Please confirm:** Is this the right flagship scope, or should we narrow further (e.g., just the OPA + audit chain as a standalone library)?

---

### 2. P1 work authorization

Based on EV-07, the highest-impact P1 items are:

| Item | Effort | Impact |
|---|---|---|
| BACK-001: Streamlit approval dashboard | 2 days | Enables visual demo for non-technical audiences |
| BACK-002: GitHub Actions CI | 0.5 days | Shows engineering discipline; 10 min to set up |
| BACK-003: agenteval benchmark run | 1 day | Closes the AI evaluation gap |
| BACK-004: JWT middleware enforcement | 0.5 days | Closes the security gap in EV-05 |

**Please confirm:** Which P1 items are authorized? Recommended order: BACK-002 → BACK-004 → BACK-003 → BACK-001.

---

### 3. Architecture decisions confirmed as-is

The following architectural choices are in place and have been validated:

- **OPA for policy** (not hardcoded Python rules) — ADR-001
- **LangGraph for workflow** (not Celery/Temporal) — ADR-002
- **SHA-256 hash chain for audit** (not database rows) — ADR-003
- **Decimal math throughout** — ADR-004
- **SQLite for demo, PostgreSQL path documented** — ADR-005

**Please confirm:** Are these architectural choices approved for the portfolio release, or should any be revisited?

---

### 4. External API tests and costs

Currently:
- No paid model calls (deterministic mock used for all tests)
- No external API access required
- Docker Compose requires local Docker

P1 would add:
- Optional: `ANTHROPIC_API_KEY` for real LLM research (cost: ~$0.001/request with claude-haiku)
- Optional: Azure deployment (cost: ~$50-100/month for Container Apps)

**Please confirm:** Is paid model usage authorized for BACK-003 (agenteval)? Estimated cost: < $1 total for 20 benchmark scenarios.

---

### 5. Repository actions

Authorized so far: local commits only (4 commits on `master`).

Proposed for P1:
- Create GitHub repository (public or private)
- Push current state
- Open first PR for BACK-002 + BACK-004

**Please confirm:** Authorize GitHub push + public repository creation?

---

### 6. Open questions

1. **Demo recording platform:** Loom (requires account) vs. YouTube unlisted vs. local MP4?
2. **External reviewer:** Do you have a peer engineer who can run the demo and confirm the controls work as described?
3. **Scope vs. breadth:** Should agenteval + a second evaluation dimension be added before the portfolio release, or is the current scope sufficient?

---

## Recommended next 7 days

If P1 is approved:

| Day | Action | Deliverable |
|---|---|---|
| 1 | BACK-002: GitHub Actions CI | Green CI badge |
| 1 | BACK-006: pip audit | Clean dependency report |
| 2 | BACK-004: JWT middleware | Auth-enforced API |
| 3–4 | BACK-003: agenteval run | Benchmark report in evidence/ |
| 4–5 | BACK-001: Streamlit dashboard | Visual approval UI |
| 6 | BACK-007: Demo recording | 10-minute Loom/video |
| 7 | Update README, evidence package | Portfolio release v0.2 |

After these 7 days, the project is at the **P1 portfolio release** checkpoint with an honest maturity scorecard of ~80/100.

---

**Stop here and await your decision before proceeding to P1 implementation.**
