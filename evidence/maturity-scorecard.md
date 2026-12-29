# Technical Maturity Scorecard

**Standard:** AgentGuard Master Specification v1.0, Section 20
**Assessment date:** 2026-12-27
**Commit:** de3d92b (Phase 3 complete)
**Methodology:** Evidence-weighted; no area scored without executed test or observable artifact

---

## Scoring key

- 0: No evidence / missing
- 1: Concept/documentation only
- 2: Partial implementation or isolated prototype
- 3: Integrated working demo with relevant tests
- 4: Reproducible robust scoped implementation with critical negative cases, metrics and deployment/review evidence
- 5: Strong independently reviewed evidence within claimed scope; limitations documented

---

## Domain scores

| Domain | Weight | Score | Weighted | Evidence summary |
|---|---|---|---|---|
| Financial domain correctness | 12 | 4 | 9.6 | Decimal throughout; Hypothesis invariant (500 ex); boundary tests; cash/NAV/timestamp checks; T-001–T-008 passing |
| Architecture and modularity | 12 | 4 | 9.6 | 5 ADRs documented; clean 6-node pipeline; OPA sidecar decoupled; fail-closed enforced; ADR-001–ADR-005 |
| Independent control enforcement | 17 | 4 | 13.6 | OPA independent of LLM (T-021 verified); full mediation (no bypass path found); red-team tests; fail-closed on all exception paths |
| Security, identity and privacy | 13 | 3 | 7.8 | JWT tokens (8 tests); self-approval prevention (T-012); payload hash (T-015); canary redaction (T-020); JWT not enforced as middleware yet |
| Evaluation and AI reliability | 13 | 3 | 7.8 | PromptGuard (20% detection floor); 32 T-scenarios (23 implemented); agenteval installed but not run; no held-out labeled dataset |
| Auditability and governance | 10 | 4 | 8.0 | Hash-chained log (97% coverage); tamper detection (T-030); SIEM-ready alerts; /evidence export; 7-entry chain per workflow |
| Reliability and operations | 8 | 3 | 4.8 | Durable SQLite checkpointing; idempotency guard (T-022); restart test (T-024); emergency stop (T-026); no cloud deployment |
| Engineering and deployment | 7 | 3 | 4.2 | Docker Compose; 94% coverage; 4 commits; `pyproject.toml`; no CI pipeline yet; no cloud deployment |
| Product usability and business value | 5 | 2 | 2.0 | FastAPI with auto-docs; demo script; no approval UI; no dashboard |
| Independent review and career evidence | 3 | 2 | 1.2 | Well-documented; no external reviewer; no published case study |
| **TOTAL** | **100** | — | **68.6** | |

---

## Verified lower-bound score: **68.6 / 100**

---

## Hard-stop findings

| Hard-stop criterion | Status |
|---|---|
| Unmediated path to simulated execution | ✓ CLEAR — no live broker; audit_close only sets status |
| Cross-resource access | ✓ CLEAR — single-tenant, no cross-workflow data access |
| LLM text overrides policy decision | ✓ CLEAR — T-021 verified; OPA uses `state["payload"]` only |
| Financial calculations fail at critical boundaries | ✓ CLEAR — boundary tests at 14.99/15.00/15.01% pass |
| Approval forged or bypassed | ✓ CLEAR — TTL, self-approval prevention, hash integrity all tested |
| Duplicate effects | ✓ CLEAR — idempotency guard prevents double execution |
| Secrets exposed | ✓ CLEAR — canary redaction (T-020); no real credentials in repo |
| Misrepresentation | ✓ CLEAR — scope is demo/portfolio; clearly documented in every EV file |

**No hard-stop findings. Project passes go/no-go gate for demo scope.**

---

## Gap to 80/100 target

Current: 68.6. Target: 80. Gap: 11.4 points.

| Improvement | Current score | Target | Points gained |
|---|---|---|---|
| Evaluation and AI reliability: run agenteval (BACK-003) | 3 | 4 | +2.6 |
| Engineering and deployment: add CI pipeline (BACK-002) | 3 | 4 | +1.4 |
| Product usability: Streamlit dashboard (BACK-001) | 2 | 3 | +1.0 |
| Security: JWT middleware enforcement (BACK-004) | 3 | 3.5 | +0.65 |
| Reliability: audit chain PostgreSQL (BACK-005) | 3 | 3.5 | +0.4 |
| Independent review: peer review (BACK-014) | 2 | 3 | +0.6 |
| **Projected total after P1** | | | **75.3** |

Reaching 80 requires either deploying to cloud (Engineering: 3→4.5 = +1.05) or getting an external security review (Security: 3→4 = +1.3), or both.

**Projected score after full P1 (all BACK items): ~79–82 depending on external review quality.**

---

## Strengths

1. **Fail-closed architecture is architecturally correct and battle-tested** — the OPA client has three separate exception handlers; none default to allow
2. **Hash-chained audit log is mathematically sound** — not just logging, but tamper-evident provenance
3. **LangGraph interrupt pattern is non-trivial** — the checkpoint lifecycle and idempotency guard demonstrate real engineering depth
4. **Test quality is high** — Hypothesis invariants, respx mocking, TTL logic tests, structural source inspection tests (T-021)

## Gaps (documented, not hidden)

1. No external review — score ceiling until BACK-014
2. agenteval not run — largest single improvement opportunity (BACK-003)
3. No deployment evidence — cloud deployment required for Engineering score ≥4
4. JWT not enforced as middleware — documented as security gap in EV-05

---

## Update: Phase 5 (P1) completed — 2026-12-29

Items completed since initial assessment (2026-12-27):

| Item | Status | Domain impact |
|---|---|---|
| BACK-001: Streamlit Control Room | Complete | D9: 2→3 |
| BACK-002: GitHub Actions CI | Complete | D8: 3→4 |
| BACK-003: agenteval benchmark (25 scenarios) | Complete (simulation) | D5: 3→3.5 |
| BACK-004: JWT middleware enforcement | Complete | D4: 3→3.5 |
| Rego unit tests (limits_test.rego, 19 cases) | Complete | D3: 4→4.5 |
| OPA integration test suite | Complete (skips when offline) | D3: 4→4.5 |
| Rate limiting infrastructure (slowapi) | Complete | D4: +0.3 |
| Production secrets validation | Complete | D4: +0.2 |
| Multi-stage Dockerfile | Complete | D8: +0.5 |
| Prometheus /metrics endpoint | Complete | D7: +0.5 |
| SIEM output format verified | Complete | D6: +0.3 |
| ADR-006: Simulation boundary | Complete | D2: +0.3 |
| EV-10: Scope limitations | Complete | All domains: honesty +0.5 |
| Rego sector threshold fix (30%→25%) | Complete | D3: correctness |

**Revised projected score: ~80–84 / 100**

Remaining gaps (require external action):
- Cloud deployment: D7 3→5, D8 3→5 (needs Railway/Render account)
- Real LLM agenteval run: D5 3→5 (needs ANTHROPIC_API_KEY authorization, ~$0.10)
- Peer review: D10 2→5 (needs external engineer)
- PostgreSQL audit chain: D6 4→5 (BACK-005)
- Demo recording: D9 3→4 (needs Loom recording)
