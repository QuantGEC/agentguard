# AgentGuard — Build Plan

Independent control plane for agentic AI in financial services.
Repo: `D:\Users\AgentGuard`

---

## Architectural Decision

**OPA boundary:** Rego enforces *what is allowed* (position limits, risk rules, compliance controls).
Python enforces *what happens* (workflow routing, state persistence, human gate mechanics).
Never cross this line. Never default-allow — always fail-closed.

---

## Phase 0 — Foundation ✅ (2026-12-22)

| Task | Status |
|---|---|
| `git init`, directory structure | Done |
| `pyproject.toml` with all deps | Done |
| Docker Compose: FastAPI + PostgreSQL + OPA | Done |
| FastAPI skeleton: `/health`, `/policies/check`, `/workflows/*` | Done |
| OPA client — fail-closed | Done |
| `policies/financial/limits.rego` — concentration, sector, leverage | Done |
| Hash-chained audit log (`audit/chain.py`) | Done |
| Deterministic Decimal financial limits (`financial/limits.py`) | Done |
| Test suite: audit chain, financial limits, OPA client, API | Done |

**Done when:** `docker compose up` → POST `/policies/check` with violating payload → OPA returns DENY → decision logged.

---

## Phase 1 — Vertical Slice (2–3 weeks)

**Goal:** One investment workflow, end-to-end, demo-able.

| Task | Notes |
|---|---|
| LangGraph 6-node workflow | `intake → research_agent → financial_check → policy_check → human_gate → audit_close` |
| Human approval gate | Workflow pauses at `awaiting_approval`, resumes on POST `/workflows/{id}/approve` |
| PostgreSQL persistence | Replace in-memory `_workflows` dict with real DB + Alembic migration |
| Langfuse integration | Wrap every LLM call, capture tokens + latency |
| Paper simulator | Extract hedgefund-poc paper broker as `agentguard.sandbox` |

**Done when:** A single PM request flows all 6 nodes, gets OPA-blocked, triggers human approval, resumes, closes with complete hash-chained audit log.

---

## Phase 2 — Controls (3–4 weeks)

**Goal:** All 34 FRs covered.

| Task | Spec FRs |
|---|---|
| Full Rego rule library (drawdown, counterparty whitelist, leverage cap) | FR-008–010 |
| Policy violation alerting (structured payload on every DENY) | FR-025–026 |
| Fail-closed enforcement tests (kill OPA mid-workflow) | FR-001–002 |
| Least-privilege per-agent JWT tokens | FR-011–012 |
| Idempotent workflow replay from checkpoint | FR-006–007 |
| Complete audit schema (hash-chained, PostgreSQL) | FR-019–020 |
| pyaigov red-team scenarios (prompt injection targeting policy bypass) | FR-027–028 |

---

## Phase 3 — Assurance (2–3 weeks)

**Goal:** All 32 release-blocking test scenarios (T-001–T-032) green.

| Task | Tool |
|---|---|
| Property-based financial math invariants | pytest + Hypothesis (500 examples) |
| Agent eval run vs AgentGuard-wrapped research agent | agent-eval (EV-02) |
| Performance NFRs (policy check < 50ms p99) | locust |
| Red-team run | pyaigov RedTeamRunner (EV-08) |
| Coverage gates | 95% line, 90% branch — no exceptions for audit/financial |

---

## Phase 4 — Portfolio Packaging (1 week)

| Deliverable | Spec Ref |
|---|---|
| EV-01: pyaigov package + PyPI stats | Section 19 |
| EV-02: agent-eval results on live agent | Section 19 |
| EV-03: OPA Rego rule library (annotated) | Section 19 |
| EV-04: LangGraph workflow diagram + Langfuse trace | Section 19 |
| EV-05: Audit evidence package (hash-chained export) | Section 19 |
| EV-06: Financial math invariant test results (Hypothesis) | Section 19 |
| EV-07: Human approval logs from demo run | Section 19 |
| EV-08: Red-team results (pyaigov RedTeamRunner) | Section 19 |
| EV-09: 10-minute demo recording (spec Section 18 script) | Section 18 |

---

## Critical Path

```
Phase 0: OPA sidecar + FastAPI skeleton ✅
    ↓
Phase 1: LangGraph + human gate + PostgreSQL + Langfuse
    ↓
Phase 2: Full Rego library + fail-closed + alerting
    ↓
Phase 3: T-001–T-032 test scenarios
    ↓
Phase 4: Evidence packaging + demo recording
```

React dashboard (approval queue UI) can run in parallel with Phase 2.

---

## Existing Assets Imported

| Asset | From | Role |
|---|---|---|
| pyaigov | Silver-Aperture/pyaigov | Safety guardrails, PII, red-team, compliance |
| agent-eval | Silver-Aperture/agent-eval | Evaluation engine, 13+ metrics |
| aegis-harness | Silver-Aperture/aegis-harness | GovernanceGate pattern (ported to governance/gate.py in Phase 1) |
| hedgefund-poc risk engine | TradingDesk/hedgefund-poc | Financial limit logic (rewritten with Decimal) |
