"""Conversation memory — multi-turn history stored in ContextBroker."""

from __future__ import annotations

import threading
from typing import Any

from meshwork.context import ContextBroker


class ConversationMemory:
    """Tracks multi-turn conversation history for an agent on a channel.

    History is stored in the ContextBroker under key
    ``_conversation:{agent_name}:{channel}``, allowing persistence and
    recovery across restarts.

    Lock ordering: ConversationMemory._lock → ContextBroker._lock → StorageBase._lock.
    Never acquire these in reverse order.
    """

    def __init__(
        self,
        context_broker: ContextBroker,
        agent_name: str,
        channel: str = "_default",
        max_history: int = 50,
    ):
        self._context = context_broker
        self._agent_name = agent_name
        self._channel = channel
        self._max_history = max_history
        self._lock = threading.Lock()

    @property
    def context_key(self) -> str:
        return f"_conversation:{self._agent_name}:{self._channel}"

    def get_history(self) -> list[dict[str, Any]]:
        """Return the conversation history as a list of message dicts."""
        value = self._context.get(self.context_key)
        if value is None:
            return []
        if isinstance(value, dict):
            return value.get("turns", [])
        return []

    def append_turn(self, user_message: str, assistant_response: str) -> None:
        """Append a user/assistant turn and truncate to max_history."""
        with self._lock:
            history = self.get_history()
            history.append({
                "role": "user",
                "content": user_message,
            })
            history.append({
                "role": "assistant",
                "content": assistant_response,
            })
            # Truncate oldest turns (keep pairs intact — each turn is 2 entries)
            max_entries = self._max_history * 2
            if len(history) > max_entries:
                history = history[-max_entries:]
            self._context.update(
                self.context_key,
                {"turns": history},
                updated_by=self._agent_name,
            )

    def clear(self) -> None:
        """Reset conversation history."""
        self._context.update(
            self.context_key,
            {"turns": []},
            updated_by=self._agent_name,
        )
