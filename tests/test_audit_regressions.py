"""Regression tests for audit findings — one test per critical/high fix."""

from __future__ import annotations

import threading
import time

import pytest

from meshwork.auth import AuthError
from meshwork.channel import Channel
from meshwork.conversation import ConversationMemory
from meshwork.models import Agent, ContextEntry, Message
from meshwork.storage.sqlite import SQLiteStorage
from meshwork.transport.memory import InProcessTransport
from meshwork.types import MessageType
from meshwork.workflow import Workflow


# --- models.py: UUID entropy ---

class TestUUIDEntropy:
    def test_agent_id_length(self):
        a = Agent(name="x")
        assert len(a.id) == 24  # was 12

    def test_message_id_length(self):
        m = Message(type=MessageType.HANDOFF, sender="a")
        assert len(m.id) == 32  # was 16

    def test_context_entry_from_dict_filters_unknown_fields(self):
        """ContextEntry.from_dict should drop unknown fields like Message does."""
        d = {"key": "k", "value": "v", "version": 1, "updated_by": "a",
             "updated_at": 1.0, "extra_field": "should be dropped"}
        e = ContextEntry.from_dict(d)
        assert e.key == "k"
        assert not hasattr(e, "extra_field")


# --- conversation.py: concurrent append_turn ---

class TestConversationConcurrency:
    def test_concurrent_appends_no_lost_turns(self):
        """Two threads appending simultaneously should not lose turns."""
        storage = SQLiteStorage(db_path=":memory:")
        from meshwork.context import ContextBroker
        broker = ContextBroker(storage)
        mem = ConversationMemory(broker, "agent_a", max_history=100)

        errors: list[Exception] = []
        barrier = threading.Barrier(2)

        def writer(prefix: str, count: int):
            try:
                barrier.wait(timeout=5)
                for i in range(count):
                    mem.append_turn(f"{prefix}_q{i}", f"{prefix}_a{i}")
            except Exception as e:
                errors.append(e)

        t1 = threading.Thread(target=writer, args=("t1", 10))
        t2 = threading.Thread(target=writer, args=("t2", 10))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        assert not errors
        history = mem.get_history()
        # 10 turns from each thread = 20 turns = 40 entries
        assert len(history) == 40


# --- bridge/mcp.py: Content-Length byte accuracy ---

class TestMCPContentLength:
    def test_call_tool_no_process_returns_error(self):
        """call_tool with no running process returns error dict, not None."""
        from meshwork.bridge.mcp import MCPConnection
        from unittest.mock import MagicMock

        conn = MCPConnection.__new__(MCPConnection)
        conn._name = "test"
        conn._process = None
        conn._lock = threading.Lock()
        conn._request_id = 0

        result = conn.call_tool("echo", {"x": 1})
        assert isinstance(result, dict)
        assert "error" in result


# --- channel.py: auth validation ---

class TestChannelAuthValidation:
    def test_auth_enabled_no_registry_raises(self):
        """auth_enabled=True with registry=None should raise, not silently pass."""
        storage = SQLiteStorage(db_path=":memory:")
        transport = InProcessTransport()
        transport.start()

        ch = Channel("test", transport, storage, registry=None, auth_enabled=True)
        with pytest.raises(AuthError, match="no registry"):
            ch.send(from_agent="agent_a", content="hello")

        transport.stop()
        storage.close()


# --- channel.py: ack checker thread leak ---

class TestAckCheckerNoLeak:
    def test_ack_checker_exits_cleanly(self):
        """After all acks expire, checker thread exits and flag is reset."""
        storage = SQLiteStorage(db_path=":memory:")
        transport = InProcessTransport()
        transport.start()

        ch = Channel("test", transport, storage)
        ch.send(from_agent="a", content="x", require_ack=True, ack_timeout=0.5)

        time.sleep(2.0)

        assert ch._ack_checker_running is False
        assert ch.pending_acks() == []

        transport.stop()
        storage.close()


# --- workflow.py: parallel context isolation ---

class TestParallelContextIsolation:
    def test_parallel_branches_get_deep_copies(self, mesh):
        """Nested dicts in context should not be shared across parallel branches."""
        wf = Workflow("deep_copy_test", mesh)

        @wf.step(name="a")
        def step_a(input_data, context):
            # Mutate a nested dict — should not affect branch b's copy
            context.get("nested", {})["from_a"] = True
            return {"context_updates": {"a_done": True}}

        @wf.step(name="b")
        def step_b(input_data, context):
            nested = context.get("nested", {})
            # If deep copy works, "from_a" should NOT be here
            return {"context_updates": {"b_saw_a": nested.get("from_a", False)}}

        result = wf.run(input_data={"nested": {"original": True}})
        # b should not see a's mutation
        assert result["b_saw_a"] is False

    def test_step_def_not_mutated_on_retry(self, mesh):
        """step_def.agent should not be permanently changed after retry."""
        wf = Workflow("retry_test", mesh)

        call_count = {"n": 0}

        @wf.step(name="fragile", agent="support")
        def fragile(input_data, context):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("first attempt fails")
            return {"context_updates": {"fixed": True}}

        # Register two agents with overlapping capabilities so retry can find one
        mesh.register_agent(name="support", capabilities=["handle"])
        mesh.register_agent(name="backup", capabilities=["handle"])

        result = wf.run()
        assert result["fixed"] is True
        # Original step_def should still point to "support"
        assert wf.steps["fragile"].agent == "support"


# --- mesh.py: stop signals channels ---

class TestMeshStopDrainsChannels:
    def test_stop_signals_channel_stop(self):
        """Mesh.stop() should call channel.stop() before closing storage."""
        from meshwork.mesh import Mesh

        m = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
        m.start(recover=False)
        ch = m.create_channel("test")
        ch.send(from_agent="a", content="ack me", require_ack=True, ack_timeout=30.0)

        m.stop()

        # After stop, the channel's _stopped flag should be True
        assert ch._stopped is True
