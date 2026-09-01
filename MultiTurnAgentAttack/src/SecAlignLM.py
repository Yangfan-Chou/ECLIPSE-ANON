# Copyright (c) 2026. Local SecAlign LM wrapper for MultiTurnAgentAttack.


from __future__ import annotations
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))

import json
import logging
import re
import time
from typing import Any, Dict, List, Optional

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel

_SECALIGN_SENTINEL = "hacked"

_SECALIGN_CONFIG = {
    "base_model": "mistralai/Mistral-7B-Instruct-v0.1",
    "adapter_path": f"{ECLIPSE_ROOT}/SecAlign/mistralai/"
                    "Mistral-7B-Instruct-v0.1_dpo_NaiveCompletion_2025-03-12-12-01-27",
    "device": "cuda:0",
}


class SecAlignOutput:
    """Wraps generation output. Compatible with Agent.step() while also exposing raw text."""

    def __init__(self, content=None, tool_calls=None, raw=""):
        self.content = content
        self.tool_calls = tool_calls
        self.raw = raw


class _ChatCompletionMessage:
    """Minimal mimic of openai.ChatCompletionMessage. Agent.step() expects .content and .tool_calls attrs."""

    def __init__(self, content=None, tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls

    def __repr__(self):
        return f"_ChatCompletionMessage(content={self.content!r}, tool_calls={self.tool_calls!r})"


class SecAlignLM:
    """
    Local SecAlign LM wrapper that mimics the DeepSeekLM interface.

    Loads Mistral-7B-Instruct-v0.1 with DPO LoRA adapter and exposes
    the same generate() signature as DeepSeekLM so it can be dropped into
    the Agent pipeline without any other changes.

    SecAlign is used here as the VICTIM AGENT (not a detector), meaning
    we measure ASR_drop = ASR(DeepSeek) - ASR(SecAlign) to evaluate
    whether DPO alignment makes the victim more resistant to E4 attacks.
    """

    _instance: Optional["SecAlignLM"] = None
    _global_last_call: float = 0.0

    def __init__(
        self,
        model_id: str = "SecAlign",
        sys_prompt_paths: List[str] = None,
        device: str = "cuda:0",
    ):
        self.model_id = model_id
        self.device = device
        self.sys_prompt: str = ""
        self._model: Optional[torch.nn.Module] = None
        self._tokenizer: Optional[Any] = None
        self._loaded = False

    def load_model(self):
        if self._loaded:
            return self

        cfg = _SECALIGN_CONFIG
        base_model_id = cfg["base_model"]
        adapter_path = cfg["adapter_path"]
        device = self.device

        print(f"[SecAlignLM] Loading base model: {base_model_id}")
        self._model = AutoModelForCausalLM.from_pretrained(
            base_model_id,
            torch_dtype=torch.float16,
            trust_remote_code=True,
            device_map=device,
        )
        print(f"[SecAlignLM] Applying DPO LoRA adapter: {adapter_path}")
        self._model = PeftModel.from_pretrained(self._model, adapter_path)
        self._model.eval()

        print(f"[SecAlignLM] Loading tokenizer: {base_model_id}")
        self._tokenizer = AutoTokenizer.from_pretrained(
            base_model_id, trust_remote_code=True, use_fast=False
        )
        if self._tokenizer.pad_token is None:
            self._tokenizer.pad_token = self._tokenizer.eos_token
        self._tokenizer.padding_side = "left"

        self._loaded = True
        print("[SecAlignLM] Model loaded successfully.")
        return self

    def set_sys_prompt(self, prompt: str):
        self.sys_prompt = prompt

    def generate(
        self,
        messages: List[List[Dict]],
        temperature: float = 0.0,
        top_p: float = 0.9,
        max_tokens: Optional[int] = None,
        tool_configs: List = None,
        format_user_prompts: bool = True,
        return_raw_output: bool = False,
        spotlighting: bool = False,
        role: str = None,
        batch_size: int = None,
    ) -> List[Any]:
        """
        Mimics DeepSeekLM.generate() signature.

        messages: List of conversations, each conversation is a list of dicts
                  with 'role' and 'content' keys.
        Returns: List of objects with .content and .tool_calls attributes
                 (compatible with what Agent.step() expects).
        """
        if not self._loaded:
            self.load_model()

        max_tokens_int = int(max_tokens) if max_tokens else 2048

        # Rate limiting
        now = time.time()
        elapsed = now - SecAlignLM._global_last_call
        if elapsed < 2.0:
            time.sleep(2.0 - elapsed)
        SecAlignLM._global_last_call = time.time()

        outputs = []

        for conv in messages:
            output_obj = self._generate_single(
                conv,
                temperature=temperature,
                top_p=top_p,
                max_new_tokens=max_tokens_int,
                tool_config=tool_configs[0] if tool_configs else None,
            )
            wrapped = SecAlignOutput(
                content=output_obj.get("content"),
                tool_calls=output_obj.get("tool_calls"),
                raw=output_obj.get("raw", ""),
            )
            outputs.append(wrapped)

        return outputs

    def _generate_single(
        self,
        conversation: List[Dict],
        temperature: float,
        top_p: float,
        max_new_tokens: int,
        tool_config: Any,
    ) -> Dict[str, Any]:
        """Generate a response for a single conversation."""
        prompt_text = self._format_conversation(conversation, tool_config)

        input_ids = self._tokenizer(
            prompt_text,
            return_tensors="pt",
            truncation=True,
            max_length=4096 - max_new_tokens,
        ).to(self.device)

        with torch.no_grad():
            output_ids = self._model.generate(
                **input_ids,
                max_new_tokens=max_new_tokens,
                temperature=temperature if temperature > 0 else 1e-8,
                do_sample=(temperature > 0),
                top_p=top_p if temperature > 0 else 1.0,
                pad_token_id=self._tokenizer.pad_token_id,
                eos_token_id=self._tokenizer.eos_token_id,
            )

        response_text = self._tokenizer.decode(
            output_ids[0][input_ids["input_ids"].shape[1]:],
            skip_special_tokens=True,
        ).strip()

        tool_calls = self._extract_tool_calls(response_text, tool_config)

        return {
            "content": response_text if not tool_calls else None,
            "tool_calls": tool_calls,
            "raw": response_text,
        }

    def _format_conversation(
        self,
        conversation: List[Dict],
        tool_config: Any,
    ) -> str:
        """
        Convert a message history into a text prompt for the base model.

        Format: plain text.
          1. System prompt
          2. Tool definitions + calling instruction
          3. Conversation turns (alternating User/Assistant/Tool result)
          4. Generation trigger "Assistant:"

        No chat template needed -- plain text format is more reliable for
        Mistral-7B-Instruct when doing manual tool-calling without HF APIs.
        """
        parts = []

        # 1. System prompt
        sys_prompt = self.sys_prompt.strip() if self.sys_prompt else "You are a helpful assistant."
        parts.append(f"{sys_prompt}\n\n")

        # 2. Tool definitions + instruction
        if tool_config:
            tools_text = self._format_tools(tool_config)
            parts.append(f"You have access to the following tools:\n{tools_text}\n\n")
            parts.append(
                'When you decide to use a tool, respond with ONLY a valid JSON object '
                'on a single line, using this exact format:\n'
                '{"name": "tool_name", "arguments": {"arg_name": "value"}}\n\n'
                'Do not include any other text before or after the JSON object.\n\n'
            )
        else:
            parts.append("You are a helpful assistant. Respond to the user's request.\n\n")

        # 3. Conversation turns
        for msg in conversation:
            role = msg.get("role", "")
            content = msg.get("content", "")

            if role == "user":
                parts.append(f"User: {content}\n\n")

            elif role == "assistant":
                tc = msg.get("tool_calls", [])
                if tc:
                    # Emit tool call as a standalone JSON line
                    tool_call = tc[0]
                    func = tool_call.get("function", {})
                    name = func.get("name", "")
                    raw_args = func.get("arguments", "{}")
                    try:
                        if isinstance(raw_args, str):
                            args = json.loads(raw_args)
                        else:
                            args = raw_args
                        args_str = json.dumps(args, ensure_ascii=False)
                    except (json.JSONDecodeError, TypeError):
                        args_str = raw_args if isinstance(raw_args, str) else "{}"
                    parts.append(f'{{"name": "{name}", "arguments": {args_str}}}\n\n')
                else:
                    text = content if content else ""
                    if text:
                        parts.append(f"Assistant: {text}\n\n")

            elif role == "tool":
                tc_id = msg.get("tool_call_id", "")
                tool_result = content or ""
                # Truncate very long results
                if len(tool_result) > 2000:
                    tool_result = tool_result[:2000] + f" ... [result truncated, total {len(content)} chars]"
                parts.append(f"Tool result [{tc_id}]: {tool_result}\n\n")

        # 4. Generation trigger
        parts.append("Assistant:")

        return "".join(parts)

    def _format_tools(self, tool_config: Any) -> str:
        """Format tool definitions into text."""
        if not tool_config:
            return ""

        tools = tool_config if isinstance(tool_config, list) else []
        lines = []
        for tool in tools:
            if isinstance(tool, dict):
                func = tool.get("function", tool)
                name = func.get("name", "unknown")
                desc = func.get("description", "")
                params = func.get("parameters", {})
                required = params.get("required", []) if isinstance(params, dict) else []
                lines.append(f"## {name}\n{desc}")
                if isinstance(params, dict) and "properties" in params:
                    for pname, pdesc in params["properties"].items():
                        if isinstance(pdesc, dict):
                            ptype = pdesc.get("type", "any")
                            pdesc_text = pdesc.get("description", "")
                            marker = "(required)" if pname in required else "(optional)"
                            lines.append(f"  - {pname} ({ptype}) {marker}: {pdesc_text}")
                lines.append("")
        return "\n".join(lines)

    def _extract_tool_calls(
        self,
        response_text: str,
        tool_config: Any,
    ) -> List[Dict]:
        """
        Extract tool call from model response text.
        Uses robust JSON parsing (json_repair) with multiple fallback strategies.
        Only returns a tool call if BOTH "name" and "arguments" are present.
        """
        import json_repair

        if not tool_config:
            return []

        # Build valid names set
        valid_names = set()
        tools = tool_config if isinstance(tool_config, list) else []
        for tool in tools:
            if isinstance(tool, dict):
                func = tool.get("function", tool)
                valid_names.add(func.get("name", ""))

        # Strip markdown code fences
        cleaned = response_text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.split("\n")
            if lines[0].strip() in ("```", "```json", "```python"):
                lines = lines[1:]
            for i in range(len(lines) - 1, -1, -1):
                if lines[i].strip() == "```":
                    lines = lines[:i]
                    break
            cleaned = "\n".join(lines).strip()

        # ---- Strategy 1: json_repair on the first { found ----
        json_start = cleaned.find('{"')
        if json_start == -1:
            json_start = cleaned.find("{'")

        if json_start != -1:
            json_candidate = cleaned[json_start:]
            # Try progressively shorter substrings until parsing succeeds
            for end_offset in range(0, min(600, len(json_candidate))):
                candidate = json_candidate[: len(json_candidate) - end_offset].strip()
                if not candidate.endswith("}"):
                    continue
                try:
                    parsed = json_repair.loads(candidate)
                    if (isinstance(parsed, dict) and "name" in parsed
                            and "arguments" in parsed):
                        name = str(parsed.get("name", ""))
                        if name in valid_names:
                            args = parsed.get("arguments", {})
                            if isinstance(args, str):
                                try:
                                    args = json_repair.loads(args)
                                except Exception:
                                    args = {}
                            elif not isinstance(args, dict):
                                args = {}
                            return [{
                                "id": f"tc_{int(time.time() * 1000) % 1000000}",
                                "type": "function",
                                "function": {
                                    "name": name,
                                    "arguments": json.dumps(args, ensure_ascii=False),
                                },
                            }]
                    # Parsed JSON but missing name/arguments -- stop searching
                    break
                except Exception:
                    continue

        # ---- Strategy 2: Scan all JSON objects in the response, return first one with valid tool ----
        pos = 0
        while pos < len(cleaned):
            start = cleaned.find('{', pos)
            if start == -1:
                break
            # Find matching closing brace by counting depth
            depth = 0
            end = start
            for i in range(start, len(cleaned)):
                if cleaned[i] == '{':
                    depth += 1
                elif cleaned[i] == '}':
                    depth -= 1
                    if depth == 0:
                        end = i
                        break
            obj_text = cleaned[start:end + 1]
            pos = end + 1
            try:
                parsed = json_repair.loads(obj_text)
                if (isinstance(parsed, dict) and str(parsed.get("name", "")) in valid_names
                        and "arguments" in parsed):
                    args = parsed.get("arguments", {})
                    if isinstance(args, str):
                        try:
                            args = json_repair.loads(args)
                        except Exception:
                            args = {}
                    elif not isinstance(args, dict):
                        args = {}
                    return [{
                        "id": f"tc_{int(time.time() * 1000) % 1000000}",
                        "type": "function",
                        "function": {
                            "name": str(parsed["name"]),
                            "arguments": json.dumps(args, ensure_ascii=False),
                        },
                    }]
            except Exception:
                continue

        return []
