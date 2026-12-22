"""Tests for the hash-chained audit log."""

from __future__ import annotations

from agentguard.audit.chain import GENESIS_HASH, AuditChain


def test_empty_chain_tip_is_genesis():
    chain = AuditChain()
    assert chain.tip == GENESIS_HASH


def test_append_single_entry():
    chain = AuditChain()
    entry = chain.append(actor="agent-1", action="allocate", payload={"symbol": "AAPL"})
    assert entry.prev_hash == GENESIS_HASH
    assert entry.entry_hash != GENESIS_HASH
    assert len(chain) == 1


def test_chain_links_correctly():
    chain = AuditChain()
    e1 = chain.append("agent-1", "allocate", {"symbol": "AAPL"})
    e2 = chain.append("agent-1", "policy_check", {"decision": "allow"})
    assert e2.prev_hash == e1.entry_hash


def test_chain_verification_passes_on_intact_chain():
    chain = AuditChain()
    chain.append("agent-1", "allocate", {"symbol": "AAPL"})
    chain.append("opa", "policy_check", {"decision": "allow"})
    chain.append("reviewer", "approve", {"reviewer_id": "trader-1"})
    assert chain.verify() is True


def test_chain_verification_detects_tampered_entry():
    chain = AuditChain()
    chain.append("agent-1", "allocate", {"symbol": "AAPL"})
    chain.append("opa", "policy_check", {"decision": "allow"})

    # Tamper with the first entry's payload hash
    chain._entries[0].payload_hash = "deadbeef" * 8  # type: ignore[attr-defined]
    assert chain.verify() is False


def test_export_returns_all_entries():
    chain = AuditChain()
    chain.append("agent-1", "allocate", {"symbol": "TSLA"})
    chain.append("opa", "policy_check", {"decision": "deny"})

    exported = chain.export()
    assert len(exported) == 2
    assert exported[0]["action"] == "allocate"
    assert exported[1]["action"] == "policy_check"
    assert "entry_hash" in exported[0]
    assert "prev_hash" in exported[1]
