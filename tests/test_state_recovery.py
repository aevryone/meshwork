"""Tests for mesh state recovery from storage on restart."""

from meshwork.mesh import Mesh


class TestStateRecovery:
    def test_agents_persist_across_restart(self):
        """Agents registered in session 1 are recovered in session 2."""
        # Session 1: register agents and stop
        m1 = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
        m1.start(recover=False)
        m1.register_agent(name="support", capabilities=["classify", "triage"], provider="anthropic")
        m1.register_agent(name="billing", capabilities=["refund"], provider="openai")

        # Get the storage reference before stopping (since stop closes it)
        storage = m1.storage

        # Session 2: new Mesh pointing to same storage
        m2 = Mesh.__new__(Mesh)
        m2._name = "default"
        from meshwork.transport.memory import InProcessTransport
        from meshwork.context import ContextBroker
        from meshwork.registry import CapabilityRegistry
        m2._transport = InProcessTransport()
        m2._storage = storage
        m2._registry = CapabilityRegistry()
        m2._context = ContextBroker(storage)
        m2._channels = {}
        m2._providers = {}
        m2._auth_secret = ""
        m2._lock = __import__("threading").Lock()
        m2._running = False

        m2.start(recover=True)

        agents = m2.agents()
        names = {a.name for a in agents}
        assert "support" in names
        assert "billing" in names

        support = m2.get_agent("support")
        assert "classify" in support.capabilities
        assert support.provider == "anthropic"

    def test_context_recovers(self):
        """Context written in session 1 is available after recovery."""
        m1 = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
        m1.start(recover=False)
        m1.context.update("issue_1", {"status": "open", "customer": "c_123"}, updated_by="support")
        m1.context.update("issue_2", {"status": "resolved"}, updated_by="billing")

        storage = m1.storage

        m2 = Mesh.__new__(Mesh)
        m2._name = "default"
        from meshwork.transport.memory import InProcessTransport
        from meshwork.context import ContextBroker
        from meshwork.registry import CapabilityRegistry
        m2._transport = InProcessTransport()
        m2._storage = storage
        m2._registry = CapabilityRegistry()
        m2._context = ContextBroker(storage)
        m2._channels = {}
        m2._providers = {}
        m2._auth_secret = ""
        m2._lock = __import__("threading").Lock()
        m2._running = False

        m2.start(recover=True)

        assert m2.context.get("issue_1") == {"status": "open", "customer": "c_123"}
        assert m2.context.get("issue_2") == {"status": "resolved"}

    def test_channels_recover_from_messages(self):
        """Channels that had messages are recreated on recovery."""
        m1 = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
        m1.start(recover=False)
        ch = m1.create_channel("customer_issue_123")
        ch.send(from_agent="support", content="test message")

        storage = m1.storage

        m2 = Mesh.__new__(Mesh)
        m2._name = "default"
        from meshwork.transport.memory import InProcessTransport
        from meshwork.context import ContextBroker
        from meshwork.registry import CapabilityRegistry
        m2._transport = InProcessTransport()
        m2._storage = storage
        m2._registry = CapabilityRegistry()
        m2._context = ContextBroker(storage)
        m2._channels = {}
        m2._providers = {}
        m2._auth_secret = ""
        m2._lock = __import__("threading").Lock()
        m2._running = False

        m2.start(recover=True)

        assert "customer_issue_123" in m2.channels()
        history = m2.get_channel("customer_issue_123").history()
        assert len(history) == 1
        assert history[0].content == "test message"

    def test_deregistered_agent_not_recovered(self):
        """An agent that was deregistered should not come back."""
        m1 = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
        m1.start(recover=False)
        m1.register_agent(name="temp_agent", capabilities=["x"])
        m1.deregister_agent("temp_agent")

        storage = m1.storage

        m2 = Mesh.__new__(Mesh)
        m2._name = "default"
        from meshwork.transport.memory import InProcessTransport
        from meshwork.context import ContextBroker
        from meshwork.registry import CapabilityRegistry
        m2._transport = InProcessTransport()
        m2._storage = storage
        m2._registry = CapabilityRegistry()
        m2._context = ContextBroker(storage)
        m2._channels = {}
        m2._providers = {}
        m2._auth_secret = ""
        m2._lock = __import__("threading").Lock()
        m2._running = False

        m2.start(recover=True)
        assert m2.get_agent("temp_agent") is None
