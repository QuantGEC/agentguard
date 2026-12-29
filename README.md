# AgentGuard

[![CI](https://img.shields.io/github/actions/workflow/status/gregsilver/agentguard/test.yml?branch=main&label=CI&logo=github)](https://github.com/gregsilver/agentguard/actions)
[![Coverage](https://img.shields.io/badge/coverage-94%25-brightgreen)](https://github.com/gregsilver/agentguard/actions)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue?logo=python)](https://www.python.org/)
[![License MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

> **Simulation disclaimer:** AgentGuard is a portfolio demonstration system. All financial data,
> trade decisions, and approval workflows are entirely simulated. No real assets are managed.

AgentGuard is an independent control plane for agentic AI operating in financial services. It
intercepts every agent action before execution, evaluates it against OPA governance policies and
configurable risk limits, enforces a human-in-the-loop approval gate for high-risk decisions, and
records a tamper-evident hash-chained audit trail architected to support SEC 17a-4, MiFID II, and FINRA
recordkeeping obligations — all without coupling to any specific LLM framework or agent SDK.

---

## Architecture

```
  ┌────────────────────────────────────────────────────────────────────┐
  │                         AgentGuard Control Plane                   │
  │                                                                    │
  │  ┌─────────────┐    ┌──────────────┐    ┌────────────────────┐    │
  │  │  Agent JWT  │───▶│  FastAPI     │───▶│  LangGraph         │    │
  │  │  (scoped)   │    │  REST API    │    │  Workflow Engine    │    │
  │  └─────────────┘    └──────┬───────┘    └────────┬───────────┘    │
  │                            │                     │                │
  │                     ┌──────▼───────┐    ┌────────▼───────────┐    │
  │                     │  OPA Policy  │    │  6-Node Pipeline   │    │
  │                     │  Engine      │    │                    │    │
  │                     └──────────────┘    │  1. ingest         │    │
  │                                         │  2. opa_check      │    │
  │  ┌─────────────────────────────────┐    │  3. financial_risk │    │
  │  │       Human Approval Gate       │◀───│  4. risk_gate      │    │
  │  │   Streamlit Control Room UI     │    │  5. human_gate ◀── interrupt
  │  └─────────────────────────────────┘    │  6. execute        │    │
  │                                         └────────────────────┘    │
  │  ┌─────────────────────────────────────────────────────────────┐  │
  │  │        Hash-Chained Audit Trail (SHA-256, EV-05)            │  │
  │  └─────────────────────────────────────────────────────────────┘  │
  └────────────────────────────────────────────────────────────────────┘
```

---

## Key Capabilities

| Capability | Detail | Spec Ref |
|---|---|---|
| **Scoped JWT auth** | Per-agent tokens bound to `agent_id` + `allowed_actions`; short-lived, no cross-agent reuse | FR-011, FR-012 |
| **OPA policy engine** | Rego policies evaluate every action before execution; allow/deny/violations surfaced | FR-003 |
| **Financial risk limits** | Concentration ≤15%, sector ≤25%, leverage ≤2× enforced with `Decimal` arithmetic | FR-005 |
| **Human-in-the-loop gate** | LangGraph interrupt before `execute`; reviewer JWT cannot match originating agent | T-012 |
| **Self-approval prevention** | Dual-layer block: request-body reviewer_id check + JWT identity check | T-012 |
| **Hash-chained audit trail** | SHA-256 chain, `chain.verify()` detects any tampering; exportable as JSON | EV-05 |
| **Emergency stop** | Circuit-breaker halts all in-flight workflows; reversible by compliance only | FR-010 |
| **Budget tracker** | Per-agent cumulative spend enforced across workflow lifecycle | FR-007 |
| **agenteval benchmark** | 25 adversarial + happy-path scenarios; accuracy, safety, latency metrics | EV-02 |
| **Streamlit Control Room** | Real-time approval dashboard with API health, evidence viewer | BACK-001 |

---

## Quick Start

```bash
# 1. Clone and install
git clone https://github.com/gregsilver/agentguard.git && cd agentguard
pip install -e ".[dev]"

# 2. Start services (OPA + SQLite)
docker compose up -d

# 3. Run the API server
uvicorn agentguard.api.main:app --reload

# 4. Run the full test suite
python -m pytest tests/ -q
```

---

## Test Results

```
========================= test session results ==========================
tests/test_api_workflows.py ............                      [  12%]
tests/test_t_scenarios.py ...................................  [  48%]
tests/test_financial_limits.py ..............                 [  62%]
tests/test_audit_chain.py .................                   [  79%]
tests/test_tokens.py ...............                          [  94%]
...
=================== 100 passed, 9 skipped in ~65s ====================
Coverage: 94% (src/agentguard)
```

---

## Project Structure

```
agentguard/
├── .github/
│   └── workflows/
│       └── test.yml          # CI: matrix Python 3.11 + 3.12
├── src/agentguard/
│   ├── api/
│   │   ├── dependencies.py   # JWT Bearer middleware (require_agent_token)
│   │   ├── main.py           # FastAPI app with lifespan
│   │   └── routes/
│   │       ├── health.py
│   │       ├── policies.py
│   │       └── workflows.py  # Workflow CRUD + approval gate
│   ├── auth/
│   │   └── tokens.py         # issue_token(), validate_token(), AgentToken
│   ├── core/
│   │   ├── config.py         # pydantic-settings, JWT config
│   │   └── models.py         # Domain types (WorkflowStatus, PolicyDecision …)
│   ├── dashboard/
│   │   └── app.py            # Streamlit Control Room UI
│   ├── eval/                 # agenteval benchmark
│   │   ├── fixtures/
│   │   │   └── allocation_scenarios.py
│   │   └── run_benchmark.py
│   ├── financial/
│   │   └── limits.py         # Concentration / leverage / sector checks
│   └── workflow/
│       ├── nodes.py          # 6 LangGraph nodes + audit chain
│       └── runner.py         # WorkflowRunner (launch / get_state / resume)
├── tests/
│   ├── conftest.py           # Shared fixtures incl. JWT helpers
│   ├── test_api_workflows.py
│   ├── test_t_scenarios.py   # T-001–T-032 (9 skipped, 23 implemented)
│   └── ...
├── policies/                 # Rego policy files
├── evidence/                 # Evidence packages (EV-01 … EV-09)
├── eval/                     # Benchmark runner + report output
└── docker-compose.yml
```

---

## Simulation Disclaimer

This project is a **portfolio demonstration system**. No real financial transactions are executed.
Agent identities, trade payloads, OPA policies, and approval decisions are entirely simulated.
The architecture patterns, governance controls, and audit mechanisms are production-grade; the
business domain data is synthetic.
