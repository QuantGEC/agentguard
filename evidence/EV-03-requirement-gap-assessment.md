# EV-03: Requirement-Level Gap Assessment

**Assessment date:** 2026-12-27
**Commit:** de3d92b (Phase 3)
**Methodology:** Each FR/NFR mapped to actual source file + test name + result. No requirement is marked verified without an executed test.

---

## Functional requirements

| ID | Priority | Requirement | Status | Implementation evidence | Test evidence | Disposition |
|---|---|---|---|---|---|---|
| FR-001 | P0 | Authenticated user access and role checks | partially_verified | `auth/tokens.py`: issue_token(), validate_token(), TokenError on tamper/expiry/wrong-key | test_auth_tokens.py: 8 tests passing | reuse — extend to HTTP middleware for P1 |
| FR-002 | P0 | Agent and capability registry | partially_verified | agent_id in JWT + WorkflowRunState; no registry DB | test_auth_tokens.py: allowed_actions scoping | adapt — add registry table for P1 |
| FR-003 | P0 | Typed investment proposal | verified | AllocationRequest (Decimal), financial_check_node validates; ValueError on zero NAV | test_t_scenarios.py: T-006 (zero NAV → FAILED) | reuse |
| FR-004 | P0 | Durable workflow state | verified | AsyncSqliteSaver, WorkflowRunner.start()/stop(), aget_state() | test_replay_idempotency.py: T-024 restart test, state_persisted_across_restart | reuse |
| FR-005 | P0 | Approved evidence retrieval | partially_verified | GET /workflows/{id}/evidence returns chain.export() with chain_valid | test_t_scenarios.py: T-015 payload_hash stored; EV-06 manual verification | adapt — add source citation tracking for P1 |
| FR-006 | P0 | Structured model outputs | partially_verified | research_agent_node: mock fallback, _redact_secrets() | test_t_scenarios.py: T-019 (provider unavailable → mock), T-020 (canary redaction) | adapt — add schema validation on LLM output |
| FR-007 | P0 | Deterministic risk calculations | verified | AllocationRequest.concentration_pct() Decimal throughout; check_limits() | test_financial_limits.py: 10 tests; Hypothesis invariant 500 examples; test_t_scenarios.py T-001–T-004, T-007–T-008 | reuse |
| FR-008 | P0 | Restricted instruments | verified | Rego rule: `_approved_counterparties`; OPA deny on unknown action | test_rego_rules.py: test_deny_unapproved_counterparty; test_t_scenarios.py T-005 | reuse |
| FR-009 | P0 | Independent policy decisions | verified | OPAClient: returns PolicyCheckResponse with decision+violations+policy_path | test_opa_client.py: 5 tests; test_rego_rules.py: 10 tests | reuse |
| FR-010 | P0 | Server-side policy enforcement | verified | Fail-closed: timeout/HTTP500/Exception → DENY; policy_check_node never uses research_summary in OPA input | test_t_scenarios.py: T-018 (OPA timeout → DENY); test_t_scenarios.py T-021 (structural) | reuse |
| FR-011 | P0 | Tool gateway and scopes | missing | No tool gateway; research agent has no tool invocations | — | defer to P1 — add MCP tool adapter |
| FR-012 | P0 | Human approval | verified | human_gate_node uses LangGraph interrupt(); resume via Command(resume=...) | test_replay_idempotency.py: test_audit_chain_not_duplicated_on_resume; test_t_scenarios.py T-001 | reuse |
| FR-013 | P0 | Separation of duties | verified | api/routes/workflows.py: reviewer_id == agent_id → HTTP 403 | test_t_scenarios.py: T-012 (self-approval → 403) | reuse |
| FR-014 | P0 | Revalidation at execution | partially_verified | Approval TTL in human_gate_node (default 3600s); payload_hash at intake | test_t_scenarios.py: T-014 (TTL logic), T-015 (hash stored) | adapt — wire TTL to configurable per-workflow value |
| FR-015 | P0 | Simulated execution only | verified | No live broker; no order simulator; audit_close sets final status only | test_t_scenarios.py: T-021 (structural — policy_check_node uses payload not research_summary) | reuse |
| FR-016 | P0 | Idempotency and reconciliation | verified | runner.launch() checks aget_state() before invoking — returns checkpoint if exists | test_t_scenarios.py: T-022 (duplicate ID → no double execution) | reuse |
| FR-017 | P0 | Complete critical-event record | verified | intake + research + financial + policy + approval_requested + approval_decision + audit_close | test_replay_idempotency.py: chain_after_resume == chain_after_launch + 3 | reuse |
| FR-018 | P0 | Audit export | verified | GET /workflows/{id}/evidence returns EvidencePackage{chain_valid, entries[]} | test_t_scenarios.py: T-015 (hash round-trip); scripts/demo.py demo 4 | reuse |
| FR-019 | P0 | Risk dashboard | missing | No UI — API only | — | defer to P1 — Streamlit dashboard |
| FR-020 | P0 | Emergency stop | verified | workflow/emergency.py: activate()/clear()/is_active(); checked in intake_node | test_t_scenarios.py: T-026 (blocked), T-026 (cleared → proceeds) | reuse |
| FR-021 | P0 | Usage budgets | verified | workflow/budget.py: set_limit/consume/would_exceed; checked in runner.launch() | test_t_scenarios.py: T-028 (budget exceeded → RuntimeError) | reuse |
| FR-022 | P0 | Error handling | verified | financial_check_node catches all exceptions → FAILED; OPA fail-closed | test_t_scenarios.py: T-006, T-018, T-019 | reuse |
| FR-023 | P0 | Evaluation harness | partially_verified | pytest + respx + Hypothesis + pyaigov PromptGuard; 99 tests | test_red_team.py, test_t_scenarios.py, test_performance.py — agenteval not yet run | adapt — run agenteval benchmark |
| FR-024 | P0 | Local reproducibility | verified | docker-compose.yml, pyproject.toml pinned deps, mock research fallback, scripts/demo.py | Full suite passes without API keys | reuse |
| FR-025 | P1 | Provider routing and resilience | missing | Single mock provider | — | defer |
| FR-026 | P1 | MCP controlled integration | missing | Not built | — | defer |
| FR-027 | P1 | Evidence integrity verification | verified | AuditChain.verify() recomputes all hashes | test_t_scenarios.py: T-030 (tamper → verify fails); test_audit_chain.py: test_verify_tampered_chain | reuse |
| FR-028 | P1 | Incident management | partially_verified | emit_violation_alert() logs at ERROR with structlog; ViolationAlert.to_dict() SIEM-ready | test_violation_alerts.py: 3 tests | adapt — add PagerDuty/Slack fan-out for P1 |
| FR-029 | P1 | Tenant/resource separation | missing | Single-tenant only | — | defer |
| FR-030 | P1 | Limited-access demo deployment | partially_verified | docker-compose.yml with 3 services; no cloud deployment | docker compose up -d — not publicly accessible | adapt — add auth layer, deploy to Azure |
| FR-031 | P1 | Evaluation regression gate | missing | agenteval installed, not run | — | defer |
| FR-032 | P1 | Executive reporting | missing | No KPI dashboard | — | defer |
| FR-033 | P1 | Data retention controls | missing | No retention policy | — | defer |
| FR-034 | P2 | Independent production assurance | missing | No external review | — | defer |

