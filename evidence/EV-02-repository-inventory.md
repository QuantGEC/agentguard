# EV-02: Repository Inventory and Dependency Map

**Assessment date:** 2026-12-27
**Repo:** `D:\Users\AgentGuard`
**Git log:**
```
de3d92b  Phase 3: T-001–T-032 scenarios, performance NFRs, 94% coverage
(prior) Phase 2: Rego rules, JWT tokens, violation alerts, red-team tests
(prior) Phase 1: LangGraph 6-node workflow, human approval gate
(prior) Phase 0: Skeleton, OPA, audit chain, Decimal math
```

---

## Repository structure

```
D:\Users\AgentGuard\
├── src/agentguard/
│   ├── api/
│   │   ├── main.py                FastAPI app, lifespan context manager
│   │   └── routes/
│   │       ├── health.py          GET /health (OPA reachability check)
│   │       ├── policies.py        POST /policies/check (direct OPA proxy)
│   │       └── workflows.py       POST /workflows/, GET /evidence, POST /approve
│   ├── audit/
│   │   └── chain.py               SHA-256 hash-chained audit log
│   ├── auth/
│   │   └── tokens.py              HS256 JWT issue/validate, unique jti
│   ├── alerts/
│   │   └── violation.py           Immutable ViolationAlert, structlog ERROR
│   ├── core/
│   │   ├── config.py              Pydantic Settings, AGENTGUARD_ env prefix
│   │   └── models.py              PolicyDecision, WorkflowStatus, ApprovalRequest
│   ├── financial/
│   │   └── limits.py              AllocationRequest, check_limits(), Decimal math
│   ├── policy/
│   │   └── opa_client.py          OPAClient.check(), fail-closed on all exceptions
│   └── workflow/
│       ├── budget.py              Per-agent USD budget enforcement
│       ├── emergency.py           Thread-safe emergency stop circuit breaker
│       ├── graph.py               LangGraph StateGraph, build_graph()
│       ├── nodes.py               6 nodes + routing functions
│       ├── runner.py              WorkflowRunner, AsyncSqliteSaver lifecycle
│       └── state.py               WorkflowRunState TypedDict (20 fields)
├── tests/                         13 test files, 99 passed / 9 skipped
├── policies/financial/limits.rego Full Rego rule library
├── evidence/                      This directory — EV-01 through EV-09
├── scripts/demo.py                Runnable 10-minute demo
├── docker-compose.yml             agentguard + opa + postgres services
└── pyproject.toml                 All dependencies, coverage gate 80%
```

---

## Component inventory

| Component | File | Role | Status | Tests |
|---|---|---|---|---|
| FastAPI app | `api/main.py` | HTTP entry point, lifespan | ✓ Integrated | test_api_*.py |
| OPA client | `policy/opa_client.py` | Policy enforcement, fail-closed | ✓ Tested | test_opa_client.py |
| Audit chain | `audit/chain.py` | Hash-chained tamper-evident log | ✓ Tested | test_audit_chain.py |
| Financial limits | `financial/limits.py` | Decimal concentration/leverage checks | ✓ Tested | test_financial_limits.py |
| LangGraph workflow | `workflow/graph.py` | 6-node StateGraph compilation | ✓ Integrated | test_workflow_e2e.py |
| Workflow nodes | `workflow/nodes.py` | All 6 nodes + routing | ✓ Tested | test_workflow_e2e.py |
| Workflow runner | `workflow/runner.py` | SQLite lifecycle, launch/resume | ✓ Tested | test_replay_idempotency.py |
| JWT auth | `auth/tokens.py` | HS256 token issue/validate | ✓ Tested | test_auth_tokens.py |
| Violation alerts | `alerts/violation.py` | Immutable structlog alerts | ✓ Tested | test_violation_alerts.py |
| Emergency stop | `workflow/emergency.py` | Circuit breaker flag | ✓ Tested | test_t_scenarios.py |
| Budget tracker | `workflow/budget.py` | Per-agent USD limits | ✓ Tested | test_t_scenarios.py |
| Rego rules | `policies/financial/limits.rego` | concentration, leverage, drawdown, counterparty | ✓ Tested via mock | test_rego_rules.py |
| PromptGuard | pyaigov (external) | Injection detection | ✓ Tested | test_red_team.py |

---

## Dependencies

| Package | Version constraint | Role | License |
|---|---|---|---|
| fastapi | >=0.115.0 | HTTP framework | MIT |
| langgraph | >=0.2.0 | Workflow orchestration | MIT |
| langgraph-checkpoint-sqlite | (installed) | Durable SQLite checkpointing | MIT |
| pydantic | >=2.0 | Schema validation | MIT |
| pydantic-settings | >=2.0 | Config from env | MIT |
| httpx | >=0.27 | Async HTTP (OPA client) | BSD |
| structlog | >=24.0 | Structured logging | MIT |
| pyjwt | (installed) | HS256 JWT | MIT |
| hypothesis | >=6.100 | Property-based testing | MPL-2.0 |
| respx | >=0.21 | HTTP mock in tests | BSD |
| agenteval | >=0.1.0 | Agent evaluation (installed, not run) | Unknown |
| pyaigov | >=0.1.0 | PromptGuard, ALL_PROBES | Unknown |
| langfuse | >=2.0 | LLM observability (installed, not wired) | MIT |

---

## Architecture map

```
┌──────────────────────────────────────────────────────────────┐
│                    External callers                           │
│          (portfolio managers, review UI, CI tests)           │
└──────────────────┬───────────────────────────────────────────┘
                   │ HTTP
┌──────────────────▼───────────────────────────────────────────┐
│              AgentGuard FastAPI (port 8000)                   │
│  POST /workflows/   POST /workflows/{id}/approve             │
│  GET  /workflows/{id}/evidence   GET /health                 │
└──────────────────┬───────────────────────────────────────────┘
                   │ async
┌──────────────────▼───────────────────────────────────────────┐
│           WorkflowRunner (LangGraph StateGraph)               │
│  intake → research_agent → financial_check → policy_check    │
│               ↓                    ↓               ↓         │
│       [audit_chain]        [Decimal limits]    [OPA client]  │
│                                                      │        │
│  ← interrupt_before=["human_gate"] ─────────────────┘        │
│                                                               │
│  human_gate → audit_close                                     │
│       │                                                       │
│  AsyncSqliteSaver (durable checkpoint)                        │
└──────────────────┬───────────────────────────────────────────┘
                   │ HTTP POST
┌──────────────────▼───────────────────────────────────────────┐
│              OPA sidecar (port 8181)                          │
│         policies/financial/limits.rego                        │
│    concentration | leverage | drawdown | counterparty         │
└──────────────────────────────────────────────────────────────┘

Trust boundaries:
  - API layer validates agent JWT before accepting requests
  - OPA evaluates Rego independently — Python cannot override decisions
  - Audit chain is append-only; each entry hashes the previous
  - Human gate uses LangGraph interrupt — not a database flag
```

---

## Test commands (verified 2026-12-27)

```bash
# Full test suite
cd D:\Users\AgentGuard
python -m pytest tests/ -q
# Result: 99 passed, 9 skipped, 0 failed — 94% coverage

# Individual modules
python -m pytest tests/test_audit_chain.py -v
python -m pytest tests/test_financial_limits.py -v
python -m pytest tests/test_opa_client.py -v
python -m pytest tests/test_t_scenarios.py -v
python -m pytest tests/test_performance.py -v

# Services (requires Docker)
docker compose up -d
python scripts/demo.py
```
