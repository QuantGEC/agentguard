# EV-01: Executive Assessment

**Project:** AgentGuard — Independent Control Plane for Agentic AI in Financial Services
**Repo:** `D:\Users\AgentGuard`
**Assessment date:** 2026-12-27
**Build phases complete:** 0, 1, 2, 3
**Test status:** 99 passed / 9 skipped / 0 failed
**Coverage:** 94%

---

## Strategic relevance

AgentGuard addresses the highest-barrier credibility gap for a Head of AI Engineering or CAIO role at a regulated financial institution: demonstrating that you can build governance **around** AI agents, not just applications **of** AI agents.

JPMorgan, BlackRock, and similar institutions do not need more AI engineers who can call the OpenAI API. They need leaders who understand model risk, audit trail requirements (SEC Rule 17a-4, MiFID II), policy-as-code, and human-in-the-loop controls at the system architecture level. AgentGuard demonstrates exactly that combination.

**Flagship scope recommendation:** The LangGraph workflow with OPA policy enforcement and hash-chained audit log. This is the differentiating vertical slice — it shows understanding of the problem that is invisible to most AI engineers.

---

## Current maturity (observed)

**Strengths:**
- Fail-closed OPA client is architecturally correct and tested against all failure modes (timeout, 500, connection refused)
- Hash-chained audit log matches the tamper-evidence pattern required by financial regulators; `chain.verify()` correctly detects single-entry mutation
- Decimal math throughout — no float contamination in position/NAV calculations; Hypothesis invariant tests with `suppress_health_check` document the boundary
- LangGraph checkpoint lifecycle is correctly implemented — the `AsyncSqliteSaver` context manager pattern is non-trivial and working
- Self-approval prevention, payload hashing, approval TTL, and emergency stop are built and tested
- 32 T-scenario tests — 23 implemented, 9 explicitly skipped with documented reasons (not hidden failures)

**Largest risks:**
1. **No UI** — Approver workflow exists via API only; no human-readable review screen
2. **No CI/CD** — Tests pass locally but no automated gate on push
3. **No agent-eval run** — The `agenteval` package is installed but no held-out benchmark has been run
4. **9 T-scenarios skipped** — Multi-tenant, live data feed, and order simulator scenarios not built
5. **SQLite for demo** — Production spec requires PostgreSQL; SQLite is acceptable for demo scope

**What is duplicated:** None. AgentGuard is a standalone control plane repo with no code duplicated from other repos.

---

## Go / conditional go / no-go

**Recommendation: Conditional Go**

The core control plane is implemented and tested. The conditions are:

1. Add a minimal approval UI (Streamlit or simple HTML dashboard) to demonstrate human-in-the-loop visually — otherwise the demo requires explaining API calls to non-technical hiring managers
2. Run an `agenteval` evaluation pass and record results to close EV-02 / FR-023
3. Set up GitHub Actions CI with the existing test suite (1 day effort)

Without these three additions, the project is compelling to technical reviewers but risky in executive or cross-functional interviews.

---

## Highest-impact actions (30-day plan)

| Priority | Action | Evidence created | Effort |
|---|---|---|---|
| P0 | Minimal Streamlit approval dashboard | Demo-ready UI for non-technical audiences | 2 days |
| P0 | GitHub Actions CI with coverage gate | Reproducible pipeline, NFR-005 evidence | 0.5 days |
| P0 | Run `agenteval` benchmark, export report | FR-023, NFR-014 evidence | 1 day |
| P1 | 10-minute demo recording | Portfolio artifact, EV-08 evidence | 1 day |
| P1 | External architecture review (1 peer) | Independent validation for LinkedIn case study | Async |

---

## Alternative smaller scope

If the full spec is excessive: implement only the OPA client + audit chain + hash integrity verification as a standalone Python library with 100% coverage and publish it on PyPI as `agentguard-core`. This is a 1-week project that creates a reusable, reviewable artifact that hiring managers can `pip install` and examine.

The current implementation is appropriately scoped — it is not over-engineered.

---

## Scope: ready vs. not ready

| Scope | Status |
|---|---|
| OPA fail-closed policy enforcement | Ready — tested, integrated |
| Hash-chained audit trail | Ready — tamper detection verified |
| Decimal financial limits | Ready — boundary tests, Hypothesis |
| LangGraph 6-node workflow | Ready — durable checkpointing, restart tested |
| Human approval gate | Ready — pause/resume, TTL, self-approval prevention |
| JWT agent identity | Ready — unique jti, replay prevention, action scoping |
| Emergency stop + budget enforcement | Ready — circuit breaker tested |
| Red-team / prompt injection tests | Ready — PromptGuard, 10 injection variants |
| Approval UI / dashboard | **Not ready** — API only |
| CI/CD pipeline | **Not ready** — local only |
| agent-eval benchmark run | **Not ready** — framework installed, not executed |
| PostgreSQL persistence | **Not ready** — SQLite used |
| Cloud deployment | **Not ready** — Docker Compose only |
| Multi-tenant isolation | **Not ready** — single-tenant |
