"""Create audit_events table.

Revision ID: 0001
Revises: (initial migration)
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op

# revision identifiers, used by Alembic
revision: str = "0001"
down_revision: str | None = None
branch_labels: str | tuple[str, ...] | None = None
depends_on: str | tuple[str, ...] | None = None


def upgrade() -> None:
    """Create the append-only audit_events table.

    Design decisions:
    - ``id`` is a UUID stored as TEXT (portable across PostgreSQL and SQLite).
    - ``workflow_id`` is indexed for efficient chain reconstruction queries.
    - No UPDATE or DELETE privileges should be granted to the application
      user — immutability is enforced at the database permission level.
    - ``created_at`` defaults to the current UTC timestamp so the database
      records its own wall-clock time independently of the application.
    """
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_events (
            id            TEXT PRIMARY KEY,
            workflow_id   TEXT NOT NULL,
            timestamp     TEXT NOT NULL,
            actor         TEXT NOT NULL,
            action        TEXT NOT NULL,
            payload_hash  TEXT NOT NULL,
            prev_hash     TEXT NOT NULL,
            entry_hash    TEXT NOT NULL,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_audit_events_workflow_id
            ON audit_events (workflow_id)
        """
    )


def downgrade() -> None:
    """Drop the audit_events table (use with extreme caution — data loss)."""
    op.execute("DROP INDEX IF EXISTS idx_audit_events_workflow_id")
    op.execute("DROP TABLE IF EXISTS audit_events")
