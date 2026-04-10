"""Redis storage backend."""

from __future__ import annotations

import json
import time
from typing import Any

try:
    import redis as redis_lib
except ImportError:
    redis_lib = None  # type: ignore[assignment]

from meshwork.storage import StorageBase


class RedisStorage(StorageBase):
    def __init__(self, redis_url: str = "redis://localhost:6379", **kwargs: Any):
        if redis_lib is None:
            raise ImportError("Redis storage requires redis: pip install meshwork[redis]")

        self._redis: redis_lib.Redis = redis_lib.Redis.from_url(redis_url, decode_responses=True)

    def save_message(self, channel: str, message: dict[str, Any]) -> None:
        key = f"meshwork:messages:{channel}"
        self._redis.rpush(key, json.dumps(message))

    def get_messages(self, channel: str, limit: int = 100) -> list[dict[str, Any]]:
        key = f"meshwork:messages:{channel}"
        items = self._redis.lrange(key, -limit, -1)
        return [json.loads(item) for item in items]

    def save_context_entry(self, entry: dict[str, Any]) -> None:
        key = f"meshwork:context:{entry['key']}"
        payload = json.dumps(entry)
        pipe = self._redis.pipeline()
        pipe.rpush(key, payload)
        pipe.set(f"meshwork:context_latest:{entry['key']}", payload)
        pipe.execute()

    def get_context_entries(self, key: str, limit: int = 50) -> list[dict[str, Any]]:
        rkey = f"meshwork:context:{key}"
        items = self._redis.lrange(rkey, -limit, -1)
        return [json.loads(item) for item in items]

    def get_latest_context(self, key: str) -> dict[str, Any] | None:
        rkey = f"meshwork:context_latest:{key}"
        data = self._redis.get(rkey)
        if data is None:
            return None
        return json.loads(data)

    def save_workflow_state(self, workflow_id: str, state: dict[str, Any]) -> None:
        rkey = f"meshwork:workflow:{workflow_id}"
        self._redis.set(rkey, json.dumps(state))

    def get_workflow_state(self, workflow_id: str) -> dict[str, Any] | None:
        rkey = f"meshwork:workflow:{workflow_id}"
        data = self._redis.get(rkey)
        if data is None:
            return None
        return json.loads(data)

    def get_all_latest_context(self) -> list[dict[str, Any]]:
        results = []
        for key in self._redis.scan_iter(match="meshwork:context_latest:*"):
            data = self._redis.get(key)
            if data:
                results.append(json.loads(data))
        return results

    def save_agent(self, agent: dict[str, Any]) -> None:
        self._redis.hset("meshwork:agents", agent["name"], json.dumps(agent))

    def get_agents(self) -> list[dict[str, Any]]:
        agents = self._redis.hgetall("meshwork:agents")
        return [json.loads(v) for v in agents.values()]

    def delete_agent(self, name: str) -> None:
        self._redis.hdel("meshwork:agents", name)

    def save_dead_letter(self, channel: str, message: dict[str, Any]) -> None:
        key = f"meshwork:dead_letters:{channel}"
        self._redis.rpush(key, json.dumps(message))

    def get_dead_letters(self, channel: str) -> list[dict[str, Any]]:
        key = f"meshwork:dead_letters:{channel}"
        items = self._redis.lrange(key, 0, -1)
        return [json.loads(item) for item in items]

    def get_channels(self) -> list[str]:
        channels = set()
        for k in self._redis.scan_iter(match="meshwork:messages:*"):
            name = k.replace("meshwork:messages:", "") if isinstance(k, str) else k.decode().replace("meshwork:messages:", "")
            channels.add(name)
        return sorted(channels)

    def close(self) -> None:
        self._redis.close()
