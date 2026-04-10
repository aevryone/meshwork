"""Tests for core data models."""

from meshwork.models import Agent, Message, ContextEntry, WorkflowStepDef
from meshwork.types import AgentStatus, MessageType


class TestAgent:
    def test_create_default(self):
        a = Agent(name="test")
        assert a.name == "test"
        assert a.capabilities == []
        assert a.status == AgentStatus.IDLE
        assert len(a.id) == 24

    def test_create_with_capabilities(self):
        a = Agent(name="bot", capabilities=["search", "summarize"], provider="openai")
        assert a.capabilities == ["search", "summarize"]
        assert a.provider == "openai"

    def test_to_dict_roundtrip(self):
        a = Agent(name="x", capabilities=["a"], provider="p", model="m")
        d = a.to_dict()
        assert d["name"] == "x"
        assert d["status"] == "idle"

        b = Agent.from_dict(d)
        assert b.name == "x"
        assert b.status == AgentStatus.IDLE
        assert b.capabilities == ["a"]

    def test_from_dict_strips_handler(self):
        d = {"name": "x", "handler": lambda: None}
        a = Agent.from_dict(d)
        assert a.handler is None


class TestMessage:
    def test_create(self):
        m = Message(type=MessageType.HANDOFF, sender="a")
        assert m.sender == "a"
        assert m.type == MessageType.HANDOFF
        assert len(m.id) == 32
        assert m.timestamp > 0

    def test_to_dict_roundtrip(self):
        m = Message(
            type=MessageType.REQUEST,
            sender="a",
            content="hello",
            context={"key": "val"},
        )
        d = m.to_dict()
        assert d["type"] == "request"
        assert d["content"] == "hello"

        m2 = Message.from_dict(d)
        assert m2.type == MessageType.REQUEST
        assert m2.context == {"key": "val"}


class TestContextEntry:
    def test_create(self):
        e = ContextEntry(key="k", value={"a": 1})
        assert e.version == 1
        assert e.value == {"a": 1}

    def test_roundtrip(self):
        e = ContextEntry(key="k", value="v", version=3, updated_by="agent1")
        d = e.to_dict()
        e2 = ContextEntry.from_dict(d)
        assert e2.key == "k"
        assert e2.version == 3


class TestWorkflowStepDef:
    def test_dependencies_none(self):
        s = WorkflowStepDef(name="start")
        assert s.dependencies() == []

    def test_dependencies_string(self):
        s = WorkflowStepDef(name="b", after="a")
        assert s.dependencies() == ["a"]

    def test_dependencies_list(self):
        s = WorkflowStepDef(name="c", after=["a", "b"])
        assert s.dependencies() == ["a", "b"]
