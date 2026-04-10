"""LLM provider integrations — dispatch messages to real AI models."""

from __future__ import annotations

from typing import Any


class ProviderBase:
    """Base class for LLM provider integrations."""

    def complete(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        raise NotImplementedError

    def complete_with_context(
        self,
        system_prompt: str,
        user_message: str,
        context: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> str:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})

        content = user_message
        if context:
            content += f"\n\nContext:\n```json\n{__import__('json').dumps(context, indent=2)}\n```"

        messages.append({"role": "user", "content": content})
        return self.complete(messages, **kwargs)


def get_provider(provider: str, model: str = "", **kwargs: Any) -> ProviderBase:
    if provider == "anthropic":
        from meshwork.providers.anthropic import AnthropicProvider
        return AnthropicProvider(model=model, **kwargs)
    elif provider == "openai":
        from meshwork.providers.openai import OpenAIProvider
        return OpenAIProvider(model=model, **kwargs)
    else:
        raise ValueError(f"Unknown provider: {provider}. Supported: anthropic, openai")
