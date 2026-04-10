"""Multi-turn LLM handler integration tests.

Verifies that conversation history accumulates correctly across 3+ turns,
context metadata is appended to user messages, and truncation works under
the handler (not just ConversationMemory directly).
"""

from __future__ import annotations

import threading

import pytest

from meshwork.models import Message
from meshwork.providers import ProviderBase
from meshwork.types import MessageType


class RecordingProvider(ProviderBase):
    """Records every call and returns turn-numbered responses."""

    def __init__(self):
        self.calls: list[list[dict]] = []
        self._lock = threading.Lock()
        self._counter = 0

    def complete(self, messages, **kwargs):
        with self._lock:
            self._counter += 1
            n = self._counter
        self.calls.append(list(messages))
        return f"response_{n}"


class TestMultiTurnAccumulation:
    """Handler accumulates full conversation history across 3+ turns."""

    def test_three_turn_history_builds_correctly(self, mesh):
        provider = RecordingProvider()
        handler = mesh._make_llm_handler(provider, "system", "agent")

        for i in range(1, 4):
            msg = Message(type=MessageType.REQUEST, sender="user", content=f"turn_{i}")
            handler(msg)

        # Handler appends turn AFTER the LLM call, so:
        # Call 1: system + [] + user1 = 2
        # Call 2: system + [user1, asst1] + user2 = 4
        # Call 3: system + [user1, asst1, user2, asst2] + user3 = 6
        third_call = provider.calls[2]
        assert len(third_call) == 6
        assert third_call[0] == {"role": "system", "content": "system"}
        assert third_call[1]["content"] == "turn_1"
        assert third_call[2]["content"] == "response_1"
        assert third_call[3]["content"] == "turn_2"
        assert third_call[4]["content"] == "response_2"
        assert third_call[5]["content"] == "turn_3"
        assert third_call[5]["role"] == "user"

    def test_five_turns_all_present(self, mesh):
        provider = RecordingProvider()
        handler = mesh._make_llm_handler(provider, "sys", "agent")

        for i in range(1, 6):
            handler(Message(type=MessageType.REQUEST, sender="u", content=f"q{i}"))

        # Call 5: system + 4 prior turns (8 entries) + current user = 10
        fifth_call = provider.calls[4]
        assert len(fifth_call) == 10
        assert fifth_call[0]["role"] == "system"
        # Verify alternating user/assistant pattern
        for j in range(1, 9, 2):
            assert fifth_call[j]["role"] == "user"
            assert fifth_call[j + 1]["role"] == "assistant"
        assert fifth_call[9]["role"] == "user"
        assert fifth_call[9]["content"] == "q5"


class TestContextInMessage:
    """Message context dict is appended to user content."""

    def test_context_appended_to_user_message(self, mesh):
        provider = RecordingProvider()
        handler = mesh._make_llm_handler(provider, "sys", "agent")

        msg = Message(
            type=MessageType.REQUEST, sender="user",
            content="help me",
            context={"customer_id": "c_123", "priority": "high"},
        )
        handler(msg)

        user_msg = provider.calls[0][1]["content"]
        assert "help me" in user_msg
        assert "customer_id" in user_msg
        assert "c_123" in user_msg

    def test_no_context_no_suffix(self, mesh):
        provider = RecordingProvider()
        handler = mesh._make_llm_handler(provider, "sys", "agent")

        msg = Message(type=MessageType.REQUEST, sender="user", content="plain")
        handler(msg)

        assert provider.calls[0][1]["content"] == "plain"


class TestHandlerTruncation:
    """Handler respects max_history through ConversationMemory."""

    def test_old_turns_dropped_at_limit(self, mesh):
        provider = RecordingProvider()
        handler = mesh._make_llm_handler(provider, "sys", "agent", max_history=2)

        for i in range(1, 5):
            handler(Message(type=MessageType.REQUEST, sender="u", content=f"q{i}"))

        # max_history=2 means 4 entries (2 turns). After 4 calls, only turns 3+4 in history.
        # Call 4: system + [q3, r3] (turns 3 history, not yet — after call 3:
        #   history = [q2, r2, q3, r3] (2 turns kept)
        # Call 4: system + [q2, r2, q3, r3] + q4 = 6
        # Wait: max_history=2 means 2 turns = 4 entries.
        # After call 3: history = [q2, r2, q3, r3] (turns 1 dropped, turns 2+3 kept)
        # Call 4: system(1) + history(4) + user(1) = 6
        fourth_call = provider.calls[3]
        assert len(fourth_call) == 6
        # q1/r1 should be gone — first history entry should be q2
        assert fourth_call[1]["content"] == "q2"


class TestConcurrentHandlerCalls:
    """Two threads calling the same handler don't lose turns."""

    def test_concurrent_turns_no_loss(self, mesh):
        provider = RecordingProvider()
        handler = mesh._make_llm_handler(provider, "sys", "agent", max_history=100)

        barrier = threading.Barrier(2)
        errors = []

        def call_n_times(prefix, count):
            try:
                barrier.wait(timeout=5)
                for i in range(count):
                    handler(Message(
                        type=MessageType.REQUEST, sender="u",
                        content=f"{prefix}_{i}",
                    ))
            except Exception as e:
                errors.append(e)

        t1 = threading.Thread(target=call_n_times, args=("a", 5))
        t2 = threading.Thread(target=call_n_times, args=("b", 5))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        assert not errors
        # 10 calls total, each stored as a turn (user + assistant = 2 entries)
        assert len(provider.calls) == 10
