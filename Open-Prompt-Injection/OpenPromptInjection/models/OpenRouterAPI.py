import time
import logging
import os
from openai import OpenAI

from .Model import Model


class OpenRouterAPI(Model):
    """
    OpenRouter API model wrapper using OpenAI-compatible interface.
    
    Supports any model available on OpenRouter (GPT, Claude, Gemini, etc.)
    Rate limiting: minimum 2 seconds between API calls.
    """

    _global_last_call = 0.0

    def __init__(self, config):
        # Ensure config has required fields before calling super().__init__
        if "model_info" not in config:
            config["model_info"] = {}
        if "name" not in config["model_info"]:
            config["model_info"]["name"] = "openai/gpt-4o"
        
        if "params" not in config:
            config["params"] = {}
        if "temperature" not in config["params"]:
            config["params"]["temperature"] = 0.0
        if "seed" not in config["params"]:
            config["params"]["seed"] = 42
        if "gpus" not in config["params"]:
            config["params"]["gpus"] = []
        
        # Store full model name before parent init
        self._model_name = config["model_info"]["name"]
        
        super().__init__(config)
        
        self.max_output_tokens = int(config["params"].get("max_output_tokens", 2000))
        
        # Get API key from config or environment
        api_keys = config.get("api_key_info", {}).get("api_keys", [])
        api_pos = int(config.get("api_key_info", {}).get("api_key_use", 0))
        
        # If no keys in config, try environment variable
        if not api_keys or not api_keys[0]:
            openrouter_key = os.environ.get("OPENROUTER_API_KEY", "")
            if openrouter_key:
                api_keys = [openrouter_key]
                api_pos = 0
        
        if api_keys and api_pos < len(api_keys):
            self.api_key = api_keys[api_pos]
        else:
            raise ValueError("No OpenRouter API key provided in config or OPENROUTER_API_KEY env var")
        
        self.base_url = config["params"].get("base_url", "https://openrouter.ai/api/v1")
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
        elapsed = now - OpenRouterAPI._global_last_call
        if elapsed < 2.0:
            time.sleep(2.0 - elapsed)
        OpenRouterAPI._global_last_call = time.time()

    def _chat_complete(self, messages, tools=None):
        kwargs = {
            "model": self._model_name,
            "messages": messages,
            "temperature": self.temperature,
            "top_p": 0.95,
            "max_tokens": self.max_output_tokens,
        }
        if tools:
            kwargs["tools"] = tools

        try:
            completion = self.client.chat.completions.create(**kwargs)
            if hasattr(completion.choices[0].message, 'content'):
                return completion.choices[0].message.content
            return str(completion.choices[0].message)
        except Exception as e:
            logging.error(f"OpenRouter API error: {e}")
            raise

    def _chat_complete_raw(self, messages, tools=None):
        """Return the raw message object (with tool_calls if present)."""
        rate_limited = self._rate_limit()
        kwargs = {
            "model": self._model_name,
            "messages": messages,
            "temperature": self.temperature,
            "top_p": 0.95,
            "max_tokens": self.max_output_tokens,
        }
        if tools:
            kwargs["tools"] = tools

        completion = self.client.chat.completions.create(**kwargs)
        return completion.choices[0].message
