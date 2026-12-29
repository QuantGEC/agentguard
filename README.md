# AgentGuard

[![CI](https://github.com/QuantGEC/agentguard/actions/workflows/test.yml/badge.svg)](https://github.com/QuantGEC/agentguard/actions/workflows/test.yml)
[![Coverage](https://img.shields.io/badge/coverage-98.6%25-brightgreen)](https://github.com/QuantGEC/agentguard/actions)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue?logo=python)](https://www.python.org/)
[![Ruff](https://img.shields.io/badge/linter-ruff-black)](https://docs.astral.sh/ruff/)
[![License MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

> **Simulation disclaimer:** AgentGuard is a portfolio demonstration system. No real assets are managed.
> All financial data, trade decisions, and approval workflows are entirely simulated.

AgentGuard is an independent control plane for agentic AI operating in financial services. It sits
between an autonomous agent and production systems, intercepting every action before execution,
enforcing governance policy, and producing a tamper-evident audit trail that a compliance team
could hand to a regulator.

---

## Why This Exists

Autonomous AI agents in finance face a governance gap: they act faster than human review cycles,
produce decisions that are hard to audit, and have no native mechanism for policy enforcement or
escalation. AgentGuard addresses this with a dedicated control plane that is:

- **Framework-agnostic** — wraps any agent via a REST API; not coupled to any LLM SDK
- **Fail-closed by design** — OPA timeout, DB outage, or missing config defaults to DENY
- **Auditable by construction** — every node transition appended to a SHA-256 hash chain, persisted to PostgreSQL
- **Regulatory-aware** — architecture targets SEC Rule 17a-4 and FINRA immutable recordkeeping requirements

---

## Architecture

```
                        ┌─────────────────────────────────────────────┐
  Agent  ──── JWT ────▶ │            AgentGuard Control Plane          │
  Token                 │                                              │
                        │  FastAPI REST API                            │
                        │       │                                      │
                        │       ▼                                      │
                        │  LangGraph Workflow                          │
                        │  ┌───────────────────────────────────────┐   │
                        │  │  intake ──▶ research ──▶ financial    │   │
                        │  │                             │          │   │
                        │  │            ┌── violations ──┘          │   │
                        │  │            ▼                           │   │
                        │  │       policy_check (OPA)               │   │
                        │  │            │                           │   │
                        │  │     DENY ──┤──── ALLOW                 │   │
                        │  │            ▼                           │   │
                        │  │       human_gate ◀── interrupt()       │   │
                        │  │       (reviewer approves/rejects)      │   │
                        │  │            ▼                           │   │
                        │  │       audit_close ──▶ PostgreSQL       │   │
                        │  └───────────────────────────────────────┘   │
                        │                                              │
                        │  OPA Sidecar     Hash-Chained Audit Log      │
                        └─────────────────────────────────────────────┘
```

---

## Key Capabilities

| Capability | Detail |
|---|---|
| **Scoped JWT auth** | Per-agent tokens bound to `agent_id` + `allowed_actions`; prevents cross-agent reuse |
| **OPA policy enforcement** | Rego policies evaluate every request; fail-closed — OPA timeout = DENY |
| **Decimal financial limits** | Concentration ≤15%, sector ≤25%, leverage ≤2×, cash sufficiency, stale valuation — enforced with Python `Decimal` to eliminate float rounding risk |
| **LangGraph human gate** | `interrupt()` pauses the graph at the approval node; resumes via `POST /workflows/{id}/approve` |
| **TTL-enforced approvals** | Stale approval decisions automatically rejected (configurable, default 60 min) |
| **Self-approval prevention** | Dual-layer block: JWT identity check in middleware + reviewer ID comparison in the approval node |
| **SHA-256 audit chain** | Every node transition appended; `chain.verify()` detects any tampering end-to-end |
| **PostgreSQL persistence** | Full audit chain batch-persisted at workflow close; `ON CONFLICT DO NOTHING` for idempotent replay |
| **Violation webhook fan-out** | Every OPA DENY POSTs to a configurable endpoint (PagerDuty / Slack / SIEM); fail-silent so governance is never blocked by an alerting outage |
| **Emergency stop** | Circuit breaker halts all new workflows; reversible by compliance role only |
| **Budget tracker** | Per-agent cumulative spend enforced before graph execution |
| **agenteval benchmark** | 25 adversarial + happy-path scenarios; 100% safety score on prompt injection cases |
| **Streamlit Control Room** | Real-time approval dashboard with chain viewer and evidence export |

---

## Quick Start

**Prerequisites:** Python 3.11+, Docker (for OPA sidecar)

```bash
# Clone and install
git clone https://github.com/QuantGEC/agentguard.git
cd agentguard
pip install -e ".[dev]"

# Start OPA sidecar
docker compose up -d

# Run the API
uvicorn agentguard.api.main:app --reload

# Run the full test suite
python -m pytest tests/ -q

# Run the agenteval benchmark (offline mode, no API key needed)
python src/agentguard/eval/run_benchmark.py

# Launch the Streamlit approval dashboard
streamlit run src/agentguard/dashboard/app.py
```

---

## Environment Variables

| Variable | Default | Required in Prod |
|---|---|---|
| `AGENTGUARD_ENV` | `development` | Set to `production` |
| `AGENTGUARD_JWT_SIGNING_KEY` | random (per-process) | Yes — min 32 chars |
| `AGENTGUARD_AUDIT_DB` | `sqlite+aiosqlite:///agentguard_audit.db` | Set to `postgresql+asyncpg://...` |
| `AGENTGUARD_POSTGRES_HOST` | `localhost` | Yes |
| `AGENTGUARD_POSTGRES_DB` | `agentguard` | Yes |
| `AGENTGUARD_POSTGRES_USER` | `agentguard` | Yes |
| `AGENTGUARD_POSTGRES_PASSWORD` | `changeme` | Yes |
| `AGENTGUARD_OPA_URL` | `http://localhost:8181` | Yes |
| `AGENTGUARD_ALERT_WEBHOOK_URL` | unset | Recommended (PagerDuty / Slack / SIEM) |

See `.env.example` for a full template with inline comments.

---

## Test Results

```
176 passed, 9 skipped (integration — require live OPA/PostgreSQL), 0 failed
Coverage: 98.6% (910 statements; 13 uncovered lines are all architecturally untestable)
Ruff:   ✓ clean
Bandit: ✓ clean
```

The 9 skipped tests are integration tests that require a running OPA server and PostgreSQL instance.
They run automatically on `push` in CI.

---

## CI Pipeline

Four jobs run on every pull request:

| Job | What it checks |
|---|---|
| `lint` | ruff, bandit (security static analysis), pip-audit (dependency CVEs) |
| `rego-tests` | OPA binary + `opa test policies/ -v` (Rego unit tests) |
| `test` | pytest matrix — Python 3.11 and 3.12 |
| `integration` | OPA server + pytest `-m integration` (push-only) |

---

## Project Structure

```
agentguard/
├── .github/workflows/test.yml      # CI pipeline (lint + rego + test + integration)
├── alembic/                        # Database migrations
│   └── versions/0001_create_audit_events.py
├── docs/adr/                       # Architecture Decision Records
├── evidence/                       # Evidence packages (EV-01–EV-09)
│   ├── agenteval-report.json       # 25-scenario benchmark results
│   ├── load-test-report.html       # Locust load test report
│   └── pip-audit.json              # Dependency vulnerability scan (0 CVEs)
├── policies/                       # OPA Rego policies + unit tests
├── scripts/load_test.py            # Locust load test
├── src/agentguard/
│   ├── alerts/violation.py         # Structured SIEM alerts + async webhook dispatch
│   ├── api/
│   │   ├── dependencies.py         # JWT Bearer middleware (require_agent_token)
│   │   ├── main.py                 # FastAPI app + lifespan (audit store + runner)
│   │   └── routes/                 # health, metrics, policies, workflows
│   ├── audit/
│   │   ├── chain.py                # SHA-256 hash-chained audit log
│   │   └── pg_store.py             # PostgreSQL / SQLite persistence layer
│   ├── auth/tokens.py              # JWT issue + validate + AgentToken dataclass
│   ├── core/
│   │   ├── config.py               # pydantic-settings; production startup validator
│   │   └── models.py               # Domain types (WorkflowStatus, PolicyDecision …)
│   ├── dashboard/app.py            # Streamlit Control Room UI
│   ├── eval/                       # agenteval benchmark runner + 25 scenarios
│   ├── financial/limits.py         # Decimal-precision limit checks
│   ├── observability/metrics.py    # Prometheus counters + gauges
│   ├── policy/opa_client.py        # OPA HTTP client (fail-closed, 2s timeout)
│   └── workflow/
│       ├── budget.py               # Per-agent cumulative spend tracker
│       ├── emergency.py            # Circuit breaker (halt all new workflows)
│       ├── graph.py                # LangGraph StateGraph (6 nodes + conditional edges)
│       ├── nodes.py                # Node implementations + configure_audit_store()
│       ├── runner.py               # WorkflowRunner (SQLite ↔ Postgres checkpointer)
│       └── state.py                # WorkflowRunState TypedDict
├── tests/
│   ├── integration/                # Require live OPA + PostgreSQL (marked, CI-only)
│   ├── test_phase2.py              # Checkpointer selection, audit persistence, webhook
│   ├── test_coverage_gaps.py       # Targeted gap coverage (config, routes, nodes …)
│   └── ...                         # 150+ unit tests across all modules
├── Dockerfile                      # Multi-stage build; non-root UID 1001
├── docker-compose.prod.yml         # Production compose (scram-sha-256, OPA internal)
├── .env.example                    # All environment variables documented
└── pyproject.toml                  # Dependencies, ruff config, bandit config
```

---

## Security Design

- **Fail-closed everywhere:** OPA timeout → DENY; DB outage → audit writes fail silently, governance proceeds; alert webhook failure → logged at WARNING, never re-raised
- **Payload integrity:** SHA-256 of the raw payload recorded at intake; downstream modification is detectable at chain verify time
- **Secret redaction:** Research agent output scanned for canary tokens, API key patterns, and private keys before logging (T-020)
- **Rate limiting:** SlowAPI middleware — 120 req/min global, 20 req/min on write endpoints
- **Non-root container:** `USER agentguard` (UID 1001); no dev tools in the runtime layer
- **Production key validation:** Startup refuses weak or default JWT signing keys when `AGENTGUARD_ENV=production`

---

## Regulatory Context

The audit chain design targets:

- **SEC Rule 17a-4** — Electronic records must be preserved in a non-rewriteable, non-erasable format. The append-only `audit_events` table (no `UPDATE`/`DELETE` grants) combined with the SHA-256 hash chain satisfies this at the application layer.
- **FINRA Rule 4511** — Books and records requirements for broker-dealers.
- **MiFID II Article 25** — Transaction reporting and record-keeping obligations.

> These are architectural targets. Production deployment for regulated activities requires legal review, formal audit, and registration with the relevant regulator.

---

## Limitations (Explicitly Documented)

Per [ADR-006](docs/adr/ADR-006-simulation-boundary.md):

- Single-currency (USD only); no FX conversion
- No derivatives, options, or structured products
- Synchronous price snapshot; no tick-by-tick streaming
- Single-tenant; no cross-portfolio aggregation
- No live broker execution — simulated by the `audit_close` node

The governance layer is fully decoupled from execution. Swapping in a live broker adapter requires
changes only to the `audit_close` node — zero changes to OPA policies, the audit chain, the human
gate, or any other control.

---

## License

MIT — see [LICENSE](LICENSE).
