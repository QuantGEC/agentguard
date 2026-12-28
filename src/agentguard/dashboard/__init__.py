"""AgentGuard Control Room — Streamlit-based human approval dashboard.

Provides a real-time web interface for compliance reviewers to:

* Monitor pending investment workflow approvals.
* Create and submit new allocation workflows.
* Inspect the hash-chained audit trail for any completed workflow.
* Trigger the emergency stop circuit-breaker.

Launch::

    streamlit run src/agentguard/dashboard/app.py

Environment variables:
    AGENTGUARD_API_URL  Base URL for the AgentGuard REST API
                        (default: ``"http://localhost:8000"``).
"""
