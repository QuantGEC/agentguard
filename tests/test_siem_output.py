"""SIEM compatibility tests for the hash-chained audit log export format.

Verifies that every exported audit entry contains the fields required for
ingestion by standard SIEM platforms (Splunk, Datadog, Elastic SIEM) and
that the values meet format contracts (ISO 8601 timestamps, SHA-256 hex
hashes, non-empty identities).

SIEM field requirements verified:
    id          — UUID string; unique per entry
    timestamp   — ISO 8601 with timezone (RFC 3339 compatible)
    actor       — non-empty string identity
    action      — non-empty string event type
    payload_hash — SHA-256 hex string (exactly 64 hex characters)
    prev_hash    — SHA-256 hex string or 64-zero genesis sentinel
    entry_hash   — SHA-256 hex string (exactly 64 hex characters)
"""

from __future__ import annotations

import json
import re
from datetime import datetime

import pytest

from agentguard.audit.chain import GENESIS_HASH, AuditChain

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_REQUIRED_SIEM_FIELDS = {"id", "timestamp", "actor", "action", "payload_hash", "prev_hash", "entry_hash"}
_SPLUNK_MAX_LINE_BYTES = 4096


@pytest.fixture
def chain_with_entries() -> list[dict]:
    """Return a 3-entry chain exported to dicts."""
    chain = AuditChain()
    chain.append(actor="agent-1", action="intake", payload={"action": "allocate"})
    chain.append(actor="agentguard.opa", action="policy_check", payload={"decision": "ALLOW"})
    chain.append(actor="agentguard", action="audit_close", payload={"final_status": "COMPLETED"})
    return chain.export()


# ---------------------------------------------------------------------------
# Field presence
# ---------------------------------------------------------------------------


def test_export_contains_required_siem_fields(chain_with_entries: list[dict]) -> None:
    """Every exported entry contains all 7 SIEM-required fields."""
    for entry in chain_with_entries:
        missing = _REQUIRED_SIEM_FIELDS - set(entry.keys())
        assert not missing, f"Entry missing SIEM fields: {missing}"


def test_all_entries_have_non_empty_actor(chain_with_entries: list[dict]) -> None:
    """The actor field is a non-empty string in every entry."""
    for entry in chain_with_entries:
        assert entry["actor"] and isinstance(entry["actor"], str)


def test_all_entries_have_non_empty_action(chain_with_entries: list[dict]) -> None:
    """The action field is a non-empty string in every entry."""
    for entry in chain_with_entries:
        assert entry["action"] and isinstance(entry["action"], str)


# ---------------------------------------------------------------------------
# Timestamp format (RFC 3339 / ISO 8601 with timezone)
# ---------------------------------------------------------------------------


def test_timestamp_is_rfc3339(chain_with_entries: list[dict]) -> None:
    """Every timestamp is parseable as an ISO 8601 datetime with timezone info."""
    for entry in chain_with_entries:
        ts = datetime.fromisoformat(entry["timestamp"])
        assert ts.tzinfo is not None, f"Timestamp lacks timezone: {entry['timestamp']}"


# ---------------------------------------------------------------------------
# Hash format (SHA-256 hex strings)
# ---------------------------------------------------------------------------


def test_payload_hash_is_sha256_hex(chain_with_entries: list[dict]) -> None:
    """payload_hash is a 64-character lowercase hex string in every entry."""
    for entry in chain_with_entries:
        assert _SHA256_RE.match(entry["payload_hash"]), (
            f"Invalid payload_hash: {entry['payload_hash']}"
        )


def test_entry_hash_is_sha256_hex(chain_with_entries: list[dict]) -> None:
    """entry_hash is a 64-character lowercase hex string in every entry."""
    for entry in chain_with_entries:
        assert _SHA256_RE.match(entry["entry_hash"]), (
            f"Invalid entry_hash: {entry['entry_hash']}"
        )


def test_prev_hash_is_sha256_hex_or_genesis(chain_with_entries: list[dict]) -> None:
    """prev_hash is either the genesis sentinel or a 64-char SHA-256 hex string."""
    for entry in chain_with_entries:
        ph = entry["prev_hash"]
        assert ph == GENESIS_HASH or _SHA256_RE.match(ph), (
            f"Invalid prev_hash: {ph}"
        )


# ---------------------------------------------------------------------------
# Genesis sentinel
# ---------------------------------------------------------------------------


def test_genesis_prev_hash_is_sentinel(chain_with_entries: list[dict]) -> None:
    """The first entry's prev_hash is the 64-zero genesis sentinel."""
    assert chain_with_entries[0]["prev_hash"] == GENESIS_HASH


def test_genesis_sentinel_is_64_zeros() -> None:
    """GENESIS_HASH is exactly 64 zero characters — a known, testable constant."""
    assert GENESIS_HASH == "0" * 64


# ---------------------------------------------------------------------------
# Splunk line-length compatibility
# ---------------------------------------------------------------------------


def test_siem_entries_fit_splunk_line_limit(chain_with_entries: list[dict]) -> None:
    """Each entry serialised as JSON fits within Splunk's 4096-byte line limit."""
    for entry in chain_with_entries:
        line = json.dumps(entry, separators=(",", ":"))
        assert len(line.encode("utf-8")) <= _SPLUNK_MAX_LINE_BYTES, (
            f"Entry exceeds Splunk line limit: {len(line)} bytes"
        )


# ---------------------------------------------------------------------------
# Entry uniqueness
# ---------------------------------------------------------------------------


def test_entry_ids_are_unique(chain_with_entries: list[dict]) -> None:
    """Every entry has a distinct id — no duplicates in the export."""
    ids = [e["id"] for e in chain_with_entries]
    assert len(ids) == len(set(ids))


def test_entry_hashes_are_unique(chain_with_entries: list[dict]) -> None:
    """Every entry_hash is distinct — the hash chain produces no collisions."""
    hashes = [e["entry_hash"] for e in chain_with_entries]
    assert len(hashes) == len(set(hashes))
