"""In-process transport using threading queues."""

from __future__ import annotations

import queue
import threading
from typing import Callable

from meshwork.transport import TransportBase


class InProcessTransport(TransportBase):
    def __init__(self):
        self._subscribers: dict[str, list[Callable[[bytes], None]]] = {}
        self._lock = threading.Lock()
        self._running = False

    def publish(self, channel: str, data: bytes) -> None:
        with self._lock:
            callbacks = list(self._subscribers.get(channel, []))
        for cb in callbacks:
            cb(data)

    def subscribe(self, channel: str, callback: Callable[[bytes], None]) -> None:
        with self._lock:
            if channel not in self._subscribers:
                self._subscribers[channel] = []
            self._subscribers[channel].append(callback)

    def unsubscribe(self, channel: str, callback: Callable[[bytes], None]) -> None:
        with self._lock:
            if channel in self._subscribers:
                try:
                    self._subscribers[channel].remove(callback)
                except ValueError:
                    pass

    def start(self) -> None:
        self._running = True

    def stop(self) -> None:
        self._running = False
        with self._lock:
            self._subscribers.clear()
