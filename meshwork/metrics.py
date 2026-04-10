"""Process-wide metric counters.

Lightweight in-process counters used by the dashboard's /metrics endpoint.
Core modules call ``increment(name)`` on events worth measuring; the
dashboard reads the counts out of ``snapshot()``.

This module has no dependencies on Flask or any other layer — it is safe
to import from ``channel.py``, ``context.py``, ``mesh.py``, etc.
"""

from __future__ import annotations

import threading
from typing import Dict

__all__ = [
    "MESSAGES_SENT",
    "CONTEXT_UPDATES",
    "AGENT_REGISTRATIONS",
    "increment",
    "snapshot",
    "reset",
]

# Canonical metric names — imported by core modules to avoid typos.
MESSAGES_SENT = "meshwork_messages_total"
CONTEXT_UPDATES = "meshwork_context_updates_total"
AGENT_REGISTRATIONS = "meshwork_agent_registrations_total"

_lock = threading.Lock()
_counters: Dict[str, int] = {
    MESSAGES_SENT: 0,
    CONTEXT_UPDATES: 0,
    AGENT_REGISTRATIONS: 0,
}


def increment(name: str, amount: int = 1) -> None:
    """Add ``amount`` to the counter ``name`` (creates it if missing)."""
    with _lock:
        _counters[name] = _counters.get(name, 0) + amount


def snapshot() -> Dict[str, int]:
    """Return a copy of all counters. Safe to iterate."""
    with _lock:
        return dict(_counters)


def reset() -> None:
    """Reset all counters to zero. Intended for tests only."""
    with _lock:
        for key in _counters:
            _counters[key] = 0
