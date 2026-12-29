# ADR-006: Simulation Boundary — Broker Execution and External Data Feeds

**Status:** Accepted

**Date:** 2026-12-29

---

## Context

- AgentGuard is designed as a governance control plane that intercepts agent actions *before* execution
- The final `execute` node in the LangGraph pipeline represents the action being performed; in a production system this would call a live broker API
- Real financial data feeds (live prices, actual NAV, real counterparty systems) require broker API agreements, production infrastructure, and regulatory clearance outside the scope of a portfolio demonstration
- The governance architecture must be independently verifiable without depending on live market infrastructure

---

## Decision

The `audit_close` node simulates execution by updating workflow status to COMPLETED — no live broker call, no external data feed, no real financial impact.

The architecture is deliberately structured so that a production deployment would:
1. Replace only the `execute` / `audit_close` nodes with a real broker adapter
2. Leave all governance controls unchanged — OPA check, financial risk limits, hash-chain audit, human approval gate, emergency stop, budget tracker

This separation means the governance layer can be audited, tested, and demonstrated without broker agreements.

---

## Consequences

**Positive:**
- Governance controls are independently verifiable without market access or regulatory clearance
- Architecture is decoupled from any specific broker or data vendor
- Reviewers can audit OPA policies, audit chain, and human gate logic without side-effects

**Negative:**
- Cannot demonstrate live P&L impact, real execution slippage, or actual order management
- Financial values (NAV, prices, concentration %) are provided in the agent payload — no external validation

---

## Limitations explicitly documented

- Single-currency (USD only); no FX conversion
- No derivatives, options, or structured products
- Synchronous price snapshot; no tick-by-tick streaming
- Single-tenant; no cross-portfolio aggregation
- No order management system integration

---

## Mitigation

A production deployment path is documented. The control plane is designed so that swapping the execute node for a live broker adapter requires zero changes to the governance layer.
