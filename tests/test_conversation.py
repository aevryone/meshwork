"""Tests for ConversationMemory and multi-turn LLM handler."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from meshwork.conversation import ConversationMemory
from meshwork.models import Message
from meshwork.providers import ProviderBase
from meshwork.types import MessageType


class MockProvider(ProviderBase):
    """Records calls and returns canned responses."""

    def __init__(self):
        self.calls: list[list[dict]] = []
        self.response = "mock response"

    def complete(self, messages, **kwargs):
        self.calls.append(list(messages))
        return self.response


class TestConversationMemory:
    def test_empty_history(self, mesh):
        mem = ConversationMemory(mesh.context, "agent_a")
        assert mem.get_history() == []

    def test_append_and_retrieve(self, mesh):
        mem = ConversationMemory(mesh.context, "agent_a")
        mem.append_turn("hello", "hi there")
        history = mem.get_history()
        assert len(history) == 2
        assert history[0] == {"role": "user", "content": "hello"}
        assert history[1] == {"role": "assistant", "content": "hi there"}

    def test_multiple_turns(self, mesh):
        mem = ConversationMemory(mesh.context, "agent_a")
        mem.append_turn("first", "reply1")
        mem.append_turn("second", "reply2")
        history = mem.get_history()
        assert len(history) == 4
        assert history[2]["content"] == "second"
        assert history[3]["content"] == "reply2"

    def test_truncation(self, mesh):
        mem = ConversationMemory(mesh.context, "agent_a", max_history=2)
        mem.append_turn("a", "b")
        mem.append_turn("c", "d")
        mem.append_turn("e", "f")
        history = mem.get_history()
        # max_history=2 means 4 entries (2 turns * 2 messages each)
        assert len(history) == 4
        # Oldest turn ("a"/"b") should be gone
        assert history[0]["content"] == "c"
        assert history[3]["content"] == "f"

    def test_clear(self, mesh):
        mem = ConversationMemory(mesh.context, "agent_a")
        mem.append_turn("hello", "world")
        mem.clear()
        assert mem.get_history() == []

    def test_separate_channels(self, mesh):
        mem_a = ConversationMemory(mesh.context, "agent_a", channel="ch1")
        mem_b = ConversationMemory(mesh.context, "agent_a", channel="ch2")
        mem_a.append_turn("on ch1", "reply ch1")
        mem_b.append_turn("on ch2", "reply ch2")
        assert len(mem_a.get_history()) == 2
        assert len(mem_b.get_history()) == 2
        assert mem_a.get_history()[0]["content"] == "on ch1"
        assert mem_b.get_history()[0]["content"] == "on ch2"

    def test_separate_agents(self, mesh):
        mem_a = ConversationMemory(mesh.context, "agent_a")
        mem_b = ConversationMemory(mesh.context, "agent_b")
        mem_a.append_turn("from a", "to a")
        assert mem_b.get_history() == []
        assert len(mem_a.get_history()) == 2

    def test_context_key_format(self, mesh):
        mem = ConversationMemory(mesh.context, "myagent", channel="support")
        assert mem.context_key == "_conversation:myagent:support"


class TestLLMHandlerWithMemory:
    def test_handler_stores_history(self, mesh):
        provider = MockProvider()
        handler = mesh._make_llm_handler(provider, "You are helpful.", "test_agent")

        msg1 = Message(type=MessageType.REQUEST, sender="user", content="hello")
        result1 = handler(msg1)
        assert result1["response"] == "mock response"

        msg2 = Message(type=MessageType.REQUEST, sender="user", content="follow up")
        result2 = handler(msg2)

        # Second call should include history from first turn
        second_call_messages = provider.calls[1]
        # system + user1 + assistant1 + user2 = 4 messages
        assert len(second_call_messages) == 4
        assert second_call_messages[0]["role"] == "system"
        assert second_call_messages[1]["role"] == "user"
        assert second_call_messages[1]["content"] == "hello"
        assert second_call_messages[2]["role"] == "assistant"
        assert second_call_messages[2]["content"] == "mock response"
        assert second_call_messages[3]["role"] == "user"
        assert second_call_messages[3]["content"] == "follow up"

    def test_handler_passes_history_to_provider(self, mesh):
        provider = MockProvider()
        handler = mesh._make_llm_handler(provider, "system prompt", "test_agent")

        # First call — no history yet
        msg = Message(type=MessageType.REQUEST, sender="user", content="first")
        handler(msg)

        first_call = provider.calls[0]
        assert len(first_call) == 2  # system + user
        assert first_call[0] == {"role": "system", "content": "system prompt"}
        assert first_call[1] == {"role": "user", "content": "first"}
