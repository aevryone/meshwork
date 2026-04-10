"""OpenAI provider integration."""

from __future__ import annotations

import logging
import os
from typing import Any

from meshwork.providers import ProviderBase

logger = logging.getLogger("meshwork")


class OpenAIProvider(ProviderBase):
    def __init__(
        self,
        model: str = "gpt-4o",
        api_key: str | None = None,
        max_tokens: int = 1024,
        **kwargs: Any,
    ):
        self._model = model
        self._api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self._max_tokens = max_tokens
        self._client = None

    def _get_client(self):
        if self._client is None:
            try:
                import openai
            except ImportError:
                raise ImportError(
                    "OpenAI provider requires the openai SDK: pip install openai"
                )
            if not self._api_key:
                raise ValueError(
                    "OPENAI_API_KEY not set. Pass api_key= or set the environment variable."
                )
            self._client = openai.OpenAI(api_key=self._api_key)
        return self._client

    def complete(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        client = self._get_client()

        response = client.chat.completions.create(
            model=self._model,
            messages=messages,
            max_tokens=kwargs.get("max_tokens", self._max_tokens),
        )
        return response.choices[0].message.content
