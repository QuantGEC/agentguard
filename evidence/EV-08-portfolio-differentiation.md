# EV-08: Portfolio Differentiation and Evidence Map

**Assessment date:** 2026-12-27
**Target roles:** Head of AI Engineering, CAIO, Director of Enterprise AI Architecture (JPMorgan, BlackRock, Citadel, BNY Mellon level)

---

## What you can honestly claim today

### Proven claims (backed by running code and tests)

| Claim | Evidence | Verifiable? |
|---|---|---|
| "I designed and built a fail-closed policy enforcement layer for AI agents using OPA/Rego" | `policy/opa_client.py`, `policies/financial/limits.rego`, test_opa_client.py | ✓ Reviewable in git |
| "I implemented a tamper-evident hash-chained audit log that maps to SEC Rule 17a-4 requirements" | `audit/chain.py`, chain.verify(), T-030 test | ✓ Reviewable in git |
| "I built deterministic Decimal financial limit checks with Hypothesis property-based tests" | `financial/limits.py`, test_financial_limits.py (500 examples) | ✓ Reviewable in git |
| "I implemented a durable human-in-the-loop approval gate using LangGraph interrupts that survives process restarts" | `workflow/runner.py`, test_replay_idempotency.py T-024 | ✓ Reviewable in git |
| "I built self-approval prevention, emergency stop, budget enforcement, and payload hash integrity" | Multiple modules, test_t_scenarios.py | ✓ Reviewable in git |
| "I wrote 99 tests covering 32 release-blocking scenarios with 94% coverage" | pytest output, test_t_scenarios.py | ✓ Reproducible |
| "I understand the difference between AI safety in models vs. AI safety in systems" | Architecture — OPA enforces policy independently of LLM | ✓ Demonstrable |

### Claims requiring qualification

| Claim | Qualification required |
|---|---|
| "Production-ready governance system" | Demo/portfolio scope only; not authorized for real trades or regulated decisions |
| "Enterprise-grade audit trail" | In-memory chain; not persisted to PostgreSQL yet (BACK-005 required) |
| "Complete identity and authorization" | JWT tokens built; not enforced as middleware yet (BACK-004 required) |
| "Evaluated AI agent" | agenteval installed but benchmark not yet run (BACK-003 required) |

---

## Interview question mapping

### "How do you govern AI agents in production financial systems?"

**What to demonstrate:** Launch a workflow → show it reaches human gate (never auto-executes) → show OPA blocking a concentration violation → show the audit chain export → explain that the LLM output cannot influence the policy decision (T-021 test).

**Differentiator:** Most candidates describe a checklist. You show running code where OPA makes the decision independently of the LLM.

---

### "How do you handle model risk for AI-driven decisions?"

**What to demonstrate:** Show the `policy_check_node` source — OPA input is built from `state["payload"]`, not `state["research_summary"]`. Show T-021 test that verifies this structurally. Explain the fail-closed pattern.

**Differentiator:** SR 11-7 model risk management requires independent validation of model outputs. AgentGuard implements this architecturally: the model's research summary is never trusted as a decision input.

---

### "Tell me about your experience with agentic AI frameworks."

**What to demonstrate:** Walk through the LangGraph StateGraph — 6 nodes, `interrupt_before`, `AsyncSqliteSaver`, `Command(resume=...)`. Show that the checkpoint survives a runner restart (T-024).

**Differentiator:** Demonstrates understanding of durable workflow patterns, not just API calls.

---

### "What's your approach to audit trails in AI systems?"

**What to demonstrate:** Show `audit/chain.py` — GENESIS_HASH, entry_hash formula, `chain.verify()`. Show T-030 test that one tampered entry breaks the chain. Connect to SEC Rule 17a-4.

**Differentiator:** Most answers describe logging. This is tamper-evident provenance.

---

### "How do you test AI safety controls?"

**What to demonstrate:** Show `test_t_scenarios.py` — 32 scenarios from the spec. Show the red-team tests (T-009 adversarial research, T-021 OPA independence, T-020 canary detection). Explain the 9 intentionally skipped scenarios and why.

**Differentiator:** Shows rigorous thinking about failure modes, not just happy-path tests.

---

## Weaknesses a CTO will identify

| Weakness | Honest response | Path to close |
|---|---|---|
| No real users or external traffic | "This is a portfolio demonstration system. The architecture is designed for production but not deployed publicly." | BACK-012 (Azure deployment) |
| No independent security review | "I've done threat modeling and built controls, but no external reviewer has challenged the implementation." | BACK-014 |
| agenteval not run | "The evaluation framework is installed and the test harness is built. I haven't run the benchmark yet." | BACK-003 (1 day) |
| No production deployment evidence | "I have Docker Compose and can demo locally. Cloud deployment is Phase 1." | BACK-012 |
| No management experience evidence | "AgentGuard demonstrates architectural judgment and engineering discipline. It doesn't demonstrate managing teams." | Honest — this is a technical project |
| SQLite for checkpointing | "SQLite is intentional for demo portability. The migration to AsyncPostgresSaver is one line." | Show ADR-005 |

---

## After-milestone claims

### After BACK-001 (dashboard) + BACK-007 (demo recording):
"I can show a live demo of an AI-driven investment workflow being governed — the AI proposes, the system checks policy, routes to human review, and the approver sees all the evidence before deciding."

### After BACK-003 (agenteval):
"I ran an independent evaluation of the research agent against 20+ labeled scenarios and can show precision/recall on the held-out set."

### After BACK-012 (Azure deployment):
"The system is deployed at a public URL with authentication. You can try it right now."

### After BACK-014 (external review):
"An independent engineer reviewed the security controls and audit trail and found no bypass path in the demonstrated scope."

---

## Realistic positioning

This project demonstrates:
1. **Deep understanding of the governance problem** — most AI engineers don't think about this
2. **System-level thinking** — not just prompting, but architecture
3. **Financial domain knowledge** — Decimal math, concentration limits, regulatory mapping
4. **Engineering discipline** — 94% coverage, fail-closed patterns, Hypothesis testing

It does not demonstrate:
1. Managing AI engineering teams
2. Production experience with real client data
3. External regulatory validation
4. Scaling to multiple agents / tenants

Position it as: *"I built this to demonstrate the architectural thinking required to safely deploy agentic AI in a regulated financial institution. I understand the governance problem at a depth that most people building AI applications don't."*
