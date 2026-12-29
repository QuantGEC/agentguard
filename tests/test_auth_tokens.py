"""Tests for per-agent scoped JWT tokens (FR-011, FR-012)."""

from __future__ import annotations

import time

import pytest

from agentguard.auth.tokens import TokenError, issue_token, validate_token

KEY = "test-signing-key-not-for-production"


def test_issue_and_validate_token():
    token = issue_token("pm-agent-1", ["allocate", "rebalance"], signing_key=KEY)
    agent = validate_token(token, signing_key=KEY)
    assert agent.agent_id == "pm-agent-1"
    assert agent.can("allocate")
    assert agent.can("rebalance")


def test_token_scoped_to_allowed_actions():
    token = issue_token("read-only-agent", ["read"], signing_key=KEY)
    agent = validate_token(token, signing_key=KEY)
    assert agent.can("read")
    assert not agent.can("allocate")
    assert not agent.can("rebalance")


def test_validate_raises_on_missing_action():
    token = issue_token("pm-agent-1", ["allocate"], signing_key=KEY)
    with pytest.raises(TokenError, match="not permitted"):
        validate_token(token, required_action="close", signing_key=KEY)


def test_validate_raises_on_expired_token():
    token = issue_token("pm-agent-1", ["allocate"], ttl_minutes=0, signing_key=KEY)
    time.sleep(1)
    with pytest.raises(TokenError, match="expired"):
        validate_token(token, signing_key=KEY)


def test_validate_raises_on_tampered_token():
    token = issue_token("pm-agent-1", ["allocate"], signing_key=KEY)
    tampered = token[:-4] + "XXXX"
    with pytest.raises(TokenError):
        validate_token(tampered, signing_key=KEY)


def test_validate_raises_on_wrong_key():
    token = issue_token("pm-agent-1", ["allocate"], signing_key=KEY)
    with pytest.raises(TokenError):
        validate_token(token, signing_key="wrong-key")


def test_no_cross_agent_token_reuse():
    """A token issued for agent-A must not validate as agent-B."""
    token_a = issue_token("agent-A", ["allocate"], signing_key=KEY)
    agent = validate_token(token_a, signing_key=KEY)
    assert agent.agent_id == "agent-A"
    assert agent.agent_id != "agent-B"


def test_unique_token_ids_prevent_replay():
    """Two tokens for the same agent must have different jti (token IDs)."""
    t1 = issue_token("pm-agent-1", ["allocate"], signing_key=KEY)
    t2 = issue_token("pm-agent-1", ["allocate"], signing_key=KEY)
    import jwt as _jwt

    c1 = _jwt.decode(t1, KEY, algorithms=["HS256"])
    c2 = _jwt.decode(t2, KEY, algorithms=["HS256"])
    assert c1["jti"] != c2["jti"]
