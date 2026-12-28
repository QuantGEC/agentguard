# EV-04: Architecture Review and ADR Backlog

**Assessment date:** 2026-12-27

---

## Target architecture

```
┌─────────────────────────────────────────────────────────────────┐
│  Callers: Portfolio Manager UI / CI / review dashboard          │
└────────────────────────┬────────────────────────────────────────┘
                         │ HTTPS + JWT
┌────────────────────────▼────────────────────────────────────────┐
│  AgentGuard Control Plane (FastAPI)                             │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  LangGraph StateGraph (6 nodes)                         │   │
│  │  intake → research_agent → financial_check →            │   │
│  │  policy_check → human_gate → audit_close                │   │
│  │                                                         │   │
│  │  Durable checkpoint: AsyncSqliteSaver (demo)            │   │
│  │                   / PostgreSQL + asyncpg (production)   │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐  │
│  │ Audit Chain  │  │ Financial    │  │ JWT Token Auth       │  │
│  │ (SHA-256)    │  │ Limits       │  │ (issue/validate)     │  │
│  │ append-only  │  │ (Decimal)    │  │                      │  │
│  └──────────────┘  └──────────────┘  └──────────────────────┘  │
└────────────┬───────────────────────────────────────────────────┘
             │ HTTP POST (fail-closed)
┌────────────▼───────────────────────────────────────────────────┐
│  OPA Policy Sidecar (port 8181)                                │
│  policies/financial/limits.rego                                │
│  Stateless, independent of AgentGuard Python code              │
└────────────────────────────────────────────────────────────────┘

Trust boundaries:
  B1: Internet → FastAPI (JWT authentication)
  B2: FastAPI → OPA (network; OPA failure = DENY)
  B3: FastAPI → SQLite/PostgreSQL (local only)
  B4: research_agent → Anthropic API (mock in demo; real key optional)
```

---

## ADR-001: OPA as independent policy evaluator

**Context:** Policy rules (concentration limits, leverage, counterparty whitelist) must be evaluable independently of application code. If rules are embedded in Python, they can be bypassed by calling the function with manipulated inputs.

**Decision:** OPA runs as a sidecar container. All policy decisions are made by evaluating Rego rules against raw payload values. The Python application cannot modify OPA's input after it is constructed — `policy_check_node` builds `opa_input` from `state["payload"]`, not from `state["research_summary"]`.

**Alternatives considered:**
- Hardcoded Python rules: simpler, but not independently auditable; hard to change without deployment
- Cloud OPA (OPA as a service): adds network dependency; not suitable for air-gapped environments

**Why chosen:** Rego is a declarative, versioned, independently auditable language. The same Rego file can be loaded into a live OPA instance used by compliance teams.

**Security consequence:** OPA failure = DENY. This is enforced in `opa_client.py` via three separate exception handlers (TimeoutException, HTTP 5xx, all other exceptions). Verified by test_opa_client.py and test_t_scenarios.py T-018.

**Reversibility:** High — OPA can be replaced with any HTTP-compatible policy engine without changing the application logic.

---

## ADR-002: LangGraph StateGraph for workflow orchestration

**Context:** A human approval gate requires durable pause/resume — the workflow must survive a process restart while waiting for approval (T-024). This cannot be achieved with a simple function chain.

**Decision:** LangGraph `StateGraph` with `interrupt_before=["human_gate"]` and `AsyncSqliteSaver` checkpointing. The graph is compiled once at startup and reused. The interrupt pattern is: `ainvoke` returns at the interrupt point; `ainvoke(Command(resume=...))` resumes from the checkpoint.

**Alternatives considered:**
- Celery + Redis: adds two more services; approval state must be managed separately
- Simple async/await with database polling: fragile; restart loses in-flight state
- Temporal.io: enterprise-grade but adds significant operational complexity

**Why chosen:** LangGraph provides durable interrupts natively. The checkpoint is the single source of truth for workflow state.

**Operational burden:** AsyncSqliteSaver is acceptable for demo scope. Production migration to `AsyncPostgresSaver` requires changing one line in `runner.py` (`CHECKPOINT_DB` → PostgreSQL DSN).

**Open question:** LangGraph's `ainvoke` with an existing thread_id re-runs the graph from the interrupt point, not from the checkpoint. The idempotency guard (`aget_state` check before `ainvoke`) prevents double execution but adds ~1 RTT latency per launch.

---

## ADR-003: SHA-256 hash-chained audit log

**Context:** Financial regulators (SEC Rule 17a-4, MiFID II) require tamper-evident records. A database table with an `updated_at` column is not tamper-evident — anyone with DB access can modify rows.

**Decision:** Each audit entry includes `sha256(prev_hash || entry_id || timestamp || actor || action || payload_hash)`. The chain is append-only. `chain.verify()` recomputes all hashes and fails on any mutation.

**Alternatives considered:**
- PostgreSQL with row-level security: provides access control, not tamper evidence
- Merkle tree: more complex, not needed for sequential audit log

**Why chosen:** Simple, deterministic, independently verifiable. The genesis hash (`"0"*64`) is a known constant — anyone can verify the chain from scratch without trusting AgentGuard.

**Limitation:** In-process chain is in memory — not durable across restarts unless persisted to PostgreSQL. Phase 1 uses SQLite checkpointing for workflow state but the audit chain itself is in-memory per workflow_id. Production must write `chain.export()` to append-only storage at `audit_close`.

---

## ADR-004: Decimal math for all financial calculations

**Context:** Float arithmetic produces non-deterministic rounding. `0.1 + 0.2 != 0.3` in IEEE 754. Financial calculations with float can produce different results on different platforms.

**Decision:** All quantities, prices, NAV, and percentages use `decimal.Decimal` with `ROUND_HALF_UP`. No floats in `AllocationRequest` or `check_limits()`. Floats appear only at the OPA client boundary (`float(payload.get(...))`) where JSON serialization requires them.

**Evidence:** Hypothesis invariant test (`test_position_value_invariant`) runs 500 examples with arbitrary Decimal inputs; `test_financial_decimal_no_drift_under_load` verifies 1000 iterations produce identical results.

---

## ADR-005: SQLite for demo, PostgreSQL for production

**Context:** `AsyncSqliteSaver` works with `:memory:` for test isolation and a file path for demo. It does not require a running PostgreSQL instance, simplifying local setup.

**Decision:** Use `AsyncSqliteSaver` for all phases up to and including the demo. Switch to `AsyncPostgresSaver` for P1 limited-access deployment.

**Migration path:** One line change in `workflow/runner.py` (`from_conn_string(CHECKPOINT_DB)` → `from_conn_string(POSTGRES_DSN)`). The LangGraph API is identical.

---

## Data flows

```
Launch request → JWT validate → runner.launch() → graph.ainvoke()
  → intake_node: hash payload, check emergency stop, append to audit chain
  → research_agent_node: call LLM (mock fallback), redact secrets
  → financial_check_node: AllocationRequest → check_limits() (Decimal)
  → route: violations? → audit_close (REJECTED); else → policy_check
  → policy_check_node: build OPA input from raw payload → POST to OPA
  → route: DENY? → audit_close (REJECTED); else → human_gate
  → [INTERRUPT] state saved to SQLite checkpoint
  → return state to caller (status=RUNNING)

Approve request → JWT validate → runner.resume(Command(resume={...}))
  → graph resumes at human_gate_node
  → human_gate_node: append approval_requested → interrupt returns → append approval_decision
  → audit_close_node: verify chain → append audit_close → COMPLETED/REJECTED

Evidence request → GET /workflows/{id}/evidence
  → chain.export() → {chain_valid, entries[]}
```
