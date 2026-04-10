"""Redis storage tests using fakeredis — runs without a real Redis server.

Mirrors every test from test_transport_redis.py::TestRedisStorage but uses
fakeredis so they always run in CI.
"""

from __future__ import annotations

import time

import pytest

try:
    import fakeredis
except ImportError:
    fakeredis = None

pytestmark = pytest.mark.skipif(fakeredis is None, reason="fakeredis not installed")


@pytest.fixture
def storage():
    """RedisStorage backed by fakeredis — no real Redis needed."""
    from meshwork.storage.redis import RedisStorage

    s = RedisStorage.__new__(RedisStorage)
    s._redis = fakeredis.FakeRedis(decode_responses=True)
    yield s
    s.close()


class TestRedisStorageMessages:
    def test_save_and_get_message(self, storage):
        msg = {
            "id": "m1", "type": "handoff", "sender": "a",
            "content": "hello", "timestamp": time.time(),
        }
        storage.save_message("ch1", msg)
        messages = storage.get_messages("ch1")
        assert len(messages) == 1
        assert messages[0]["sender"] == "a"

    def test_get_messages_respects_limit(self, storage):
        for i in range(10):
            storage.save_message("ch1", {
                "id": f"m{i}", "type": "handoff", "sender": "a",
                "content": f"msg_{i}", "timestamp": time.time(),
            })
        messages = storage.get_messages("ch1", limit=3)
        assert len(messages) == 3

    def test_get_messages_empty_channel(self, storage):
        assert storage.get_messages("nonexistent") == []

    def test_separate_channels(self, storage):
        storage.save_message("ch_a", {
            "id": "ma", "type": "handoff", "sender": "a",
            "content": "a", "timestamp": time.time(),
        })
        storage.save_message("ch_b", {
            "id": "mb", "type": "handoff", "sender": "b",
            "content": "b", "timestamp": time.time(),
        })
        assert len(storage.get_messages("ch_a")) == 1
        assert len(storage.get_messages("ch_b")) == 1
        assert storage.get_messages("ch_a")[0]["sender"] == "a"


class TestRedisStorageContext:
    def test_save_and_get_latest_context(self, storage):
        entry = {
            "key": "k1", "value": {"status": "open"},
            "version": 1, "updated_by": "agent", "updated_at": time.time(),
        }
        storage.save_context_entry(entry)
        latest = storage.get_latest_context("k1")
        assert latest is not None
        assert latest["value"] == {"status": "open"}

    def test_context_versioning(self, storage):
        for v in range(1, 4):
            storage.save_context_entry({
                "key": "k1", "value": {"ver": v},
                "version": v, "updated_by": "a", "updated_at": time.time(),
            })
        latest = storage.get_latest_context("k1")
        assert latest["value"] == {"ver": 3}

    def test_context_entries_ordering(self, storage):
        for v in range(1, 6):
            storage.save_context_entry({
                "key": "k1", "value": {"step": v},
                "version": v, "updated_by": "a", "updated_at": time.time(),
            })
        entries = storage.get_context_entries("k1", limit=50)
        assert len(entries) == 5
        versions = [e["version"] for e in entries]
        assert versions == [1, 2, 3, 4, 5]

    def test_get_all_latest_context(self, storage):
        for key in ("ka", "kb", "kc"):
            for v in range(1, 4):
                storage.save_context_entry({
                    "key": key, "value": {"ver": v},
                    "version": v, "updated_by": "a", "updated_at": time.time(),
                })
        results = storage.get_all_latest_context()
        latest = {r["key"]: r for r in results}
        assert len(latest) == 3
        for key in ("ka", "kb", "kc"):
            assert latest[key]["value"] == {"ver": 3}

    def test_get_nonexistent_context(self, storage):
        assert storage.get_latest_context("nope") is None


class TestRedisStorageWorkflow:
    def test_save_and_get_workflow_state(self, storage):
        storage.save_workflow_state("wf1", {"step": "a"})
        state = storage.get_workflow_state("wf1")
        assert state["step"] == "a"

    def test_workflow_state_overwrite(self, storage):
        storage.save_workflow_state("wf1", {"step": "a"})
        storage.save_workflow_state("wf1", {"step": "b"})
        state = storage.get_workflow_state("wf1")
        assert state["step"] == "b"

    def test_nonexistent_workflow(self, storage):
        assert storage.get_workflow_state("nope") is None


class TestRedisStorageAgents:
    def test_agent_save_get_delete(self, storage):
        storage.save_agent({
            "name": "test_agent", "capabilities": ["search"],
            "provider": "openai", "model": "gpt-4", "status": "idle",
            "metadata": {}, "id": "abc123",
        })
        agents = storage.get_agents()
        names = [a["name"] for a in agents]
        assert "test_agent" in names

        storage.delete_agent("test_agent")
        agents = storage.get_agents()
        assert "test_agent" not in [a["name"] for a in agents]

    def test_agent_update_on_duplicate_name(self, storage):
        storage.save_agent({"name": "a1", "capabilities": ["v1"], "id": "1"})
        storage.save_agent({"name": "a1", "capabilities": ["v2"], "id": "1"})
        agents = storage.get_agents()
        a1 = [a for a in agents if a["name"] == "a1"]
        assert len(a1) == 1
        assert a1[0]["capabilities"] == ["v2"]


class TestRedisStorageDeadLetters:
    def test_save_and_get_dead_letters(self, storage):
        for i in range(3):
            storage.save_dead_letter("ch1", {
                "id": f"dl_{i}", "type": "handoff", "sender": "a",
                "content": f"dead {i}", "timestamp": time.time(),
            })
        dead = storage.get_dead_letters("ch1")
        assert len(dead) == 3

    def test_dead_letters_separate_channels(self, storage):
        storage.save_dead_letter("ch_a", {
            "id": "da", "type": "handoff", "sender": "a",
            "content": "a", "timestamp": time.time(),
        })
        storage.save_dead_letter("ch_b", {
            "id": "db", "type": "handoff", "sender": "b",
            "content": "b", "timestamp": time.time(),
        })
        assert len(storage.get_dead_letters("ch_a")) == 1
        assert len(storage.get_dead_letters("ch_b")) == 1


class TestRedisStorageChannels:
    def test_get_channels(self, storage):
        for ch in ("alpha", "beta", "gamma"):
            storage.save_message(ch, {
                "id": f"m_{ch}", "type": "handoff", "sender": "a",
                "content": "msg", "timestamp": time.time(),
            })
        channels = storage.get_channels()
        for ch in ("alpha", "beta", "gamma"):
            assert ch in channels
        assert channels == sorted(channels)
