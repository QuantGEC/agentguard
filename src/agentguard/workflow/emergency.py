"""Emergency stop circuit breaker (T-026).

A global flag that, when active, blocks all new workflow launches.
Activated by ops in response to runaway agents, compliance events,
or infrastructure incidents.
"""

from __future__ import annotations

import threading

_lock = threading.Lock()
_active = False
_reason: str = ""


def activate(reason: str = "emergency stop activated") -> None:
    """Activate the emergency stop. All new launches will be blocked."""
    global _active, _reason
    with _lock:
        _active = True
        _reason = reason


def clear() -> None:
    """Clear the emergency stop. Normal operations resume."""
    global _active, _reason
    with _lock:
        _active = False
        _reason = ""


def is_active() -> bool:
    with _lock:
        return _active


def reason() -> str:
    with _lock:
        return _reason
