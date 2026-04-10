"""Transport layer — message delivery between agents."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable


class TransportBase(ABC):
    @abstractmethod
    def publish(self, channel: str, data: bytes) -> None:
        """Publish a message to a channel."""

    @abstractmethod
    def subscribe(self, channel: str, callback: Callable[[bytes], None]) -> None:
        """Subscribe to a channel with a callback."""

    @abstractmethod
    def unsubscribe(self, channel: str, callback: Callable[[bytes], None]) -> None:
        """Remove a subscription."""

    @abstractmethod
    def start(self) -> None:
        """Start the transport."""

    @abstractmethod
    def stop(self) -> None:
        """Stop the transport and clean up."""


def get_transport(transport_type: str, **kwargs) -> TransportBase:
    if transport_type == "memory":
        from meshwork.transport.memory import InProcessTransport
        return InProcessTransport()
    elif transport_type == "socket":
        from meshwork.transport.socket import SocketTransport
        return SocketTransport(**kwargs)
    elif transport_type == "redis":
        from meshwork.transport.redis import RedisTransport
        return RedisTransport(**kwargs)
    else:
        raise ValueError(f"Unknown transport type: {transport_type}")
