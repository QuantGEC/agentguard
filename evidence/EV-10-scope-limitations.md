# EV-10: Scope Limitations and Known Gaps

**Date:** 2026-12-29
**Standard:** AgentGuard Master Specification v1.0
**Purpose:** Transparent documentation of what AgentGuard v0.1 covers and what it does not.
**Audience:** Technical reviewers, hiring managers, compliance assessors.

---

## What is implemented

- OPA/Rego policy enforcement — fail-closed; every workflow action evaluated before execution
- Hash-chained audit log — SHA-256 chain; tamper-evident; exportable as JSON evidence package
- JWT agent authentication — per-agent scoped tokens; self-approval prevention; TTL enforcement
- Human-in-the-loop approval gate — LangGraph interrupt; dual-layer self-approval block
- Emergency stop circuit breaker — thread-safe; halts all in-flight workflows
- Per-agent budget tracker — cumulative spend enforcement
- Payload hash integrity — SHA-256 of canonicalized JSON at intake
- Canary token detection — regex redaction of secrets in payloads
- LangGraph 6-node orchestration — durable SQLite checkpointing; idempotency guard
- agenteval benchmark — 25 adversarial and happy-path scenarios; 100% safety score
- Streamlit Control Room — real-time approval dashboard with evidence viewer
- GitHub Actions CI — Python 3.11 + 3.12 matrix; 94% coverage gate

---

## Explicit scope limitations

- **No live broker execution** — the execute node simulates completion; no real trades
- **No external data feeds** — financial values (price, NAV, concentration) provided in payload; not fetched from market data
- **Single-currency USD only** — no FX conversion, no multi-currency portfolios
- **No derivatives or structured products** — equities and ETFs only in demo scenarios
- **Single-tenant** — one portfolio, one agent namespace; no cross-tenant isolation
- **No order management system (OMS)** — no connectivity to FIX, SWIFT, or proprietary OMS
- **SQLite in demo mode** — in-memory between process restarts unless PostgreSQL is configured
- **No TLS in local dev** — HTTPS handled at reverse proxy layer in production deployment
- **No cloud deployment yet** — Docker Compose local only; Railway/Render deployment pending

---

## What "architected to support" means for regulatory compliance

The hash-chain audit log is **designed to satisfy** SEC Rule 17a-4(f) immutability requirements:
- Append-only structure; no UPDATE or DELETE operations
- SHA-256 chain integrity; any modification detectable via chain.verify()
- Exportable JSON evidence package

However: this design has **not been reviewed by legal counsel**, submitted to regulators, or deployed in a regulated environment. "Architected to support" means the technical patterns are aligned with the requirement — not that compliance has been certified.

The same framing applies to MiFID II Article 25 (pre-trade risk checks → OPA policy gate) and FINRA Rule 4511 (records preservation → audit chain export).

---

## Test coverage gaps

9 of 32 T-scenarios are deferred:
- T-013/016: Multi-tenant isolation — infrastructure not built
- T-017: Live data feed validation — no external data feed
- T-023: Cross-agent budget aggregation — single-tenant only
- T-025: OMS connectivity — no OMS integration
- T-027: Real-time position reconciliation — no position service
- T-029/031/032: Order simulation, FIX protocol, market impact — out of scope

agenteval benchmark uses a deterministic rule-based simulation (not a live LLM). The benchmark demonstrates governance controls and safety blocking; AI reliability metrics require a live LLM run (pending API key authorization, estimated cost < $0.10).

---

## Maturity scorecard context

The 68.6/100 maturity score (evidence/maturity-scorecard.md) is a self-assessed lower bound. Key gaps:

| Gap | Impact | Path to close |
|---|---|---|
| No cloud deployment | D7, D8 score ceiling | Railway/Render free tier (1 day) |
| Deterministic agenteval | D5 ceiling | Real LLM run (~$0.10, authorized separately) |
| No external peer review | D10 ceiling | Peer engineer walkthrough |
| SQLite only in demo | D6 | PostgreSQL migration (BACK-005) |

None of these gaps undermine the governance architecture. They represent deployment maturity and external validation, not correctness of the controls.