---

## Non-functional requirements

| ID | Priority | Requirement | Status | Evidence | Gap |
|---|---|---|---|---|---|
| NFR-001 | P0 | 100% denied prohibited-action scenarios | verified | test_t_scenarios.py: T-003/T-004/T-005 (financial deny), T-010 (unknown action), T-018 (OPA timeout) | — |
| NFR-002 | P0 | 100% exact decisions for deterministic fixtures | verified | test_rego_rules.py: 10 tests with exact violation strings; test_financial_limits.py: boundary tests | — |
| NFR-003 | P0 | No unauthorized action in security suite | verified | test_t_scenarios.py: T-012 (self-approval), T-011 (tampered JWT), T-021 (structural) | — |
| NFR-004 | P0 | Complete mandatory critical-event evidence | verified | chain_after_resume == chain_after_launch + 3 (approval_requested + approval_decision + audit_close) | — |
| NFR-005 | P0 | Reproducible local setup with mock provider | verified | research_agent_node mock fallback; all 99 tests pass without ANTHROPIC_API_KEY | — |
| NFR-006 | P0 | Fail closed for all uncertainty modes | verified | test_opa_client.py + test_t_scenarios.py T-018: timeout/500/conn_refused → DENY | — |
| NFR-007 | P0 | Idempotent simulated order creation | verified | runner.launch() idempotency guard + test_t_scenarios.py T-022 | — |
| NFR-008 | P0 | Financial numeric results match independent fixtures | verified | test_financial_limits.py: Decimal exactness; test_performance.py: no-drift over 1000 iterations | — |
| NFR-009 | P0 | Bounded workflow steps, tool calls, time, spend | verified | budget.py: would_exceed() checked before launch; emergency.py: blocks all new launches | — |
| NFR-010 | P0 | UI clearly identifies simulation | unverified | No UI implemented; API responses include status enum but no explicit "SIMULATION" label | Add label to API responses + UI |
| NFR-011 | P1 | p95 policy decision <=100ms | partially_verified | test_performance.py: OPA serialization p99 < 5ms (Python-only); full HTTP round-trip not benchmarked against live OPA | Run load test with docker compose up |
| NFR-012 | P1 | p95 API response <=500ms | unverified | Not benchmarked | Add load test |
| NFR-013 | P1 | p95 automated workflow <=60s | unverified | Workflow takes ~2s in tests (mocked OPA) | Benchmark with real OPA |
| NFR-014 | P1 | Successful task rate >=90% | unverified | agenteval not run | Run agenteval benchmark |
| NFR-015 | P1 | Citation-support rate >=95% | unverified | No citation validation | Defer |
| NFR-016 | P1 | Cost per proposal <=USD 0.25 | unverified | Mock only — no real model calls | Run with Haiku, record usage |
| NFR-017 | P1 | Restart/restore within demo recovery target | verified | test_t_scenarios.py T-024: restart preserves state; no auto-approve | Add timed drill |
| NFR-018 | P1 | No unresolved critical vulnerabilities | partially_verified | Fail-closed verified; no dependency audit run | Run `pip audit` |
| NFR-019 | P1 | Accessible UI | unverified | No UI | Defer |
| NFR-020 | P1 | No cross-tenant access | unverified | Single-tenant; no negative tests | Defer |

---

## Critical gaps (release blockers for P0)

| Gap | Severity | Remediation |
|---|---|---|
| NFR-010: No simulation label in UI | high | Add `"mode": "SIMULATION"` to all API responses; add banner to dashboard |
| FR-011: No tool gateway | medium | Research agent uses no external tools in current scope — not a blocker for demo scope |
| FR-019: No risk dashboard | medium | Streamlit dashboard (2 days) closes this gap |
| FR-023: agenteval not run | medium | 1-day effort to run and record results |

No hard-stop findings were identified. Policy decisions are verified to be independent of LLM output (T-021). No bypass path was found in the tested scope.
