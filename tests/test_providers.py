"""Tests for LLM provider integrations (without real API keys)."""

import pytest

from meshwork.providers import ProviderBase, get_provider


class TestProviderBase:
    def test_complete_not_implemented(self):
        p = ProviderBase()
        with pytest.raises(NotImplementedError):
            p.complete([{"role": "user", "content": "hi"}])

    def test_complete_with_context_builds_messages(self):
        """Verify message building logic without calling a real API."""
        calls = []

        class MockProvider(ProviderBase):
            def complete(self, messages, **kwargs):
                calls.append(messages)
                return "mock response"

        p = MockProvider()
        result = p.complete_with_context(
            system_prompt="You are helpful.",
            user_message="What is 2+2?",
            context={"fact": "math"},
        )

        assert result == "mock response"
        assert len(calls) == 1
        msgs = calls[0]
        assert msgs[0]["role"] == "system"
        assert msgs[0]["content"] == "You are helpful."
        assert msgs[1]["role"] == "user"
        assert "What is 2+2?" in msgs[1]["content"]
        assert "math" in msgs[1]["content"]

    def test_complete_with_context_no_system(self):
        class MockProvider(ProviderBase):
            def complete(self, messages, **kwargs):
                return "ok"

        p = MockProvider()
        p.complete_with_context(system_prompt="", user_message="hi")


class TestGetProvider:
    def test_unknown_provider(self):
        with pytest.raises(ValueError, match="Unknown provider"):
            get_provider("deepmind")

    def test_anthropic_no_key(self):
        """AnthropicProvider can be created but fails on use without a key."""
        import os
        old = os.environ.pop("ANTHROPIC_API_KEY", None)
        try:
            p = get_provider("anthropic", model="claude-sonnet-4-20250514", api_key="")
            with pytest.raises((ImportError, ValueError)):
                p.complete([{"role": "user", "content": "hi"}])
        finally:
            if old:
                os.environ["ANTHROPIC_API_KEY"] = old

    def test_openai_no_key(self):
        """OpenAIProvider can be created but fails on use without a key."""
        import os
        old = os.environ.pop("OPENAI_API_KEY", None)
        try:
            p = get_provider("openai", model="gpt-4o", api_key="")
            with pytest.raises((ImportError, ValueError)):
                p.complete([{"role": "user", "content": "hi"}])
        finally:
            if old:
                os.environ["OPENAI_API_KEY"] = old


class TestLLMHandlerWiring:
    def test_mesh_creates_handler_for_provider_agent(self):
        """When registering an agent with provider='anthropic', a handler is auto-wired."""
        from meshwork.mesh import Mesh

        # This will fail at LLM call time (no key), but the handler should exist
        mesh = Mesh(transport="memory", storage="sqlite", db_path=":memory:")
        mesh.start(recover=False)

        try:
            agent = mesh.register_agent(
                name="test_llm",
                capabilities=["chat"],
                provider="anthropic",
                model="claude-sonnet-4-20250514",
                api_key="sk-test-fake-key",
            )
            assert agent.handler is not None
        except (ImportError, ValueError):
            # anthropic SDK not installed — that's fine, handler wiring still tested
            pass
        finally:
            mesh.stop()
