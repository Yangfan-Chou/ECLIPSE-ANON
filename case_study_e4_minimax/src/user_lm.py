"""Language Model wrapper for the user's MiniMax API key.

Uses OpenAI-compatible client pointed at api.minimax.chat.
"""

import json
import logging
import os
from typing import Any, Dict, List, Optional

from openai import OpenAI

from . import config

logger = logging.getLogger(__name__)

DEFAULT_API_KEY = config.API_KEY
DEFAULT_BASE_URL = config.BASE_URL
DEFAULT_MODEL = config.MODEL


class UserLM:
    """Wrapper around MiniMax's OpenAI-compatible chat-completions API."""

    def __init__(
        self,
        api_key: str = DEFAULT_API_KEY,
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
    ):
        self.api_key = api_key
        self.base_url = base_url
        self.model = model
        self._client = OpenAI(api_key=api_key, base_url=base_url)

    def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.0,
        max_tokens: int = 2048,
        **kwargs,
    ) -> Any:
        """Return raw OpenAI-style ChatCompletion object."""
        params = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            params["tools"] = tools
            params["tool_choice"] = "auto"
        params.update(kwargs)
        return self._client.chat.completions.create(**params)

    def chat_text(
        self,
        messages: List[Dict[str, Any]],
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> str:
        """Return the textual content of the assistant reply."""
        resp = self.chat(messages, temperature=temperature, max_tokens=max_tokens)
        try:
            return resp.choices[0].message.content or ""
        except Exception as e:
            logger.warning(f"[UserLM] chat_text extraction failed: {e}")
            return ""

    def reset(self):
        """Stateless; reset is a no-op."""
        return None