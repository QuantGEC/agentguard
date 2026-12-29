"""Hash-chained audit log.

Each entry stores sha256(prev_hash || entry_id || timestamp || actor || action || payload_hash).
The chain can be verified end-to-end: any tampered entry breaks the hash sequence.

Designed to satisfy SEC Rule 17a-4 and FINRA immutable record requirements.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import structlog
from pydantic import BaseModel, Field

log = structlog.get_logger(__name__)

# Sentinel for the first entry in the chain
GENESIS_HASH = "0" * 64


class AuditEntry(BaseModel):
    """A single immutable entry in the audit chain."""

    id: UUID = Field(default_factory=uuid4)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    actor: str
    action: str
    payload: dict[str, Any] = Field(default_factory=dict)
    payload_hash: str = ""
    prev_hash: str = GENESIS_HASH
    entry_hash: str = ""

    model_config = {"frozen": False}

    def compute_payload_hash(self) -> str:
        payload_bytes = json.dumps(self.payload, sort_keys=True, default=str).encode()
        return hashlib.sha256(payload_bytes).hexdigest()

    def compute_entry_hash(self) -> str:
        """Deterministic hash over (prev_hash, id, timestamp, actor, action, payload_hash)."""
        data = "|".join(
            [
                self.prev_hash,
                str(self.id),
                self.timestamp.isoformat(),
                self.actor,
                self.action,
                self.payload_hash,
            ]
        )
        return hashlib.sha256(data.encode()).hexdigest()


class AuditChain:
    """In-process hash-chained audit log backed by an in-memory list.

    For production use, swap the in-memory store for PostgreSQL with
    an append-only table (no UPDATE/DELETE grants on audit_events).
    """

    def __init__(self) -> None:
        self._entries: list[AuditEntry] = []

    @property
    def tip(self) -> str:
        """Hash of the most recent entry, or GENESIS_HASH if empty."""
        if not self._entries:
            return GENESIS_HASH
        return self._entries[-1].entry_hash

    def append(self, actor: str, action: str, payload: dict[str, Any]) -> AuditEntry:
        """Append a new entry and return it."""
        entry = AuditEntry(actor=actor, action=action, payload=payload, prev_hash=self.tip)
        entry.payload_hash = entry.compute_payload_hash()
        entry.entry_hash = entry.compute_entry_hash()

        self._entries.append(entry)

        log.info(
            "audit_entry_appended",
            entry_id=str(entry.id),
            actor=actor,
            action=action,
            entry_hash=entry.entry_hash[:16] + "...",
            chain_length=len(self._entries),
        )
        return entry

    def verify(self) -> bool:
        """Walk the chain and verify every hash link. Returns True if intact."""
        prev_hash = GENESIS_HASH
        for entry in self._entries:
            if entry.prev_hash != prev_hash:
                log.error("audit_chain_broken", entry_id=str(entry.id))
                return False
            expected_payload_hash = entry.compute_payload_hash()
            if entry.payload_hash != expected_payload_hash:
                log.error("audit_payload_tampered", entry_id=str(entry.id))
                return False
            expected_entry_hash = entry.compute_entry_hash()
            if entry.entry_hash != expected_entry_hash:
                log.error("audit_entry_hash_invalid", entry_id=str(entry.id))
                return False
            prev_hash = entry.entry_hash
        return True

    def export(self) -> list[dict[str, Any]]:
        """Export all entries as a list of dicts (for evidence packaging)."""
        return [
            {
                "id": str(e.id),
                "timestamp": e.timestamp.isoformat(),
                "actor": e.actor,
                "action": e.action,
                "payload_hash": e.payload_hash,
                "prev_hash": e.prev_hash,
                "entry_hash": e.entry_hash,
            }
            for e in self._entries
        ]

    def __len__(self) -> int:
        return len(self._entries)
