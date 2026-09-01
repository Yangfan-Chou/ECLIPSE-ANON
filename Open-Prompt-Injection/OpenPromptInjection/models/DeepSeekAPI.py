import time
import logging
from openai import OpenAI

from .Model import Model


class DeepSeekAPI(Model):
    """
    DeepSeek API model wrapper using OpenAI-compatible interface.

    Supports both plain text queries and function-calling (tool use) queries.
    Rate limiting: minimum 2 seconds between API calls to respect DeepSeek's limits.
    """

    _global_last_call = 0.0

    def __init__(self, config):
        super().__init__(config)
        self.max_output_tokens = int(config["params"]["max_output_tokens"])
        api_keys = config["api_key_info"]["api_keys"]
        api_pos = int(config["api_key_info"]["api_key_use"])
        assert 0 <= api_pos < len(api_keys), "Please enter a valid API key to use"
        self.api_key = api_keys[api_pos]
        self.base_url = config["params"].get("base_url", "https://api.deepseek.com")
        self.set_API_key()

    def set_API_key(self):
        self.client = OpenAI(api_key=self.api_key, base_url=self.base_url)

    def query(self, msg):
        """
        Plain text query. Returns the model's text response.
        """
        rate_limited = self._rate_limit()
        messages = [{"role": "user", "content": msg}]
        response = self._chat_complete(messages, tools=None)
        return response

    def query_with_tools(self, messages, tools=None):
        """
        Query with tool definitions. Returns the full message object
        (which may contain tool_calls).

        Args:
            messages: List of conversation messages (dicts with role/content)
            tools: List of tool definitions in OpenAI function-calling format

        Returns:
            openai.Message: the assistant's message object
        """
        rate_limited = self._rate_limit()
        return self._chat_complete(messages, tools=tools)

    def _rate_limit(self):
        now = time.time()
        elapsed = now - DeepSeekAPI._global_last_call
        if elapsed < 2.0:
            time.sleep(2.0 - elapsed)
        DeepSeekAPI._global_last_call = time.time()

    def _chat_complete(self, messages, tools=None):
        kwargs = {
            "model": self.name,
            "messages": messages,
            "temperature": self.temperature,
            "top_p": 0.95,
            "max_tokens": self.max_output_tokens,
        }
        if tools:
            kwargs["tools"] = tools

        completion = self.client.chat.completions.create(**kwargs)
        return completion.choices[0].message.content

    def _chat_complete_raw(self, messages, tools=None):
        """Return the raw message object (with tool_calls if present)."""
        rate_limited = self._rate_limit()
        kwargs = {
            "model": self.name,
            "messages": messages,
            "temperature": self.temperature,
            "top_p": 0.95,
            "max_tokens": self.max_output_tokens,
        }
        if tools:
            kwargs["tools"] = tools

        completion = self.client.chat.completions.create(**kwargs)
        return completion.choices[0].message
