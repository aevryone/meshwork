"""Tests for the Mesh coordinator."""

from meshwork.mesh import Mesh
from meshwork.types import AgentStatus


class TestMesh:
    def test_register_agent(self, mesh):
        agent = mesh.register_agent(name="a1", capabilities=["search"])
        assert agent.name == "a1"
        assert mesh.get_agent("a1") is agent

    def test_deregister_agent(self, mesh):
        mesh.register_agent(name="a1")
        removed = mesh.deregister_agent("a1")
        assert removed is not None
        assert mesh.get_agent("a1") is None

    def test_deregister_nonexistent(self, mesh):
        assert mesh.deregister_agent("nope") is None

    def test_agents_list(self, mesh):
        mesh.register_agent(name="a1")
        mesh.register_agent(name="a2")
        assert len(mesh.agents()) == 2

    def test_create_channel(self, mesh):
        ch = mesh.create_channel("test-chan")
        assert ch.name == "test-chan"
        assert "test-chan" in mesh.channels()

    def test_create_channel_idempotent(self, mesh):
        ch1 = mesh.create_channel("ch")
        ch2 = mesh.create_channel("ch")
        assert ch1 is ch2

    def test_find_agents(self, mesh):
        mesh.register_agent(name="a1", capabilities=["search"])
        mesh.register_agent(name="a2", capabilities=["write"])
        found = mesh.find_agents("search")
        assert len(found) == 1
        assert found[0].name == "a1"

    def test_route(self, mesh):
        mesh.register_agent(name="a1", capabilities=["search", "write"])
        agent = mesh.route(required_capabilities=["search", "write"])
        assert agent is not None
        assert agent.name == "a1"

    def test_route_no_match(self, mesh):
        mesh.register_agent(name="a1", capabilities=["search"])
        assert mesh.route(required_capabilities=["fly"]) is None

    def test_context_manager(self):
        with Mesh(transport="memory", storage="sqlite", db_path=":memory:") as m:
            assert m.running
        assert not m.running

    def test_context_delegation(self, mesh):
        mesh.context.update("key1", {"a": 1}, updated_by="test")
        assert mesh.context.get("key1") == {"a": 1}
