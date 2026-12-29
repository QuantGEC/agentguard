# AgentGuard Demo Recording Guide

**Target length:** 10 minutes
**Tool:** Loom, YouTube unlisted, or local screen recording
**Audience:** CTOs, Head of AI Engineering, compliance officers

---

## Pre-recording setup (5 minutes before you hit record)

1. Start backing services (OPA + SQLite):
   ```bash
   docker compose up -d
   ```

2. Start the AgentGuard API server:
   ```bash
   uvicorn agentguard.api.main:app --reload
   ```

3. Start the Streamlit Control Room (new terminal):
   ```bash
   streamlit run src/agentguard/dashboard/app.py
   ```

4. Verify all services are healthy:
   ```bash
   curl http://localhost:8000/health
   curl http://localhost:8181/health
   ```
   Both should return JSON with status OK.

5. Reset any prior demo state if needed:
   ```bash
   # Optional: wipe SQLite checkpoint DB for a clean slate
   rm -f agentguard_demo.db
   # Then restart uvicorn
   ```

---

## Recording checklist

- [ ] Terminal font size at 18pt or larger (viewers on small screens)
- [ ] Browser zoom at 125% for the Streamlit dashboard
- [ ] Two windows visible: terminal (left) + Streamlit (right), or switch between them clearly
- [ ] Close Slack, email, and notification banners
- [ ] Have `scripts/demo.py` and `scripts/demo_rebalance.py` ready to run
- [ ] Keep the Evidence Viewer tab open in Streamlit before you need it

---

## Script: 10-minute walkthrough

### Intro (0:00–0:30)

Say:
> "AgentGuard is an independent control plane for agentic AI operating in financial services. It sits between any AI agent and execution — intercepting every action, running OPA policy checks, enforcing financial risk limits, requiring human approval for high-risk decisions, and recording a tamper-evident audit trail. Everything you're about to see is a simulation — no real trades, no live broker. The governance architecture is what's being demonstrated."

Point to the architecture diagram in the README or draw it verbally: agent → AgentGuard API → OPA → human gate → audit chain.

---

### Scenario 1 — Policy violation blocked (0:30–2:30)

Switch to terminal. Run:
```bash
python scripts/demo.py
```

As the demo runs, narrate Demo 2 (policy violation):
> "Here AgentGuard receives a request to allocate 20% of a portfolio to NVDA — above the 15% concentration limit. Watch: OPA evaluates the Rego policy, returns DENY, and the workflow is rejected immediately. No human reviewer is ever asked. The agent cannot approve its own trade, and in this case there's nothing to approve — the policy says no."

Point out:
- `financial_passed=False`
- Violation message printed
- Status: REJECTED (never reached human gate)
- `human_approved=False` — never prompted

---

### Scenario 2 — Human approval gate (2:30–5:00)

Narrate Demo 1 (happy path):
> "Now a legitimate rebalance — MSFT, 100 shares, 3% concentration — well within limits. OPA says ALLOW. The workflow reaches the human gate and pauses. It is durably checkpointed — a process restart would not lose this state."

Switch to the Streamlit Control Room:
> "This is the approval dashboard. You can see the pending workflow. I'll approve it now."

Click Approve in the dashboard. Show the status change to COMPLETED.

> "The reviewer identity is captured in the audit chain. Self-approval is blocked at two layers — the request body and the JWT identity. If the same agent tried to approve its own workflow, it would receive a 403."

---

### Scenario 3 — Audit chain evidence (5:00–7:00)

Switch to the Evidence Viewer tab in Streamlit (or run the terminal command):
```bash
curl http://localhost:8000/workflows/{workflow_id}/evidence | python -m json.tool
```

Narrate:
> "Every action in the workflow is recorded in a SHA-256 hash chain. Each entry includes the previous entry's hash — so if anyone modifies a past entry, the chain verify fails. This is the same pattern that makes blockchain tamper-evident, applied to a sequential audit log."

Show:
- `chain_valid: true`
- Entry count (typically 7 per completed workflow)
- Hash values scrolling — intake, OPA check, financial check, human gate, approval decision, audit close

> "This is what 'architected to support SEC 17a-4' means — append-only, cryptographically linked, exportable as a JSON evidence package. We haven't submitted this to regulators; we're being transparent that the patterns are aligned."

---

### Scenario 4 — Emergency stop (7:00–8:30)

In the Streamlit sidebar, click "Engage Emergency Stop":
> "The emergency stop is a circuit breaker. Any in-flight workflow is halted. New workflows are blocked immediately. It's reversible by a compliance officer — not by the agent that triggered the stop."

In terminal, try to launch a new workflow and show it blocked:
```bash
python scripts/demo_rebalance.py
```

> "Notice this is a completely different agent type — rebalance-agent-1 — running a rebalance action. Same six-node pipeline. Same OPA check. Same human gate. The control plane is agent-agnostic."

---

### Closing (8:30–10:00)

Switch to the README or maturity scorecard:
> "AgentGuard scores 68.6 out of 100 on a self-assessed maturity scorecard — deliberately conservative. We score only what has executed test evidence. With Phase 1 complete — CI pipeline, Streamlit dashboard, agenteval benchmark, JWT middleware — the projected score is 80 to 84."

Be explicit about gaps:
> "What's not here: no live broker, no real data feeds, no cloud deployment yet, no external peer review. These are documented in EV-10. The governance controls are production-grade; the deployment maturity is demo-grade. That's the honest position."

End with the job framing:
> "If you're building AI agents for financial services and you need a governance layer you can actually audit — OPA policies you can read, an audit chain you can verify, approval workflows that survive process restarts — this is the architecture I'd put in front of your compliance team."

---

## Tips for a good recording

- **Don't rush the hash chain display** — let viewers read the entry hashes; that's the substance
- **Always show the SIMULATION disclaimer** — it's in the demo output; point to it explicitly to demonstrate honesty
- **If a service is down**, the demo handles it gracefully with an offline fallback — show this as a feature ("fail-closed means governance never silently passes")
- **Keep the font large** — demo recordings get watched in small windows on second monitors
- **One scenario per cut** — if you're editing, cut between scenarios rather than showing the full terminal scroll
- **Name the agent IDs out loud** — "pm-agent-demo", "rebalance-agent-1", "alice-compliance" — these make the identity model concrete to non-technical viewers
