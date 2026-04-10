"""Tests for CapabilityRegistry."""

from meshwork.models import Agent
from meshwork.registry import CapabilityRegistry
from meshwork.types import AgentStatus


class TestCapabilityRegistry:
    def test_register_and_get(self):
        reg = CapabilityRegistry()
        agent = Agent(name="a1", capabilities=["search"])
        reg.register(agent)
        assert reg.get("a1") is agent

    def test_deregister(self):
        reg = CapabilityRegistry()
        reg.register(Agent(name="a1", capabilities=["search"]))
        removed = reg.deregister("a1")
        assert removed is not None
        assert reg.get("a1") is None

    def test_find_agents_by_capability(self):
        reg = CapabilityRegistry()
        reg.register(Agent(name="a1", capabilities=["search", "write"]))
        reg.register(Agent(name="a2", capabilities=["search"]))
        reg.register(Agent(name="a3", capabilities=["write"]))

        found = reg.find_agents("search")
        names = {a.name for a in found}
        assert names == {"a1", "a2"}

    def test_find_agents_excludes_offline(self):
        reg = CapabilityRegistry()
        a1 = Agent(name="a1", capabilities=["search"])
        a1.status = AgentStatus.OFFLINE
        reg.register(a1)
        reg.register(Agent(name="a2", capabilities=["search"]))

        found = reg.find_agents("search")
        assert len(found) == 1
        assert found[0].name == "a2"

    def test_find_agents_multi(self):
        reg = CapabilityRegistry()
        reg.register(Agent(name="a1", capabilities=["search", "write"]))
        reg.register(Agent(name="a2", capabilities=["search"]))

        found = reg.find_agents_multi(["search", "write"])
        assert len(found) == 1
        assert found[0].name == "a1"

    def test_route_first_strategy(self):
        reg = CapabilityRegistry()
        reg.register(Agent(name="a1", capabilities=["x"]))
        reg.register(Agent(name="a2", capabilities=["x"]))

        agent = reg.route(["x"])
        assert agent is not None

    def test_route_prefers_idle(self):
        reg = CapabilityRegistry()
        a1 = Agent(name="a1", capabilities=["x"])
        a1.status = AgentStatus.BUSY
        reg.register(a1)
        reg.register(Agent(name="a2", capabilities=["x"]))

        agent = reg.route(["x"])
        assert agent.name == "a2"

    def test_route_no_match(self):
        reg = CapabilityRegistry()
        reg.register(Agent(name="a1", capabilities=["x"]))
        assert reg.route(["y"]) is None

    def test_all_agents(self):
        reg = CapabilityRegistry()
        reg.register(Agent(name="a1"))
        reg.register(Agent(name="a2"))
        assert len(reg.all_agents()) == 2

    def test_deregister_cleans_index(self):
        reg = CapabilityRegistry()
        reg.register(Agent(name="a1", capabilities=["search"]))
        reg.deregister("a1")
        assert reg.find_agents("search") == []
