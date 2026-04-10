"""Capability registry — agent discovery and routing."""

from __future__ import annotations

import threading
from typing import Any

from meshwork.models import Agent
from meshwork.types import AgentStatus


class CapabilityRegistry:
    def __init__(self):
        self._agents: dict[str, Agent] = {}
        self._capability_index: dict[str, set[str]] = {}
        self._lock = threading.Lock()

    def register(self, agent: Agent) -> None:
        with self._lock:
            self._agents[agent.name] = agent
            for cap in agent.capabilities:
                if cap not in self._capability_index:
                    self._capability_index[cap] = set()
                self._capability_index[cap].add(agent.name)

    def deregister(self, name: str) -> Agent | None:
        with self._lock:
            agent = self._agents.pop(name, None)
            if agent:
                for cap in agent.capabilities:
                    if cap in self._capability_index:
                        self._capability_index[cap].discard(name)
            return agent

    def get(self, name: str) -> Agent | None:
        with self._lock:
            return self._agents.get(name)

    def all_agents(self) -> list[Agent]:
        with self._lock:
            return list(self._agents.values())

    def find_agents(self, capability: str) -> list[Agent]:
        with self._lock:
            names = self._capability_index.get(capability, set())
            return [
                self._agents[n]
                for n in names
                if n in self._agents and self._agents[n].status != AgentStatus.OFFLINE
            ]

    def find_agents_multi(self, capabilities: list[str]) -> list[Agent]:
        with self._lock:
            candidate_names: set[str] | None = None
            for cap in capabilities:
                names = self._capability_index.get(cap, set())
                if candidate_names is None:
                    candidate_names = set(names)
                else:
                    candidate_names &= names
            if not candidate_names:
                return []
            return [
                self._agents[n]
                for n in candidate_names
                if n in self._agents and self._agents[n].status != AgentStatus.OFFLINE
            ]

    def route(
        self,
        required_capabilities: list[str],
        strategy: str = "first",
    ) -> Agent | None:
        agents = self.find_agents_multi(required_capabilities)
        if not agents:
            return None
        if strategy == "first":
            idle = [a for a in agents if a.status == AgentStatus.IDLE]
            return idle[0] if idle else agents[0]
        return agents[0]
