"""Enums and type definitions for meshwork."""

from __future__ import annotations

import enum


class MessageType(enum.Enum):
    HANDOFF = "handoff"
    REQUEST = "request"
    RESPONSE = "response"
    BROADCAST = "broadcast"
    SYSTEM = "system"


class AgentStatus(enum.Enum):
    IDLE = "idle"
    BUSY = "busy"
    OFFLINE = "offline"


class StepStatus(enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class TransportType(enum.Enum):
    MEMORY = "memory"
    SOCKET = "socket"
    REDIS = "redis"


class StorageType(enum.Enum):
    SQLITE = "sqlite"
    REDIS = "redis"
