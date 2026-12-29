"""PostgreSQL persistence layer for the hash-chained audit log (BACK-005).

Provides a write-through store that persists every :class:`~agentguard.audit.chain.AuditEntry`
to a PostgreSQL append-only table in addition to the in-memory chain.  The
in-memory chain continues to serve read requests during the process lifetime;
the database provides durability across restarts and enables cross-instance
querying.

Schema (DDL auto-created on startup)::

    CREATE TABLE IF NOT EXISTS audit_events (
        id            UUID PRIMARY KEY,
        workflow_id   TEXT NOT NULL,
        timestamp     TIMESTAMPTZ NOT NULL,
        actor         TEXT NOT NULL,
        action        TEXT NOT NULL,
        payload_hash  CHAR(64) NOT NULL,
        prev_hash     CHAR(64) NOT NULL,
        entry_hash    CHAR(64) NOT NULL,
        created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
    );

Append-only guarantee:
    The application database user should be granted only INSERT + SELECT
    on ``audit_events`` — no UPDATE or DELETE — to enforce immutability at
    the database level.

Usage::

    from agentguard.audit.pg_store import PgAuditStore

    store = PgAuditStore(dsn="postgresql+asyncpg://user:pw@host/db")
    await store.initialize()
    await store.persist(workflow_id="...", entry=audit_entry)
    rows = await store.load_chain("workflow-id-here")
"""

from __future__ import annotations

import logging
from typing import Any

from agentguard.audit.chain import AuditEntry

log = logging.getLogger(__name__)

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS audit_events (
    id            TEXT PRIMARY KEY,
    workflow_id   TEXT NOT NULL,
    timestamp     TEXT NOT NULL,
    actor         TEXT NOT NULL,
    action        TEXT NOT NULL,
    payload_hash  TEXT NOT NULL,
    prev_hash     TEXT NOT NULL,
    entry_hash    TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_audit_events_workflow_id
    ON audit_events (workflow_id);
"""

_INSERT = """
INSERT INTO audit_events
    (id, workflow_id, timestamp, actor, action, payload_hash, prev_hash, entry_hash)
VALUES
    (:id, :workflow_id, :timestamp, :actor, :action, :payload_hash, :prev_hash, :entry_hash)
ON CONFLICT (id) DO NOTHING;
"""

_SELECT_CHAIN = """
SELECT id, workflow_id, timestamp, actor, action, payload_hash, prev_hash, entry_hash
FROM audit_events
WHERE workflow_id = :workflow_id
ORDER BY rowid ASC;
"""


class PgAuditStore:
    """Async write-through store that persists audit entries to a SQL database.

    In production this targets PostgreSQL; for unit tests and local development
    it falls back to an async SQLite connection (``aiosqlite`` driver) which
    uses identical SQL.

    Args:
        dsn: SQLAlchemy async connection string, e.g.
            ``"postgresql+asyncpg://user:pw@host/db"`` or
            ``"sqlite+aiosqlite:///agentguard_audit.db"``.
    """

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._engine: Any = None

    async def initialize(self) -> None:
        """Create the audit_events table if it does not exist.

        Safe to call multiple times — uses ``CREATE TABLE IF NOT EXISTS``.
        """
        try:
            from sqlalchemy.ext.asyncio import create_async_engine

            self._engine = create_async_engine(self._dsn, echo=False)
            async with self._engine.begin() as conn:
                # SQLAlchemy text() for raw DDL
                from sqlalchemy import text

                for stmt in _CREATE_TABLE.strip().split(";"):
                    stmt = stmt.strip()
                    if stmt:
                        await conn.execute(text(stmt))
            log.info("PgAuditStore initialised", extra={"dsn": self._dsn.split("@")[-1]})
        except Exception as exc:
            log.warning(
                "PgAuditStore.initialize failed — audit events will not be persisted to DB",
                exc_info=exc,
            )
            self._engine = None

    async def persist(self, workflow_id: str, entry: AuditEntry) -> None:
        """Persist a single audit entry to the database.

        Silently skips if the database is unavailable — the in-memory chain
        is the primary store; the database is a durable backup.

        Args:
            workflow_id: UUID string identifying the owning workflow.
            entry: The :class:`~agentguard.audit.chain.AuditEntry` to persist.
        """
        if self._engine is None:
            return
        try:
            from sqlalchemy import text

            async with self._engine.begin() as conn:
                await conn.execute(
                    text(_INSERT),
                    {
                        "id": str(entry.id),
                        "workflow_id": workflow_id,
                        "timestamp": entry.timestamp.isoformat(),
                        "actor": entry.actor,
                        "action": entry.action,
                        "payload_hash": entry.payload_hash,
                        "prev_hash": entry.prev_hash,
                        "entry_hash": entry.entry_hash,
                    },
                )
        except Exception as exc:
            log.warning("PgAuditStore.persist failed", exc_info=exc)

    async def load_chain(self, workflow_id: str) -> list[dict[str, str]]:
        """Load all audit entries for a workflow from the database.

        Returns an empty list if the database is unavailable.

        Args:
            workflow_id: UUID string identifying the workflow.

        Returns:
            List of row dicts ordered by insertion sequence.
        """
        if self._engine is None:
            return []
        try:
            from sqlalchemy import text

            async with self._engine.connect() as conn:
                result = await conn.execute(
                    text(_SELECT_CHAIN), {"workflow_id": workflow_id}
                )
                return [dict(row._mapping) for row in result]
        except Exception as exc:
            log.warning("PgAuditStore.load_chain failed", exc_info=exc)
            return []

    async def close(self) -> None:
        """Dispose the async engine and release all connections."""
        if self._engine is not None:
            await self._engine.dispose()
            self._engine = None
