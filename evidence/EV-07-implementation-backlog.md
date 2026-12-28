# EV-07: Prioritized Implementation Backlog

**Assessment date:** 2026-12-27
**Current state:** Phases 0–3 complete. 99 tests passing. 94% coverage.

---

## P0 items (complete — no further action required)

All P0 items from the spec are either implemented and tested (FR-001 through FR-024 for in-scope controls) or explicitly deferred with documented reasons. See EV-03 for per-requirement disposition.

---

## P1 items (next sprint — portfolio release readiness)

### BACK-001: Minimal approval dashboard (Streamlit)

**Linked:** FR-019 (risk dashboard), NFR-010 (simulation label)
**Scope:** Read-only Streamlit app showing:
  - Pending approvals (GET /workflows/ filtered to RUNNING status)
  - Workflow detail view (audit chain, research summary, violations)
  - Approve/reject buttons (POST /workflows/{id}/approve)
  - Clear "SIMULATION MODE" banner
**Files:** `src/agentguard/dashboard/app.py`, `requirements-dashboard.txt`
**Dependencies:** None (reads existing API)
**Acceptance test:** `streamlit run src/agentguard/dashboard/app.py` → approve a workflow via UI → status changes to COMPLETED
**Effort:** 2 days
**Risk:** Low — Streamlit is a wrapper around existing API
**Excludes:** Authentication, real-time updates, mobile layout
**Evidence artifact:** Screen recording of approval workflow in dashboard

---

### BACK-002: GitHub Actions CI pipeline

**Linked:** FR-024 (local reproducibility), NFR-005
**Scope:** `.github/workflows/test.yml` running on push to main:
  - `python -m pytest tests/ --cov-fail-under=80`
  - Upload coverage report as artifact
  - Badge in README
**Files:** `.github/workflows/test.yml`
**Dependencies:** None (all tests use mocks)
**Acceptance test:** Push to main → green check in GitHub Actions
**Effort:** 0.5 days
**Risk:** Very low
**Evidence artifact:** GitHub Actions run URL

---

### BACK-003: agenteval benchmark run

**Linked:** FR-023 (evaluation harness), NFR-014
**Scope:** Run `agenteval` against the research_agent node with 20+ synthetic allocation scenarios. Record pass/fail per category. Export report.
**Files:** `eval/run_agenteval.py`, `eval/fixtures/`, `evidence/agenteval-report.json`
**Dependencies:** agenteval installed (confirmed); mock research fallback available
**Acceptance test:** `python eval/run_agenteval.py` → report saved with ≥20 evaluated scenarios, success rate documented
**Effort:** 1 day
**Risk:** Medium — agenteval API surface needs to be mapped to AgentGuard's research_agent interface
**Excludes:** Paid model calls (use mock fallback)
**Evidence artifact:** `evidence/agenteval-report.json`

---

### BACK-004: JWT middleware enforcement

**Linked:** FR-001 (authenticated access), EV-05 security gap
**Scope:** Add FastAPI `Depends(verify_jwt)` to all workflow routes. JWT header required: `Authorization: Bearer <token>`. Return 401 on missing/invalid token.
**Files:** `src/agentguard/api/dependencies.py`, update `api/routes/workflows.py`
**Dependencies:** `auth/tokens.py` (exists)
**Acceptance test:** POST /workflows/ without JWT → HTTP 401; with valid JWT for `allocate` action → 201
**Effort:** 0.5 days
**Risk:** Low — tokens module already exists
**Evidence artifact:** test_api_workflows.py with auth headers

---

### BACK-005: Audit chain PostgreSQL persistence

**Linked:** FR-017 (complete critical-event record), ADR-003 gap
**Scope:** At `audit_close_node`, write `chain.export()` to PostgreSQL `audit_entries` table. Table is append-only (no UPDATE/DELETE grants for app user). Separate read endpoint for export.
**Files:** `src/agentguard/audit/postgres.py`, migration in `alembic/versions/`
**Dependencies:** `asyncpg`, `alembic` (both installed)
**Acceptance test:** Workflow completes → `SELECT COUNT(*) FROM audit_entries WHERE workflow_id=...` = 7; `chain.verify()` on reconstructed chain passes
**Effort:** 1.5 days
**Risk:** Medium — requires PostgreSQL running; must handle transaction rollback correctly
**Rollback:** Revert migration; in-memory chain continues to work

---

### BACK-006: `pip audit` and dependency review

**Linked:** NFR-018 (no unresolved critical CVEs)
**Scope:** Run `pip audit`; resolve any CRITICAL or HIGH severity findings; document MEDIUM findings.
**Effort:** 0.5 days
**Risk:** Depends on findings

---

### BACK-007: 10-minute demo recording

**Linked:** EV-08 (portfolio differentiation)
**Scope:** Record `scripts/demo.py` running against `docker compose up -d`. Narrate each section. Post to private Loom or YouTube unlisted.
**Effort:** 1 day (recording + editing)
**Evidence artifact:** URL in `evidence/demo-recording.md`

---

## P2 items (after portfolio release)

| ID | Item | Linked | Effort | Notes |
|---|---|---|---|---|
| BACK-008 | Multi-tenant isolation | FR-029 | 3 days | JWT `tenant_id` claim; row-level security in PostgreSQL |
| BACK-009 | Live OPA policy reload (T-016) | FR-014 | 2 days | OPA bundle API; revalidate on-approval |
| BACK-010 | Order simulator with idempotency key | T-023 | 2 days | In-memory order book; dedup on `workflow_id` |
| BACK-011 | MCP tool gateway | FR-011, FR-026 | 3 days | Typed adapter; scope enforcement |
| BACK-012 | Cloud deployment (Azure Container Apps) | FR-030 | 3 days | Bicep template; cost cap; monitoring |
| BACK-013 | Executive reporting dashboard | FR-032 | 2 days | KPIs, open incidents, limit utilization |
| BACK-014 | Independent external security review | FR-034 | External | Peer or contractor review |

---

## Dependency order

```
BACK-002 (CI)
  → BACK-003 (agenteval — needs clean CI environment)
  → BACK-004 (JWT middleware — needs CI to verify auth tests)
  → BACK-005 (PostgreSQL — needs CI to verify migration)

BACK-001 (dashboard — independent, can start now)
BACK-006 (pip audit — independent, do first)
BACK-007 (demo recording — after BACK-001 for visual demo)
```

---

## Suggested first P1 pull request

After owner approval: **BACK-002 + BACK-004** (CI pipeline + JWT middleware) in one PR. These are low-risk, high-signal changes that make the project visibly production-oriented. CI badge + auth enforcement are the two things a technical hiring manager will check first.
