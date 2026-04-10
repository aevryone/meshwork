"""Edge-case tests for message acknowledgment and dead-letter handling.

Covers: concurrent ack from multiple threads, ack on already-dead-lettered
message, rapid send+ack cycles, and dead-letter count accuracy.
"""

from __future__ import annotations

import threading
import time

import pytest

from meshwork.channel import Channel
from meshwork.storage.sqlite import SQLiteStorage
from meshwork.transport.memory import InProcessTransport
from meshwork.types import MessageType


@pytest.fixture
def raw_channel():
    """Channel without a mesh — direct control over transport/storage."""
    storage = SQLiteStorage(db_path=":memory:")
    transport = InProcessTransport()
    transport.start()
    ch = Channel("ack_edge", transport, storage)
    yield ch
    ch.stop()
    transport.stop()
    storage.close()


class TestConcurrentAck:
    def test_two_threads_ack_different_messages(self, raw_channel):
        """Two threads acking different messages simultaneously — no lost acks."""
        ch = raw_channel
        m1 = ch.send(from_agent="a", content="one", require_ack=True, ack_timeout=30)
        m2 = ch.send(from_agent="a", content="two", require_ack=True, ack_timeout=30)

        results = {}
        barrier = threading.Barrier(2)

        def ack_msg(msg_id, key):
            barrier.wait(timeout=5)
            results[key] = ch.ack(msg_id)

        t1 = threading.Thread(target=ack_msg, args=(m1.id, "t1"))
        t2 = threading.Thread(target=ack_msg, args=(m2.id, "t2"))
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)

        assert results["t1"] is True
        assert results["t2"] is True
        assert ch.pending_acks() == []

    def test_double_ack_same_message(self, raw_channel):
        """Acking the same message twice — first returns True, second False."""
        ch = raw_channel
        msg = ch.send(from_agent="a", content="x", require_ack=True, ack_timeout=30)
        assert ch.ack(msg.id) is True
        assert ch.ack(msg.id) is False


class TestAckAfterDeadLetter:
    def test_ack_after_expiry_returns_false(self, raw_channel):
        """Acking a message that already expired into dead letters returns False."""
        ch = raw_channel
        msg = ch.send(from_agent="a", content="expire me", require_ack=True, ack_timeout=0.3)
        time.sleep(1.5)

        # Message should be dead-lettered by now
        assert ch.ack(msg.id) is False
        dead = ch.dead_letters()
        assert any(d.id == msg.id for d in dead)


class TestRapidSendAck:
    def test_many_messages_acked_before_checker_runs(self, raw_channel):
        """100 messages sent and acked immediately — none should dead-letter."""
        ch = raw_channel
        messages = []
        for i in range(100):
            msg = ch.send(from_agent="a", content=f"msg_{i}", require_ack=True, ack_timeout=5)
            messages.append(msg)

        for msg in messages:
            assert ch.ack(msg.id) is True

        assert ch.pending_acks() == []
        # Give ack checker a chance to run — should find nothing to expire
        time.sleep(1.5)
        assert ch.dead_letters() == []

    def test_mixed_acked_and_expired(self, raw_channel):
        """Some messages acked, others left to expire — dead letter count is exact."""
        ch = raw_channel
        ack_these = []
        expire_these = []

        for i in range(6):
            msg = ch.send(from_agent="a", content=f"msg_{i}", require_ack=True, ack_timeout=0.5)
            if i % 2 == 0:
                ack_these.append(msg)
            else:
                expire_these.append(msg)

        for msg in ack_these:
            ch.ack(msg.id)

        time.sleep(2.0)
        dead = ch.dead_letters()
        dead_ids = {d.id for d in dead}

        for msg in ack_these:
            assert msg.id not in dead_ids
        for msg in expire_these:
            assert msg.id in dead_ids
        assert len(dead) == 3


class TestAckWithBroadcast:
    def test_ack_on_broadcast_message(self, raw_channel):
        """Broadcast messages with require_ack work the same as targeted."""
        ch = raw_channel
        ch.subscribe("agent_a")
        ch.subscribe("agent_b")
        msg = ch.send(
            from_agent="sender", type=MessageType.BROADCAST,
            content="ack this broadcast", require_ack=True, ack_timeout=30,
        )
        assert msg.id in ch.pending_acks()
        assert ch.ack(msg.id) is True
        assert ch.pending_acks() == []
