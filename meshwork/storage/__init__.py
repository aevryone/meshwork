"""Storage layer — persistence for messages, context, and workflow state."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class StorageBase(ABC):
    @abstractmethod
    def save_message(self, channel: str, message: dict[str, Any]) -> None:
        """Persist a message."""

    @abstractmethod
    def get_messages(self, channel: str, limit: int = 100) -> list[dict[str, Any]]:
        """Retrieve messages for a channel."""

    @abstractmethod
    def save_context_entry(self, entry: dict[str, Any]) -> None:
        """Persist a context version."""

    @abstractmethod
    def get_context_entries(self, key: str, limit: int = 50) -> list[dict[str, Any]]:
        """Retrieve context history for a key."""

    @abstractmethod
    def get_latest_context(self, key: str) -> dict[str, Any] | None:
        """Get the most recent context entry for a key."""

    @abstractmethod
    def get_all_latest_context(self) -> list[dict[str, Any]]:
        """Get the latest version of every context key."""

    @abstractmethod
    def save_workflow_state(self, workflow_id: str, state: dict[str, Any]) -> None:
        """Persist workflow execution state."""

    @abstractmethod
    def get_workflow_state(self, workflow_id: str) -> dict[str, Any] | None:
        """Retrieve workflow state."""

    @abstractmethod
    def save_agent(self, agent: dict[str, Any]) -> None:
        """Persist agent metadata."""

    @abstractmethod
    def get_agents(self) -> list[dict[str, Any]]:
        """Retrieve all persisted agents."""

    @abstractmethod
    def delete_agent(self, name: str) -> None:
        """Remove agent from storage."""

    @abstractmethod
    def get_channels(self) -> list[str]:
        """Get names of channels that have messages."""

    @abstractmethod
    def save_dead_letter(self, channel: str, message: dict[str, Any]) -> None:
        """Persist a dead-lettered message."""

    @abstractmethod
    def get_dead_letters(self, channel: str) -> list[dict[str, Any]]:
        """Retrieve dead-lettered messages for a channel."""

    @abstractmethod
    def close(self) -> None:
        """Clean up resources."""


def get_storage(storage_type: str, **kwargs) -> StorageBase:
    if storage_type == "sqlite":
        from meshwork.storage.sqlite import SQLiteStorage
        return SQLiteStorage(**kwargs)
    elif storage_type == "redis":
        from meshwork.storage.redis import RedisStorage
        return RedisStorage(**kwargs)
    else:
        raise ValueError(f"Unknown storage type: {storage_type}")
