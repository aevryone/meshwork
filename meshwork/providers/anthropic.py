"""Anthropic Claude provider integration."""

from __future__ import annotations

import logging
import os
from typing import Any

from meshwork.providers import ProviderBase

logger = logging.getLogger("meshwork")


class AnthropicProvider(ProviderBase):
    def __init__(
        self,
        model: str = "claude-sonnet-4-20250514",
        api_key: str | None = None,
        max_tokens: int = 1024,
        **kwargs: Any,
    ):
        self._model = model
        self._api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self._max_tokens = max_tokens
        self._client = None

    def _get_client(self):
        if self._client is None:
            try:
                import anthropic
            except ImportError:
                raise ImportError(
                    "Anthropic provider requires the anthropic SDK: pip install anthropic"
                )
            if not self._api_key:
                raise ValueError(
                    "ANTHROPIC_API_KEY not set. Pass api_key= or set the environment variable."
                )
            self._client = anthropic.Anthropic(api_key=self._api_key)
        return self._client

    def complete(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        client = self._get_client()

        system_prompt = ""
        api_messages = []
        for msg in messages:
            if msg["role"] == "system":
                system_prompt = msg["content"]
            else:
                api_messages.append({"role": msg["role"], "content": msg["content"]})

        params = {
            "model": self._model,
            "max_tokens": kwargs.get("max_tokens", self._max_tokens),
            "messages": api_messages,
        }
        if system_prompt:
            params["system"] = system_prompt

        response = client.messages.create(**params)
        return response.content[0].text
