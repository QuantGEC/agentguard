"""Tests for the PostgreSQL audit persistence layer (BACK-005).

Uses an in-memory SQLite (aiosqlite) connection to test the PgAuditStore
without requiring a live PostgreSQL instance.  The store uses identical SQL
for both backends, so SQLite tests provide full coverage of the persistence
logic.
"""

from __future__ import annotations

import pytest

from agentguard.audit.chain import AuditChain
from agentguard.audit.pg_store import PgAuditStore

_SQLITE_DSN = "sqlite+aiosqlite://"  # in-memory, no file


@pytest.fixture
async def store() -> PgAuditStore:
    """Return an initialised in-memory PgAuditStore."""
    s = PgAuditStore(dsn=_SQLITE_DSN)
    await s.initialize()
    return s


# ---------------------------------------------------------------------------
# Initialisation
# ---------------------------------------------------------------------------


async def test_initialize_creates_table(store: PgAuditStore) -> None:
    """initialize() creates the audit_events table without raising."""
    # Already called in fixture; calling again must be idempotent
    await store.initialize()


async def test_initialize_is_idempotent(store: PgAuditStore) -> None:
    """Calling initialize() twice does not raise or duplicate the table."""
    await store.initialize()  # second call
    # If no exception, idempotency is confirmed


# ---------------------------------------------------------------------------
# Persist
# ---------------------------------------------------------------------------


async def test_persist_single_entry(store: PgAuditStore) -> None:
    """persist() stores an audit entry retrievable by load_chain()."""
    chain = AuditChain()
    entry = chain.append(actor="agent-1", action="intake", payload={"action": "allocate"})

    await store.persist(workflow_id="wf-001", entry=entry)

    rows = await store.load_chain("wf-001")
    assert len(rows) == 1
    assert rows[0]["entry_hash"] == entry.entry_hash
    assert rows[0]["actor"] == "agent-1"
    assert rows[0]["action"] == "intake"


async def test_persist_multiple_entries_preserves_order(store: PgAuditStore) -> None:
    """Multiple persisted entries are returned in insertion order."""
    chain = AuditChain()
    entries = [
        chain.append(actor="agent-1", action="intake", payload={}),
        chain.append(actor="agentguard.opa", action="policy_check", payload={}),
        chain.append(actor="agentguard", action="audit_close", payload={}),
    ]

    for entry in entries:
        await store.persist(workflow_id="wf-002", entry=entry)

    rows = await store.load_chain("wf-002")
    assert len(rows) == 3
    for i, (row, entry) in enumerate(zip(rows, entries, strict=False)):
        assert row["entry_hash"] == entry.entry_hash, f"Entry {i} hash mismatch"


async def test_persist_idempotent_on_conflict(store: PgAuditStore) -> None:
    """Persisting the same entry twice does not raise or duplicate the row."""
    chain = AuditChain()
    entry = chain.append(actor="agent-1", action="intake", payload={})

    await store.persist(workflow_id="wf-003", entry=entry)
    await store.persist(workflow_id="wf-003", entry=entry)  # duplicate

    rows = await store.load_chain("wf-003")
    assert len(rows) == 1  # ON CONFLICT DO NOTHING


# ---------------------------------------------------------------------------
# load_chain isolation
# ---------------------------------------------------------------------------


async def test_load_chain_isolates_by_workflow_id(store: PgAuditStore) -> None:
    """load_chain() returns only entries for the requested workflow_id."""
    chain_a = AuditChain()
    chain_b = AuditChain()

    entry_a = chain_a.append(actor="agent-a", action="intake", payload={})
    entry_b = chain_b.append(actor="agent-b", action="intake", payload={})

    await store.persist(workflow_id="wf-a", entry=entry_a)
    await store.persist(workflow_id="wf-b", entry=entry_b)

    rows_a = await store.load_chain("wf-a")
    rows_b = await store.load_chain("wf-b")

    assert len(rows_a) == 1
    assert len(rows_b) == 1
    assert rows_a[0]["actor"] == "agent-a"
    assert rows_b[0]["actor"] == "agent-b"


async def test_load_chain_returns_empty_for_unknown_workflow(store: PgAuditStore) -> None:
    """load_chain() returns an empty list for a workflow_id with no entries."""
    rows = await store.load_chain("does-not-exist")
    assert rows == []


# ---------------------------------------------------------------------------
# Hash chain integrity preserved through persistence
# ---------------------------------------------------------------------------


async def test_hash_chain_round_trips_through_db(store: PgAuditStore) -> None:
    """entry_hash and prev_hash survive a round-trip through the database unchanged."""
    chain = AuditChain()
    e1 = chain.append(actor="agent-1", action="intake", payload={"action": "allocate"})
    e2 = chain.append(actor="agentguard.opa", action="policy_check", payload={"decision": "ALLOW"})

    await store.persist("wf-rt", e1)
    await store.persist("wf-rt", e2)

    rows = await store.load_chain("wf-rt")
    assert rows[0]["entry_hash"] == e1.entry_hash
    assert rows[1]["prev_hash"] == e1.entry_hash  # chain link preserved
    assert rows[1]["entry_hash"] == e2.entry_hash


# ---------------------------------------------------------------------------
# Graceful degradation
# ---------------------------------------------------------------------------


async def test_persist_silently_skips_when_engine_none() -> None:
    """persist() does not raise when the engine is None (DB unavailable)."""
    store = PgAuditStore(dsn="sqlite+aiosqlite://")
    # Do NOT call initialize() — engine remains None
    chain = AuditChain()
    entry = chain.append(actor="agent-1", action="intake", payload={})
    await store.persist(workflow_id="wf-fail", entry=entry)  # must not raise


async def test_load_chain_returns_empty_when_engine_none() -> None:
    """load_chain() returns [] when the engine is None (DB unavailable)."""
    store = PgAuditStore(dsn="sqlite+aiosqlite://")
    rows = await store.load_chain("wf-fail")
    assert rows == []


async def test_close_is_safe_when_engine_none() -> None:
    """close() does not raise when called before initialize()."""
    store = PgAuditStore(dsn="sqlite+aiosqlite://")
    await store.close()  # must not raise
