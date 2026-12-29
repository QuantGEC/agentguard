"""AgentGuard Control Room — Human Approval Dashboard.

Streamlit-based real-time interface for compliance reviewers operating the
AgentGuard investment workflow control plane.  Provides three primary surfaces:

1. **Pending Approvals** — list of in-flight workflows awaiting human sign-off,
   with one-click approve / reject controls and violation highlights.
2. **Create Workflow** — form to submit new agent allocation requests directly
   from the dashboard (useful for testing and demo scenarios).
3. **Evidence Viewer** — render the full hash-chained audit trail for any
   workflow ID, surfacing ``chain_valid`` status as a top-level metric.

Launch::

    streamlit run src/agentguard/dashboard/app.py

Environment variables:
    AGENTGUARD_API_URL  Base URL for the AgentGuard REST API
                        (default: ``"http://localhost:8000"``).

Simulation disclaimer:
    All agent identities, trade payloads, and approval decisions shown in this
    dashboard are entirely simulated.  No real financial transactions are made.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from typing import Any

import httpx
import streamlit as st

API_BASE: str = os.getenv("AGENTGUARD_API_URL", "http://localhost:8000")
_VERSION: str = "0.1.0"

# ---------------------------------------------------------------------------
# Page configuration — must be the first Streamlit call
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="AgentGuard Control Room",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={
        "About": (
            f"AgentGuard Control Room v{_VERSION}\n\n"
            "Independent control plane for agentic AI in financial services.\n\n"
            "**Simulation**: All data is synthetic."
        )
    },
)

# ---------------------------------------------------------------------------
# Session state initialisation
# ---------------------------------------------------------------------------


def _init_session_state() -> None:
    """Initialise all required session-state keys on first load."""
    defaults: dict[str, Any] = {
        "workflow_ids": [],
        "api_online": False,
        "last_refresh": None,
        "reviewer_token": "",
        "reviewer_id": "alice-compliance",
        "last_created_id": None,
        "last_evidence": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


_init_session_state()

# ---------------------------------------------------------------------------
# API helpers
# ---------------------------------------------------------------------------


def _auth_headers() -> dict[str, str]:
    """Return Authorization headers using the current session reviewer token.

    Returns:
        Dict with ``Authorization`` key if a token is configured, otherwise
        an empty dict.
    """
    token: str = st.session_state.reviewer_token.strip()
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {}


def _api_get(path: str) -> dict[str, Any] | None:
    """Perform a GET request against the AgentGuard API.

    Args:
        path: URL path relative to ``API_BASE``, e.g. ``"/health"``.

    Returns:
        Parsed JSON response body, or ``None`` on network error.
    """
    try:
        resp = httpx.get(f"{API_BASE}{path}", headers=_auth_headers(), timeout=5.0)
        resp.raise_for_status()
        return resp.json()
    except httpx.ConnectError:
        st.session_state.api_online = False
        return None
    except httpx.HTTPStatusError as exc:
        st.error(f"API error {exc.response.status_code}: {exc.response.text}")
        return None


def _api_post(path: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    """Perform a POST request against the AgentGuard API.

    Args:
        path: URL path relative to ``API_BASE``.
        payload: JSON-serialisable request body.

    Returns:
        Parsed JSON response body, or ``None`` on network error or HTTP error.
    """
    try:
        resp = httpx.post(
            f"{API_BASE}{path}",
            json=payload,
            headers=_auth_headers(),
            timeout=10.0,
        )
        resp.raise_for_status()
        return resp.json()
    except httpx.ConnectError:
        st.session_state.api_online = False
        st.error(
            "API offline — start services with: `docker compose up -d`",
        )
        return None
    except httpx.HTTPStatusError as exc:
        st.error(f"API error {exc.response.status_code}: {exc.response.text}")
        return None


def _check_api_health() -> bool:
    """Ping the health endpoint and update ``api_online`` session state.

    Returns:
        ``True`` if the API is reachable and healthy.
    """
    try:
        resp = httpx.get(f"{API_BASE}/health", timeout=3.0)
        online = resp.status_code == 200
    except httpx.ConnectError:
        online = False
    st.session_state.api_online = online
    return online


# ---------------------------------------------------------------------------
# Simulation banner
# ---------------------------------------------------------------------------


def _render_simulation_banner() -> None:
    """Render a prominent simulation disclaimer at the top of every page."""
    st.warning(
        "⚠️ **SIMULATION** — This dashboard controls a portfolio demonstration system. "
        "All agent identities, trade payloads, and approval decisions are entirely synthetic. "
        "No real financial transactions are executed.",
        icon=None,
    )


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------


def _render_sidebar() -> None:
    """Render the persistent left-hand sidebar with controls and status."""
    with st.sidebar:
        st.markdown("## 🛡️ AgentGuard Control Room")
        st.markdown(f"*v{_VERSION} — Financial AI Governance*")
        st.divider()

        # API status
        st.subheader("API Status")
        if st.button("🔄 Refresh Status", use_container_width=True):
            _check_api_health()
            st.session_state.last_refresh = datetime.now(UTC).strftime("%H:%M:%S UTC")

        if st.session_state.api_online:
            st.success("● Online", icon=None)
        else:
            st.error("● Offline — run `docker compose up -d`", icon=None)

        if st.session_state.last_refresh:
            st.caption(f"Last checked: {st.session_state.last_refresh}")

        st.divider()

        # Authentication
        st.subheader("Authentication")
        st.session_state.reviewer_token = st.text_input(
            "Bearer Token",
            value=st.session_state.reviewer_token,
            type="password",
            help=(
                "JWT scoped to 'approve'. Generate with: "
                '`python -c "from agentguard.auth.tokens import issue_token; '
                "print(issue_token('alice-compliance', ['approve']))\"`"
            ),
            placeholder="eyJ…",
        )
        st.session_state.reviewer_id = st.text_input(
            "Reviewer ID",
            value=st.session_state.reviewer_id,
            help="Your agent/reviewer identity (must differ from the requesting agent).",
        )

        st.divider()

        # Workflow ID tracker
        st.subheader("Tracked Workflows")
        wf_count = len(st.session_state.workflow_ids)
        st.metric("Pending Review", wf_count)
        if st.session_state.workflow_ids:
            with st.expander("Show IDs", expanded=False):
                for wid in st.session_state.workflow_ids:
                    st.code(wid, language=None)
            if st.button("🗑️ Clear List", use_container_width=True):
                st.session_state.workflow_ids = []
                st.rerun()

        st.divider()

        # Emergency stop
        st.subheader("⚠️ Emergency Stop")
        st.caption("Halts all in-flight workflows. Requires compliance authorisation to reverse.")
        if st.button("🛑 Trigger Emergency Stop", type="secondary", use_container_width=True):
            result = _api_post("/emergency/stop", {"reason": "Triggered from Control Room UI"})
            if result:
                st.error(f"Emergency stop activated: {result.get('status', 'unknown')}")
            else:
                st.info("Emergency stop endpoint not reachable (services may be offline).")


# ---------------------------------------------------------------------------
# Tab: Pending Approvals
# ---------------------------------------------------------------------------


def _render_pending_approvals() -> None:
    """Render the Pending Approvals tab content."""
    st.header("Pending Workflow Approvals")

    col_add, col_refresh = st.columns([3, 1])
    with col_add:
        new_id = st.text_input(
            "Add Workflow ID to track",
            placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
            key="add_workflow_id_input",
        )
    with col_refresh:
        st.write("")  # vertical spacer
        if st.button("➕ Track", use_container_width=True):
            if new_id.strip() and new_id.strip() not in st.session_state.workflow_ids:
                st.session_state.workflow_ids.append(new_id.strip())
                st.rerun()

    if not st.session_state.workflow_ids:
        st.info(
            "No workflows tracked. Create one on the **Create Workflow** tab, "
            "or enter a workflow ID above.",
        )
        return

    for wid in list(st.session_state.workflow_ids):
        with st.spinner(f"Loading {wid[:8]}…"):
            state = _api_get(f"/workflows/{wid}")

        if state is None:
            st.error(f"Could not load workflow {wid} — API may be offline.")
            continue

        status = state.get("status", "unknown")
        agent_id = state.get("agent_id", "—")
        violations = state.get("policy_violations", []) + state.get("financial_violations", [])
        human_approved = state.get("human_approved")

        with st.expander(
            f"🔖 {wid[:16]}…  |  Agent: {agent_id}  |  Status: **{status}**",
            expanded=(status in ("RUNNING", "AWAITING_APPROVAL")),
        ):
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Status", status)
            c2.metric("Agent ID", agent_id)
            c3.metric("Policy Decision", state.get("policy_decision") or "—")
            c4.metric(
                "Human Approved",
                "✅ Yes"
                if human_approved is True
                else ("❌ No" if human_approved is False else "⏳ Pending"),
            )

            if violations:
                st.error("**Policy / Risk Violations Detected:**")
                for v in violations:
                    st.markdown(f"- 🚫 {v}")
            else:
                st.success("No violations detected.")

            audit_len = state.get("audit_chain_length", 0)
            st.caption(
                f"Audit chain: {audit_len} entries | Chain tip: {state.get('audit_chain_tip', '—')}"
            )

            if status in ("RUNNING", "AWAITING_APPROVAL"):
                st.markdown("---")
                reason = st.text_input(
                    "Approval / Rejection Reason",
                    key=f"reason_{wid}",
                    placeholder="e.g. Within risk limits, proceeding.",
                )
                btn_col1, btn_col2, btn_col3 = st.columns([1, 1, 2])
                approve_clicked = btn_col1.button(
                    "✅ Approve", key=f"approve_{wid}", type="primary", use_container_width=True
                )
                reject_clicked = btn_col2.button(
                    "❌ Reject", key=f"reject_{wid}", use_container_width=True
                )

                if approve_clicked or reject_clicked:
                    approval_payload = {
                        "approved": approve_clicked,
                        "reviewer_id": st.session_state.reviewer_id,
                        "reason": reason
                        or (
                            "Approved via Control Room"
                            if approve_clicked
                            else "Rejected via Control Room"
                        ),
                    }
                    with st.spinner("Submitting decision…"):
                        result = _api_post(f"/workflows/{wid}/approve", approval_payload)
                    if result:
                        verb = "approved" if approve_clicked else "rejected"
                        st.success(f"Workflow {verb}. New status: {result.get('status')}")
                        st.session_state.workflow_ids.remove(wid)
                        st.rerun()
            else:
                st.info(f"Workflow is in terminal state: **{status}**.")


# ---------------------------------------------------------------------------
# Tab: Create Workflow
# ---------------------------------------------------------------------------


def _render_create_workflow() -> None:
    """Render the Create Workflow tab content."""
    st.header("Create New Allocation Workflow")
    st.caption(
        "Submit a new investment allocation request directly through the API. "
        "The workflow will pass through the full 6-node governance pipeline."
    )

    with st.form("create_workflow_form", clear_on_submit=False):
        st.subheader("Agent Identity")
        agent_id = st.text_input(
            "Agent ID",
            value="research-agent-1",
            help="The unique identifier of the submitting AI agent.",
        )
        action = st.selectbox(
            "Action",
            options=["allocate", "rebalance", "hedge", "liquidate"],
            help="The action the agent wishes to perform.",
        )

        st.divider()
        st.subheader("Trade Payload")

        col1, col2 = st.columns(2)
        with col1:
            symbol = st.text_input("Symbol", value="AAPL")
            quantity = st.number_input("Quantity (shares)", min_value=1, value=100, step=1)
            price = st.number_input(
                "Price (USD)", min_value=0.01, value=175.00, step=0.01, format="%.2f"
            )
        with col2:
            portfolio_nav = st.number_input(
                "Portfolio NAV (USD)",
                min_value=1_000.0,
                value=1_000_000.0,
                step=10_000.0,
                format="%.0f",
            )
            concentration_pct = st.number_input(
                "Concentration (%)",
                min_value=0.0,
                max_value=100.0,
                value=1.5,
                step=0.1,
                format="%.1f",
            )
            sector_exposure_pct = st.number_input(
                "Sector Exposure (%)",
                min_value=0.0,
                max_value=100.0,
                value=5.0,
                step=0.1,
                format="%.1f",
            )
        leverage = st.slider(
            "Leverage (×)",
            min_value=1.0,
            max_value=5.0,
            value=1.0,
            step=0.1,
        )

        submitted = st.form_submit_button(
            "🚀 Launch Workflow", type="primary", use_container_width=True
        )

    if submitted:
        payload: dict[str, Any] = {
            "agent_id": agent_id,
            "action": action,
            "payload": {
                "symbol": symbol,
                "quantity": quantity,
                "price": price,
                "portfolio_nav": portfolio_nav,
                "concentration_pct": concentration_pct,
                "sector_exposure_pct": sector_exposure_pct,
                "leverage": leverage,
            },
        }

        with st.spinner("Launching workflow…"):
            result = _api_post("/workflows/", payload)

        if result:
            workflow_id = result.get("workflow_id", "")
            st.success(f"Workflow launched successfully! ID: `{workflow_id}`")
            st.session_state.last_created_id = workflow_id
            if workflow_id and workflow_id not in st.session_state.workflow_ids:
                st.session_state.workflow_ids.append(workflow_id)

            st.subheader("API Response")
            st.json(result)
        else:
            st.error(
                "Failed to create workflow. Ensure the API is running and your Bearer "
                "token is valid and scoped to the requested action."
            )


# ---------------------------------------------------------------------------
# Tab: Evidence Viewer
# ---------------------------------------------------------------------------


def _render_evidence_viewer() -> None:
    """Render the Evidence Viewer tab content."""
    st.header("Audit Trail Evidence Viewer")
    st.caption(
        "Retrieve and verify the hash-chained audit trail for any completed workflow. "
        "A valid chain proves that no audit entry has been tampered with post-creation."
    )

    default_id = st.session_state.last_created_id or ""
    wid_input = st.text_input(
        "Workflow ID",
        value=default_id,
        placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
        help="Paste a workflow ID to retrieve its full audit chain.",
    )

    fetch_col, _ = st.columns([1, 3])
    if fetch_col.button("🔍 Fetch Evidence", type="primary", use_container_width=True):
        if not wid_input.strip():
            st.warning("Please enter a workflow ID.")
        else:
            with st.spinner("Fetching audit chain…"):
                evidence = _api_get(f"/workflows/{wid_input.strip()}/evidence")
            if evidence:
                st.session_state.last_evidence = evidence
            else:
                st.error("No evidence found for this workflow ID.")

    evidence: dict[str, Any] | None = st.session_state.last_evidence
    if evidence is None:
        st.info("Enter a workflow ID and click **Fetch Evidence** to view the audit trail.")
        return

    # Summary metrics
    chain_valid: bool = evidence.get("chain_valid", False)
    entries: list[dict[str, Any]] = evidence.get("entries", [])

    m1, m2, m3 = st.columns(3)
    m1.metric(
        "Chain Integrity",
        "✅ VALID" if chain_valid else "❌ TAMPERED",
        delta=None,
        help="SHA-256 hash chain verification result.",
    )
    m2.metric("Audit Entries", len(entries))
    m3.metric("Workflow ID", evidence.get("workflow_id", "—")[:16] + "…")

    if not chain_valid:
        st.error(
            "⚠️ **Chain integrity failure detected.** "
            "One or more audit entries may have been tampered with. "
            "Escalate to the security team immediately."
        )

    # Audit chain table
    if entries:
        st.subheader("Audit Chain Entries")

        import pandas as pd  # noqa: PLC0415 — optional dep, only needed here

        rows = []
        for i, entry in enumerate(entries):
            rows.append(
                {
                    "Seq": i + 1,
                    "Event": entry.get("event_type", entry.get("event", "—")),
                    "Agent": entry.get("agent_id", "—"),
                    "Timestamp": entry.get("timestamp", "—"),
                    "Hash (prefix)": str(entry.get("hash", "—"))[:16] + "…",
                    "Prev Hash (prefix)": str(entry.get("prev_hash", "—"))[:16] + "…"
                    if entry.get("prev_hash")
                    else "genesis",
                }
            )

        df = pd.DataFrame(rows)
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("No audit entries found in the chain.")

    # Raw JSON expander
    with st.expander("Raw JSON evidence package", expanded=False):
        st.code(json.dumps(evidence, indent=2), language="json")


# ---------------------------------------------------------------------------
# Main layout
# ---------------------------------------------------------------------------


def main() -> None:
    """Entry point: render the full Control Room layout."""
    _render_simulation_banner()
    _render_sidebar()

    # Auto-check API health on first load
    if st.session_state.last_refresh is None:
        _check_api_health()
        st.session_state.last_refresh = datetime.now(UTC).strftime("%H:%M:%S UTC")

    pending_tab, create_tab, evidence_tab = st.tabs(
        ["📋 Pending Approvals", "➕ Create Workflow", "🔗 Evidence Viewer"]
    )

    with pending_tab:
        _render_pending_approvals()

    with create_tab:
        _render_create_workflow()

    with evidence_tab:
        _render_evidence_viewer()


main()
