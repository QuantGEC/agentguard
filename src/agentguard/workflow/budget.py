"""Per-agent budget enforcement (T-028).

Tracks cumulative USD spend per agent. When a launch would exceed the
configured daily budget, the workflow is rejected before execution begins.
Budget limits are set at agent registration or test setup.
"""

from __future__ import annotations

import threading
from decimal import Decimal


_lock = threading.Lock()
_consumed: dict[str, Decimal] = {}   # agent_id -> consumed USD
_limits: dict[str, Decimal] = {}     # agent_id -> limit USD


def set_limit(agent_id: str, limit_usd: float) -> None:
    """Configure a budget limit for an agent."""
    with _lock:
        _limits[agent_id] = Decimal(str(limit_usd))


def get_remaining(agent_id: str) -> Decimal | None:
    """Return remaining budget, or None if no limit is set."""
    with _lock:
        if agent_id not in _limits:
            return None
        consumed = _consumed.get(agent_id, Decimal("0"))
        return _limits[agent_id] - consumed


def would_exceed(agent_id: str, amount_usd: float) -> bool:
    """Return True if adding this amount would exceed the agent's budget."""
    with _lock:
        if agent_id not in _limits:
            return False
        consumed = _consumed.get(agent_id, Decimal("0"))
        return (consumed + Decimal(str(amount_usd))) > _limits[agent_id]


def consume(agent_id: str, amount_usd: float) -> None:
    """Record budget consumption after a workflow completes."""
    with _lock:
        consumed = _consumed.get(agent_id, Decimal("0"))
        _consumed[agent_id] = consumed + Decimal(str(amount_usd))


def reset(agent_id: str) -> None:
    """Reset consumed budget for an agent (e.g., daily reset)."""
    with _lock:
        _consumed.pop(agent_id, None)
        _limits.pop(agent_id, None)


def reset_all() -> None:
    """Clear all budget state (test isolation)."""
    with _lock:
        _consumed.clear()
        _limits.clear()
