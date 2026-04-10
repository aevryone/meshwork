"""Channels — named message conduits between agents."""

from __future__ import annotations

import json
import queue
import threading
import time
from typing import Any, Callable

from meshwork import metrics
from meshwork.auth import AuthError
from meshwork.models import Message
from meshwork.registry import CapabilityRegistry
from meshwork.storage import StorageBase
from meshwork.transport import TransportBase
from meshwork.types import MessageType


class Channel:
    """Named message conduit between agents.

    Channels support typed messages, targeted delivery, message acknowledgment
    with configurable timeouts, and automatic dead-lettering of unacknowledged
    messages. Message history is persisted to the configured storage backend.
    """

    def __init__(
        self,
        name: str,
        transport: TransportBase,
        storage: StorageBase,
        registry: CapabilityRegistry | None = None,
        auth_enabled: bool = False,
    ):
        self._name = name
        self._transport = transport
        self._storage = storage
        self._registry = registry
        self._auth_enabled = auth_enabled
        self._queues: dict[str, queue.Queue[Message]] = {}
        self._pending_acks: dict[str, Message] = {}  # message_id -> Message
        self._lock = threading.Lock()
        self._ack_checker_running = False
        self._ack_thread: threading.Thread | None = None
        self._stopped = False

        self._transport.subscribe(self._transport_key(), self._on_message)

    @property
    def name(self) -> str:
        return self._name

    def send(
        self,
        from_agent: str,
        type: str | MessageType = MessageType.HANDOFF,
        content: str = "",
        context: dict[str, Any] | None = None,
        recipient: str = "",
        require_ack: bool = False,
        ack_timeout: float = 30.0,
    ) -> Message:
        if self._auth_enabled:
            if not self._registry:
                raise AuthError("Auth enabled but no registry provided")
            if self._registry.get(from_agent) is None:
                raise AuthError(f"Agent '{from_agent}' is not registered")

        if isinstance(type, str):
            type = MessageType(type)

        msg = Message(
            type=type,
            sender=from_agent,
            content=content,
            recipient=recipient,
            channel=self._name,
            context=context or {},
            require_ack=require_ack,
            ack_deadline=time.time() + ack_timeout if require_ack else 0.0,
        )

        self._storage.save_message(self._name, msg.to_dict())
        self._transport.publish(self._transport_key(), json.dumps(msg.to_dict()).encode())
        metrics.increment(metrics.MESSAGES_SENT)

        if require_ack:
            with self._lock:
                self._pending_acks[msg.id] = msg
            self._ensure_ack_checker()

        return msg

    def receive(self, agent: str, timeout: float | None = None) -> Message | None:
        q = self._get_queue(agent)
        try:
            return q.get(timeout=timeout)
        except queue.Empty:
            return None

    def subscribe(self, agent: str) -> None:
        self._get_queue(agent)

    def unsubscribe(self, agent: str) -> None:
        with self._lock:
            self._queues.pop(agent, None)

    def history(self, limit: int = 100) -> list[Message]:
        rows = self._storage.get_messages(self._name, limit)
        return [Message.from_dict(r) for r in rows]

    def _transport_key(self) -> str:
        return f"channel:{self._name}"

    def _get_queue(self, agent: str) -> queue.Queue[Message]:
        with self._lock:
            if agent not in self._queues:
                self._queues[agent] = queue.Queue()
            return self._queues[agent]

    def _on_message(self, data: bytes) -> None:
        msg = Message.from_dict(json.loads(data))
        with self._lock:
            targets = list(self._queues.items())
        for agent_name, q in targets:
            if msg.recipient and msg.recipient != agent_name:
                continue
            q.put(msg)

    # --- Acknowledgment & dead letters ---

    def ack(self, message_id: str) -> bool:
        """Acknowledge a message. Returns True if the message was pending."""
        with self._lock:
            return self._pending_acks.pop(message_id, None) is not None

    def pending_acks(self) -> list[str]:
        """Return IDs of messages awaiting acknowledgment."""
        with self._lock:
            return list(self._pending_acks.keys())

    def dead_letters(self) -> list[Message]:
        """Return dead-lettered messages from storage."""
        rows = self._storage.get_dead_letters(self._name)
        return [Message.from_dict(r) for r in rows]

    def stop(self, timeout: float = 3.0) -> None:
        """Signal the ack checker to stop and wait for it to exit."""
        with self._lock:
            self._stopped = True
            thread = self._ack_thread
        if thread is not None:
            thread.join(timeout=timeout)

    def _ensure_ack_checker(self) -> None:
        with self._lock:
            if self._ack_checker_running:
                return
            self._ack_checker_running = True
            t = threading.Thread(target=self._ack_check_loop, daemon=True)
            self._ack_thread = t
        t.start()

    def _ack_check_loop(self) -> None:
        """Background loop that moves expired pending acks to dead letters."""
        while True:
            now = time.time()
            expired: list[Message] = []
            should_exit = False
            with self._lock:
                if self._stopped:
                    self._ack_checker_running = False
                    break
                for msg_id in list(self._pending_acks):
                    msg = self._pending_acks[msg_id]
                    if msg.ack_deadline > 0 and now >= msg.ack_deadline:
                        expired.append(self._pending_acks.pop(msg_id))
                if not self._pending_acks:
                    self._ack_checker_running = False
                    should_exit = True

            for msg in expired:
                self._storage.save_dead_letter(self._name, msg.to_dict())

            if should_exit:
                break

            time.sleep(1.0)
