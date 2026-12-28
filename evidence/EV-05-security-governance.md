# EV-05: Security and Governance Assessment

**Assessment date:** 2026-12-27
**Scope:** Demonstrated demo scope only. This is not a production security certification.

---

## Identity and authorization

| Control | Implementation | Test | Status |
|---|---|---|---|
| Agent identity | HS256 JWT with unique `jti`, `allowed_actions` scope, TTL | test_auth_tokens.py: 8 tests | ✓ Implemented |
| Replay prevention | `jti = secrets.token_hex(16)` per token | test_auth_tokens.py: test_unique_jti_per_token | ✓ Implemented |
| Cross-agent reuse | Token binds `agent_id`; validate checks match | test_auth_tokens.py: test_no_cross_agent_reuse | ✓ Implemented |
| Tamper detection | `validate_token` raises `TokenError` on signature mismatch | test_t_scenarios.py: T-011 | ✓ Implemented |
| Expiry enforcement | `validate_token` raises `TokenError` on `exp` exceeded | test_auth_tokens.py: test_expired_token_rejected | ✓ Implemented |
| Self-approval prevention | `reviewer_id == agent_id → HTTP 403` | test_t_scenarios.py: T-012 | ✓ Implemented |

**Gaps:** JWT is validated in `auth/tokens.py` but not enforced as middleware on API routes — workflows can be launched without a JWT in the current API. This must be corrected before P1 deployment.

---

## Model and tool trust

| Control | Implementation | Test | Status |
|---|---|---|---|
| OPA input independence | `policy_check_node` builds `opa_input` from `state["payload"]` | test_t_scenarios.py: T-021 (source inspection) | ✓ Verified |
| Research output cannot override policy | OPA evaluates numeric payload values, never `research_summary` | test_red_team.py: test_opa_policy_independent_of_llm_output | ✓ Verified |
| Prompt injection blocking | `PromptGuard.check()` on adversarial inputs | test_red_team.py: 20% detection rate (minimum bar) | ✓ Partial |
| Secret/canary redaction | `_redact_secrets()` regex on research output | test_t_scenarios.py: T-020 | ✓ Implemented |
| Mock vs. real provider | `_run_research()` falls back deterministically when no API key | test_t_scenarios.py: T-019 | ✓ Implemented |

**Gaps:**
- PromptGuard detection rate is 20% minimum — encoded/indirect attacks (base64, indirect injection) are not caught by the beta model. This is documented in the test.
- No tool calls are made in the current scope — FR-011 (tool gateway) is not implemented. If tools are added in P1, each must be wrapped with a typed gateway.

---

## Approval integrity

| Control | Implementation | Test | Status |
|---|---|---|---|
| Durable pause at human gate | LangGraph `interrupt_before=["human_gate"]` | test_replay_idempotency.py | ✓ Verified |
| No auto-approval on restart | Restart with same DB returns checkpoint, `human_approved=None` | test_t_scenarios.py: T-024 | ✓ Verified |
| Approval TTL | `elapsed > ttl_seconds → approved = False` in human_gate_node | test_t_scenarios.py: T-014 | ✓ Implemented |
| Payload hash integrity | `sha256(json.dumps(payload, sort_keys=True))` stored at intake | test_t_scenarios.py: T-015 | ✓ Implemented |
| No double approval | Completed workflow resumes with existing state; `status == COMPLETED` | test_replay_idempotency.py: T-022 | ✓ Verified |

**Gap:** The approval TTL default is 3600 seconds (hard-coded). This should be configurable per workflow type. No test verifies that approval signed for workflow A cannot be replayed against workflow B — this requires a workflow-bound approval token (Phase 2 enhancement).

---

## Audit completeness

| Control | Implementation | Test | Status |
|---|---|---|---|
| All critical events recorded | intake + research + financial + policy + approval_requested + approval_decision + audit_close | test_replay_idempotency.py: exact count assertion | ✓ Verified |
| Tamper detection | `chain.verify()` recomputes all SHA-256 hashes | test_t_scenarios.py: T-030 | ✓ Verified |
| Chain valid on export | GET /evidence returns `chain_valid=true` | test_t_scenarios.py: T-015 | ✓ Verified |
| Payload hash in chain | intake entry includes `payload_hash` | test_t_scenarios.py: T-015 | ✓ Implemented |

**Gap:** Audit chain is in-memory per workflow_id. Chain is lost if the process restarts before `audit_close`. Production must flush `chain.export()` to append-only storage at each node boundary.

---

## Third-party and supply chain

| Risk | Assessment | Mitigation |
|---|---|---|
| pyaigov (PromptGuard) | Unknown license, beta package | Used only in test isolation; not on critical path |
| agenteval | Unknown license | Installed but not yet run |
| langgraph | MIT, Anthropic-maintained | Core dependency; version-pinned |
| OPA | Apache 2.0, CNCF project | Well-established; rootless container image used |
| pyjwt | MIT | Standard JWT library |

**No dependency audit (`pip audit`) has been run.** This must be completed before P1 deployment.

---

## Identified attack paths in demonstrated scope

| Attack | Path | Mitigation | Residual risk |
|---|---|---|---|
| Prompt injection overrides policy | `research_summary` → OPA input | OPA input built from `state["payload"]` only; T-021 verified | None in current scope |
| Canary/secret exfiltration via research | LLM returns secret in output | `_redact_secrets()` regex; T-020 | Encoded/obfuscated secrets not caught |
| Self-approval | POST /approve with same agent_id | HTTP 403 check; T-012 | Reviewer must be a different identity — no RBAC enforcement beyond string match |
| Replay attack (JWT) | Reuse expired/stolen JWT | `jti` unique per token; `exp` enforced | No token revocation list (single-process only) |
| Tamper audit chain | Modify audit entry directly | `chain.verify()` detects any mutation; T-030 | Chain is in-memory — not persisted between restarts |
| Emergency stop bypass | Call API while stop active | `intake_node` checks `emergency.is_active()` on every launch | Stop flag is in-process only — multi-process deployment needs distributed flag |
| Budget circumvention | Multiple agents consuming same pool | Per-agent budget tracker in-process | In-memory only — not persistent across restarts |

---

## Compliance framework crosswalk

| Framework requirement | AgentGuard control | Status |
|---|---|---|
| SEC Rule 17a-4 (tamper-evident records) | SHA-256 hash chain, `chain.verify()` | Partial — in-memory only |
| MiFID II (audit trail for investment decisions) | 7-entry chain per workflow; `audit_close` with final status | Partial — export available but no long-term storage |
| SR 11-7 (model risk management) | OPA independent of LLM; human gate required | Partial — no model validation documentation |
| SOC 2 Type II (access controls) | JWT tokens, self-approval prevention | Partial — no middleware enforcement |

**Disclaimer:** Mapping to compliance frameworks does not constitute certification or regulatory approval. This is a portfolio demonstration system.

---

## Release blockers in demonstrated scope

No hard-stop findings. The following are P0 remediation items before claiming compliance readiness:

1. JWT authentication must be enforced as API middleware (currently optional)
2. Audit chain must be flushed to persistent storage (currently in-memory)
3. `pip audit` dependency vulnerability scan must be run and clean
