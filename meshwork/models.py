"""Core data models for meshwork."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from meshwork.types import AgentStatus, MessageType, StepStatus


@dataclass
class Agent:
    name: str
    capabilities: list[str] = field(default_factory=list)
    provider: str = ""
    model: str = ""
    status: AgentStatus = AgentStatus.IDLE
    metadata: dict[str, Any] = field(default_factory=dict)
    handler: Callable | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:24])

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "capabilities": self.capabilities,
            "provider": self.provider,
            "model": self.model,
            "status": self.status.value,
            "metadata": self.metadata,
            "id": self.id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Agent:
        data = dict(data)
        if "status" in data and isinstance(data["status"], str):
            data["status"] = AgentStatus(data["status"])
        data.pop("handler", None)
        return cls(**data)


@dataclass
class Message:
    type: MessageType
    sender: str
    content: str = ""
    recipient: str = ""
    channel: str = ""
    context: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    timestamp: float = field(default_factory=time.time)
    reply_to: str = ""
    require_ack: bool = False
    ack_deadline: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type.value,
            "sender": self.sender,
            "content": self.content,
            "recipient": self.recipient,
            "channel": self.channel,
            "context": self.context,
            "id": self.id,
            "timestamp": self.timestamp,
            "reply_to": self.reply_to,
            "require_ack": self.require_ack,
            "ack_deadline": self.ack_deadline,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Message:
        data = dict(data)
        if "type" in data and isinstance(data["type"], str):
            data["type"] = MessageType(data["type"])
        # Backward compat: ignore unknown fields, default ack fields
        known = {f.name for f in cls.__dataclass_fields__.values()}
        data = {k: v for k, v in data.items() if k in known}
        return cls(**data)


@dataclass
class ContextEntry:
    key: str
    value: Any
    version: int = 1
    updated_by: str = ""
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "value": self.value,
            "version": self.version,
            "updated_by": self.updated_by,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ContextEntry:
        known = {f.name for f in cls.__dataclass_fields__.values()}
        data = {k: v for k, v in data.items() if k in known}
        return cls(**data)


@dataclass
class WorkflowStepDef:
    name: str
    agent: str = ""
    handler: Callable | None = None
    after: str | list[str] | None = None
    condition: Callable | None = None
    timeout: float = 300.0
    status: StepStatus = StepStatus.PENDING

    def dependencies(self) -> list[str]:
        if self.after is None:
            return []
        if isinstance(self.after, str):
            return [self.after]
        return list(self.after)
