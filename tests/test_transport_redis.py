"""Tests for Redis transport and storage (skipped if Redis is not available)."""

import pytest

# Check Redis availability once
try:
    import redis as redis_lib
    _r = redis_lib.Redis()
    _r.ping()
    _r.close()
    REDIS_AVAILABLE = True
except Exception:
    REDIS_AVAILABLE = False

pytestmark = pytest.mark.skipif(not REDIS_AVAILABLE, reason="Redis not available")


class TestRedisTransport:
    def test_publish_subscribe(self):
        from meshwork.transport.redis import RedisTransport
        import time

        transport = RedisTransport()
        received = []
        transport.subscribe("test_ch", lambda d: received.append(d))
        transport.start()

        time.sleep(0.2)
        transport.publish("test_ch", b"hello_redis")
        time.sleep(0.5)

        transport.stop()
        assert len(received) >= 1
        assert b"hello_redis" in received

    def test_multi_channel(self):
        from meshwork.transport.redis import RedisTransport
        import time

        transport = RedisTransport()
        r1, r2 = [], []
        transport.subscribe("ch_a", lambda d: r1.append(d))
        transport.subscribe("ch_b", lambda d: r2.append(d))
        transport.start()

        time.sleep(0.2)
        transport.publish("ch_a", b"msg_a")
        time.sleep(0.5)

        transport.stop()
        assert len(r1) >= 1
        assert len(r2) == 0


class TestRedisStorage:
    def setup_method(self):
        from meshwork.storage.redis import RedisStorage
        self.storage = RedisStorage()
        # Clean up test keys
        self.storage._redis.delete("meshwork:messages:test_ch")
        self.storage._redis.delete("meshwork:context:test_key")
        self.storage._redis.delete("meshwork:context_latest:test_key")
        self.storage._redis.delete("meshwork:workflow:test_wf")
        self.storage._redis.hdel("meshwork:agents", "test_agent")

    def teardown_method(self):
        # Clean all test keys including multi-key tests
        for key in self.storage._redis.keys("meshwork:*test*"):
            self.storage._redis.delete(key)
        for key in self.storage._redis.keys("meshwork:context*:key_*"):
            self.storage._redis.delete(key)
        for key in self.storage._redis.keys("meshwork:messages:ch_*"):
            self.storage._redis.delete(key)
        for key in self.storage._redis.keys("meshwork:dead_letters:*"):
            self.storage._redis.delete(key)
        self.storage._redis.delete("meshwork:messages:test_ch")
        self.storage._redis.delete("meshwork:context:test_key")
        self.storage._redis.delete("meshwork:context_latest:test_key")
        self.storage._redis.delete("meshwork:workflow:test_wf")
        self.storage._redis.hdel("meshwork:agents", "test_agent")
        self.storage.close()

    def test_save_and_get_message(self):
        import time
        msg = {
            "id": "rm1", "type": "handoff", "sender": "a",
            "content": "hello", "timestamp": time.time(),
        }
        self.storage.save_message("test_ch", msg)
        messages = self.storage.get_messages("test_ch")
        assert len(messages) == 1
        assert messages[0]["sender"] == "a"

    def test_save_and_get_context(self):
        import time
        entry = {
            "key": "test_key", "value": {"status": "open"},
            "version": 1, "updated_by": "test", "updated_at": time.time(),
        }
        self.storage.save_context_entry(entry)
        latest = self.storage.get_latest_context("test_key")
        assert latest is not None
        assert latest["value"] == {"status": "open"}

    def test_workflow_state(self):
        self.storage.save_workflow_state("test_wf", {"step": "a"})
        state = self.storage.get_workflow_state("test_wf")
        assert state["step"] == "a"

    def test_agent_persistence(self):
        self.storage.save_agent({
            "name": "test_agent", "capabilities": ["search"],
            "provider": "openai", "model": "gpt-4", "status": "idle",
            "metadata": {}, "id": "abc123",
        })
        agents = self.storage.get_agents()
        names = [a["name"] for a in agents]
        assert "test_agent" in names

        self.storage.delete_agent("test_agent")
        agents = self.storage.get_agents()
        names = [a["name"] for a in agents]
        assert "test_agent" not in names

    def test_get_all_latest_context(self):
        import time
        for key in ("key_a", "key_b", "key_c"):
            # Write multiple versions
            for v in range(1, 4):
                self.storage.save_context_entry({
                    "key": key, "value": {"ver": v},
                    "version": v, "updated_by": "test", "updated_at": time.time(),
                })
        results = self.storage.get_all_latest_context()
        latest = {r["key"]: r for r in results if r["key"].startswith("key_")}
        assert len(latest) == 3
        for key in ("key_a", "key_b", "key_c"):
            assert latest[key]["value"] == {"ver": 3}

    def test_get_channels(self):
        import time
        for ch in ("ch_alpha", "ch_beta", "ch_gamma"):
            self.storage.save_message(ch, {
                "id": f"m_{ch}", "type": "handoff", "sender": "a",
                "content": "msg", "timestamp": time.time(),
            })
        channels = self.storage.get_channels()
        for ch in ("ch_alpha", "ch_beta", "ch_gamma"):
            assert ch in channels
        assert channels == sorted(channels)

    def test_save_and_get_dead_letters(self):
        import time
        for i in range(2):
            self.storage.save_dead_letter("test_ch", {
                "id": f"dl_{i}", "type": "handoff", "sender": "a",
                "content": f"dead {i}", "timestamp": time.time(),
            })
        dead = self.storage.get_dead_letters("test_ch")
        assert len(dead) == 2
        assert dead[0]["id"] == "dl_0"
        assert dead[1]["id"] == "dl_1"

    def test_context_entries_ordering(self):
        import time
        for v in range(1, 6):
            self.storage.save_context_entry({
                "key": "test_key", "value": {"step": v},
                "version": v, "updated_by": "test", "updated_at": time.time(),
            })
        entries = self.storage.get_context_entries("test_key", limit=50)
        assert len(entries) == 5
        versions = [e["version"] for e in entries]
        assert versions == [1, 2, 3, 4, 5]
