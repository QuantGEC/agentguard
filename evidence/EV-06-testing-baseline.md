# EV-06: Testing and Verification Baseline

**Assessment date:** 2026-12-27
**Environment:** Windows 11 Pro, Python 3.13.12, D:\Users\AgentGuard

---

## Executed test run (2026-12-27)

```
Command: python -m pytest tests/ -q
Result:  99 passed, 9 skipped, 0 failed
Coverage: 94.24% (gate: 80%)
Duration: ~63 seconds
```

### Pass/skip/fail by file

| Test file | Tests | Pass | Skip | Fail | Purpose |
|---|---|---|---|---|---|
| test_audit_chain.py | 6 | 6 | 0 | 0 | Hash chain: genesis, append, linking, verify intact, verify tampered, export |
| test_financial_limits.py | 10 | 10 | 0 | 0 | Decimal math: boundary, Hypothesis invariant (500 examples), multi-violation |
| test_opa_client.py | 5 | 5 | 0 | 0 | OPA allow, deny, fail-closed (timeout/500/conn_refused) |
| test_api_health.py | 2 | 2 | 0 | 0 | Health endpoint: OPA reachable/unreachable |
| test_api_workflows.py | 3 | 3 | 0 | 0 | Create/get/404 workflow via API |
| test_workflow_e2e.py | 6 | 6 | 0 | 0 | Happy path, rejection, OPA deny, financial violation, fail-closed, tamper |
| test_auth_tokens.py | 8 | 8 | 0 | 0 | JWT issue/validate, scoped actions, expiry, tamper, wrong key, unique jti |
| test_violation_alerts.py | 3 | 3 | 0 | 0 | ViolationAlert: returns alert, SIEM dict, immutable |
| test_rego_rules.py | 10 | 10 | 0 | 0 | Each Rego rule, multiple violations, fail-closed |
| test_replay_idempotency.py | 4 | 4 | 0 | 0 | State persistence, no duplicate entries, no double approval, isolation |
| test_red_team.py | 5 | 4 | 1 | 0 | PromptGuard, false positives, ALL_PROBES, financial probes |
| test_t_scenarios.py | 42 | 33 | 9 | 0 | T-001–T-032 release-blocking scenarios |
| test_performance.py | 5 | 5 | 0 | 0 | Audit p99, Decimal math p99, serialization overhead, no-drift |
| **TOTAL** | **109** | **99** | **9** | **0** | |

---

## Coverage by module

| Module | Stmts | Miss | Cover | Critical? |
|---|---|---|---|---|
| alerts/violation.py | 22 | 0 | 100% | ✓ |
| audit/chain.py | 61 | 2 | 97% | ✓ |
| auth/tokens.py | 42 | 1 | 98% | ✓ |
| financial/limits.py | 66 | 2 | 97% | ✓ |
| policy/opa_client.py | 43 | 0 | 100% | ✓ |
| workflow/emergency.py | 19 | 0 | 100% | ✓ |
| workflow/budget.py | 33 | 5 | 85% | ✓ |
| workflow/nodes.py | 151 | 14 | 91% | ✓ |
| workflow/runner.py | 59 | 3 | 95% | ✓ |
| core/models.py | 43 | 0 | 100% | ✓ |
| api/routes/workflows.py | 63 | 9 | 86% | ✓ |
| workflow/state.py | 27 | 0 | 100% | ✓ |

---

## Skipped tests (documented, not failures)

| Test | Reason | Phase |
|---|---|---|
| T-013: wrong-tenant approval | Multi-tenant RBAC not built | P1 |
| T-016: policy change after approval | Live Rego reload not built | P1 |
| T-017: position data changes | Live data feed not built | P1 |
| T-023: timeout during simulation | No order simulator | P1 |
| T-025: restart after partial execution | Reconciliation not built | P1 |
| T-027: audit evidence unavailable | In-memory chain always present | P1 |
| T-029: invalid citation flagged | Citation validator not built | P1 |
| T-031: unauthorized data access | Data access controls not built | P1 |
| T-032: unauthorized provider fallback | Multi-provider routing not built | P1 |

---

## Known flaky tests

**test_position_value_invariant (Hypothesis):** Intermittently hits `HealthCheck.too_slow` on the first run on cold machines. Fixed by adding `suppress_health_check=[HealthCheck.too_slow]`. This is a test infrastructure issue, not a code defect.

---

## Missing coverage areas

| Area | Coverage | Gap |
|---|---|---|
| workflow/nodes.py: Anthropic API path | 0% | Requires ANTHROPIC_API_KEY; falls back to mock |
| api/routes/workflows.py: evidence 404 path | 0% | Easy to test — add test for GET /evidence on unknown workflow |
| workflow/budget.py: get_remaining None path | 0% | No limit set → returns None |

---

## Tests that cannot run (service unavailable)

| Test | Requires | Workaround |
|---|---|---|
| Live OPA load test | Docker + OPA running | `docker compose up -d` then run manually |
| Anthropic API path | ANTHROPIC_API_KEY | Mock fallback always used in CI |

---

## Proposed critical acceptance criteria (P0 release gate)

1. All 99 currently-passing tests continue to pass
2. Coverage ≥ 90% for `audit/`, `financial/`, `auth/`, `policy/` modules
3. Zero hard-stop findings in security review (EV-05)
4. `scripts/demo.py` completes without errors with `docker compose up -d`
5. `agenteval` baseline report generated and stored in `evidence/`

---

## Independent review recommendations

1. Have a second engineer run `git clone → docker compose up → python -m pytest` on a clean machine and record the result
2. Run `pip audit` and resolve any critical CVEs before P1 deployment
3. Run the full suite on Linux (CI) to verify no Windows-specific path issues
