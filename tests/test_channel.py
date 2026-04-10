"""Tests for Channel messaging."""

import time

from meshwork.types import MessageType


class TestChannel:
    def test_send_receive(self, mesh):
        ch = mesh.create_channel("test")
        ch.subscribe("agent_b")

        ch.send(from_agent="agent_a", type=MessageType.HANDOFF, content="hello")

        msg = ch.receive("agent_b", timeout=1.0)
        assert msg is not None
        assert msg.sender == "agent_a"
        assert msg.content == "hello"
        assert msg.type == MessageType.HANDOFF

    def test_receive_timeout(self, mesh):
        ch = mesh.create_channel("test")
        ch.subscribe("agent_b")
        msg = ch.receive("agent_b", timeout=0.1)
        assert msg is None

    def test_targeted_delivery(self, mesh):
        ch = mesh.create_channel("test")
        ch.subscribe("agent_a")
        ch.subscribe("agent_b")

        ch.send(from_agent="sender", content="for b only", recipient="agent_b")

        msg_b = ch.receive("agent_b", timeout=1.0)
        msg_a = ch.receive("agent_a", timeout=0.1)
        assert msg_b is not None
        assert msg_b.content == "for b only"
        assert msg_a is None

    def test_broadcast(self, mesh):
        ch = mesh.create_channel("test")
        ch.subscribe("a")
        ch.subscribe("b")

        ch.send(from_agent="sender", type=MessageType.BROADCAST, content="hi all")

        msg_a = ch.receive("a", timeout=1.0)
        msg_b = ch.receive("b", timeout=1.0)
        assert msg_a is not None
        assert msg_b is not None

    def test_history(self, mesh):
        ch = mesh.create_channel("test")
        ch.send(from_agent="a", content="msg1")
        ch.send(from_agent="b", content="msg2")

        history = ch.history()
        assert len(history) == 2
        assert history[0].content == "msg1"
        assert history[1].content == "msg2"

    def test_unsubscribe(self, mesh):
        ch = mesh.create_channel("test")
        ch.subscribe("agent_a")
        ch.unsubscribe("agent_a")

        ch.send(from_agent="sender", content="hello")
        msg = ch.receive("agent_a", timeout=0.1)
        assert msg is None

    def test_send_with_context(self, mesh):
        ch = mesh.create_channel("test")
        ch.subscribe("agent_b")

        ch.send(
            from_agent="agent_a",
            content="handoff",
            context={"customer_id": "c_123", "verified": True},
        )

        msg = ch.receive("agent_b", timeout=1.0)
        assert msg.context["customer_id"] == "c_123"
        assert msg.context["verified"] is True

    def test_string_type(self, mesh):
        ch = mesh.create_channel("test")
        ch.subscribe("b")
        ch.send(from_agent="a", type="request", content="test")
        msg = ch.receive("b", timeout=1.0)
        assert msg.type == MessageType.REQUEST


class TestAckAndDeadLetter:
    def test_send_with_require_ack(self, mesh):
        ch = mesh.create_channel("ack_test")
        msg = ch.send(from_agent="a", content="ack me", require_ack=True, ack_timeout=10.0)
        assert msg.require_ack is True
        assert msg.ack_deadline > 0
        assert msg.id in ch.pending_acks()

    def test_ack_message(self, mesh):
        ch = mesh.create_channel("ack_test")
        msg = ch.send(from_agent="a", content="ack me", require_ack=True, ack_timeout=10.0)
        assert ch.ack(msg.id) is True
        assert msg.id not in ch.pending_acks()

    def test_ack_nonexistent(self, mesh):
        ch = mesh.create_channel("ack_test")
        assert ch.ack("no_such_id") is False

    def test_pending_acks_list(self, mesh):
        ch = mesh.create_channel("ack_test")
        m1 = ch.send(from_agent="a", content="one", require_ack=True, ack_timeout=10.0)
        m2 = ch.send(from_agent="a", content="two", require_ack=True, ack_timeout=10.0)
        pending = ch.pending_acks()
        assert m1.id in pending
        assert m2.id in pending

    def test_dead_letter_on_timeout(self, mesh):
        ch = mesh.create_channel("ack_test")
        msg = ch.send(from_agent="a", content="will expire", require_ack=True, ack_timeout=0.5)
        # Wait for the ack checker to move it to dead letters
        time.sleep(2.0)
        assert msg.id not in ch.pending_acks()
        dead = ch.dead_letters()
        assert len(dead) >= 1
        assert any(d["id"] == msg.id for d in [m.to_dict() for m in dead])

    def test_acked_not_dead_lettered(self, mesh):
        ch = mesh.create_channel("ack_test")
        msg = ch.send(from_agent="a", content="will be acked", require_ack=True, ack_timeout=0.5)
        ch.ack(msg.id)
        time.sleep(2.0)
        dead = ch.dead_letters()
        assert not any(d["id"] == msg.id for d in [m.to_dict() for m in dead])

    def test_dead_letter_storage_persistence(self, mesh):
        ch = mesh.create_channel("ack_test")
        ch.send(from_agent="a", content="expire1", require_ack=True, ack_timeout=0.5)
        ch.send(from_agent="a", content="expire2", require_ack=True, ack_timeout=0.5)
        time.sleep(2.0)
        dead = ch.dead_letters()
        assert len(dead) == 2

    def test_default_send_no_ack(self, mesh):
        ch = mesh.create_channel("ack_test")
        msg = ch.send(from_agent="a", content="normal")
        assert msg.require_ack is False
        assert msg.ack_deadline == 0.0
        assert ch.pending_acks() == []
