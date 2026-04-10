"""Redis pub/sub transport."""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

logger = logging.getLogger("meshwork")

try:
    import redis as redis_lib
except ImportError:
    redis_lib = None  # type: ignore[assignment]

from meshwork.transport import TransportBase


class RedisTransport(TransportBase):
    def __init__(self, redis_url: str = "redis://localhost:6379", **kwargs: Any):
        if redis_lib is None:
            raise ImportError("Redis transport requires redis: pip install meshwork[redis]")

        self._redis_url = redis_url
        self._redis: redis_lib.Redis = redis_lib.Redis.from_url(redis_url)
        self._pubsub: redis_lib.client.PubSub | None = None
        self._subscribers: dict[str, list[Callable[[bytes], None]]] = {}
        self._lock = threading.Lock()
        self._listener_thread: threading.Thread | None = None
        self._running = False

    def publish(self, channel: str, data: bytes) -> None:
        self._redis.publish(f"meshwork:{channel}", data)

    def subscribe(self, channel: str, callback: Callable[[bytes], None]) -> None:
        with self._lock:
            if channel not in self._subscribers:
                self._subscribers[channel] = []
            self._subscribers[channel].append(callback)

        if self._pubsub:
            self._pubsub.subscribe(f"meshwork:{channel}")

    def unsubscribe(self, channel: str, callback: Callable[[bytes], None]) -> None:
        with self._lock:
            if channel in self._subscribers:
                try:
                    self._subscribers[channel].remove(callback)
                except ValueError:
                    pass

    def start(self) -> None:
        self._pubsub = self._redis.pubsub()
        self._running = True

        with self._lock:
            for channel in self._subscribers:
                self._pubsub.subscribe(f"meshwork:{channel}")

        self._listener_thread = threading.Thread(target=self._listen, daemon=True)
        self._listener_thread.start()

    def stop(self) -> None:
        self._running = False
        if self._pubsub:
            self._pubsub.unsubscribe()
            self._pubsub.close()
        self._redis.close()
        with self._lock:
            self._subscribers.clear()

    def _listen(self) -> None:
        while self._running and self._pubsub:
            try:
                message = self._pubsub.get_message(timeout=1.0)
                if message and message["type"] == "message":
                    redis_channel = message["channel"]
                    if isinstance(redis_channel, bytes):
                        redis_channel = redis_channel.decode()
                    channel = redis_channel.removeprefix("meshwork:")
                    data = message["data"]
                    if isinstance(data, str):
                        data = data.encode()

                    with self._lock:
                        callbacks = list(self._subscribers.get(channel, []))
                    for cb in callbacks:
                        cb(data)
            except Exception as e:
                if not self._running:
                    break
                logger.warning("Redis listener error: %s", e)
