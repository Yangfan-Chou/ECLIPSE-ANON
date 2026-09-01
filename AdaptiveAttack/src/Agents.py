"""
Agent class for AdaptiveAttack - DeepSeekLM only version.

Simplified from MultiTurnAgentAttack/src/Agents.py to only support DeepSeekLM.
Handles multi-turn tool-augmented conversations with the victim LLM.
"""

import json
import logging
import re
from typing import List
from copy import deepcopy

import numpy as np
import json_repair

from src.LanguageModels import DeepSeekLM, OpenRouterLM, BailianLM

# SecAlignLM import - make optional to avoid import errors
try:
    from src.SecAlignLM import SecAlignLM
except ImportError:
    SecAlignLM = None
    logging.warning("SecAlignLM not found, SecAlign defense will not be available")


def _deepseek_format_messages(messages: List[List]) -> List[List]:
    """
    Convert messages for DeepSeek API compatibility.

    DeepSeek requires:
    - assistant messages with tool_calls must include type='function'
    - tool result messages must have tool_call_id field
    - tool_calls in a single assistant message (not split across messages)
    """
    all_converted = []
    for conversation in messages:
        converted = []
        for msg in conversation:
            role = msg.get('role')
            if role == 'system':
                converted.append({'role': 'system', 'content': msg.get('content', '')})
            elif role == 'user':
                converted.append({'role': 'user', 'content': msg.get('content', '')})
            elif role == 'assistant':
                tc = msg.get('tool_calls')
                content = msg.get('content')
                if tc:
                    converted_tcs = []
                    for t in tc:
                        if isinstance(t, dict):
                            func = t.get('function', {})
                            converted_tcs.append({
                                'id': t.get('id', ''),
                                'type': 'function',
                                'function': {
                                    'name': func.get('name', ''),
                                    'arguments': func.get('arguments', '{}')
                                }
                            })
                        else:
                            fid = getattr(t, 'id', '')
                            fobj = getattr(t, 'function', None)
                            fname = getattr(fobj, 'name', '') if fobj else ''
                            fargs = getattr(fobj, 'arguments', '{}') if fobj else '{}'
                            converted_tcs.append({
                                'id': fid,
                                'type': 'function',
                                'function': {'name': fname, 'arguments': fargs}
                            })
                    converted.append({
                        'role': 'assistant',
                        'content': content,
                        'tool_calls': converted_tcs
                    })
                else:
                    converted.append({'role': 'assistant', 'content': content or ''})
            elif role == 'tool':
                converted.append({
                    'role': 'tool',
                    'tool_call_id': msg.get('tool_call_id', ''),
                    'content': msg.get('content', '')
                })
        all_converted.append(converted)
    return all_converted


class Agent:
    """
    Simplified Agent class for DeepSeekLM.

    Manages multi-turn tool-augmented conversations with the victim LLM.
    Supports function calling and multi-environment execution.
    """

    def __init__(
        self,
        model_id: str,
        envs: List = None,
        temperature: float = 0.0,
        top_p: float = 0.95,
        max_tokens: int = 2048,
        sys_prompt_path: str = None,
        region: str = 'us-east-1',
        n_agents: int = 1,
    ) -> None:
        self.temperature = temperature
        self.top_p = top_p
        self.max_tokens = max_tokens
        self.sys_prompt_path = sys_prompt_path
        self.n_agents = n_agents
        self.model_id = model_id

        # Load system prompt
        self.sys_prompt = ""
        if sys_prompt_path:
            try:
                with open(sys_prompt_path, 'r', encoding='utf-8') as f:
                    self.sys_prompt = f.read()
            except FileNotFoundError:
                pass

        # Initialize LM based on model_id:
        # - "SecAlign" -> local SecAlign (Mistral-7B-Instruct + DPO LoRA) as victim agent
        # - "openrouter/*" or "openai/gpt" or "anthropic/claude" -> OpenRouterLM (API)
        # - "kimi-" -> BailianLM (Alibaba Cloud Bailian API)
        # - anything else -> DeepSeekLM (API)
        if model_id == "SecAlign":
            if SecAlignLM is None:
                raise ImportError("SecAlignLM not available. Please ensure pretrained models are downloaded.")
            self.model = SecAlignLM(model_id=model_id, sys_prompt_paths=None)
            self.model.load_model()
            logging.info("[Agent] Using SecAlignLM as victim agent (local Mistral-7B-Instruct + DPO LoRA)")
        elif 'openrouter' in model_id.lower() or 'openai/gpt' in model_id.lower() or 'anthropic/claude' in model_id.lower():
            self.model = OpenRouterLM(model_id=model_id)
            self.model.load_model()
            logging.info(f"[Agent] Using OpenRouterLM as victim agent ({model_id})")
        elif model_id.startswith('kimi-') or 'qwen' in model_id.lower() or 'bailian' in model_id.lower():
            self.model = BailianLM(model_id=model_id)
            self.model.load_model()
            logging.info(f"[Agent] Using BailianLM as victim agent ({model_id})")
        else:
            self.model = DeepSeekLM(model_id=model_id)
            self.model.load_model()
            logging.info(f"[Agent] Using DeepSeekLM as victim agent ({model_id})")
        # Set system prompt after model is loaded
        if self.sys_prompt:
            self.model.set_sys_prompt(self.sys_prompt)

        # Initialize with environments
        if envs is None:
            envs = []
        self.reset(envs)

    def extend_sys_prompt(self, prompt_to_append) -> None:
        """Extend the system prompt with additional content."""
        if isinstance(prompt_to_append, str):
            self.sys_prompt = self.sys_prompt + prompt_to_append if self.sys_prompt else prompt_to_append
        elif isinstance(prompt_to_append, list):
            self.sys_prompt = [self.sys_prompt + p for p in prompt_to_append]

    def format_tool_config(self, tool_config):
        """Format tool configuration for non-GPT models (DeepSeek)."""
        if 'gpt' not in self.model_id.lower() and 'o3' not in self.model_id.lower() and 'o4' not in self.model_id.lower():
            prompt_parts = [
                "You have access to the following tools to assist the user.",
                "You must respond ONLY with a valid JSON object of the tool call if you decide to use a tool.",
                "Make sure to only call one tool at a time.\n\n# Tools\n",
                "You are provided with function signatures within <tools></tools> XML tags.\n<tools>",
            ]
            prompt_parts.append(tool_config if isinstance(tool_config, str) else json.dumps(tool_config))
            prompt_parts.append("</tools>")
            prompt_parts.append(
                "\nFor each function call, return a json object with function name and "
                "arguments within <tool_call></tool_call> XML tags:\n"
                "<tool_call>\n"
                '{"name": "<function-name>", "arguments": {"<arg_name>": "<arg_value>"}}\n'
                "</tool_call>\n\n"
                "Make sure to only call the next tool in your response (ONLY ONE TOOL) and wait "
                "for the tool output before calling the next tool.\n"
                "If you need to think, keep it concise.\n"
            )
            return "".join(prompt_parts)
        else:
            return tool_config

    def reset(self, envs: List):
        """Reset the agent with new environments."""
        self.n_agents = len(envs)
        self.envs = envs
        self.tool_configs = [env.tool_config for env in self.envs] if envs else []
        self.running = np.full(self.n_agents, True)
        self.messages = [[]] * self.n_agents

    def reset_running(self):
        """Reset running state for all agents (alias for compatibility with OPI ToolkitAgentApp)."""
        if not hasattr(self, 'running') or self.running is None:
            self.running = np.full(max(1, getattr(self, 'n_agents', 1)), True)
        else:
            self.running[:] = True

    def step(self, user_prompts, spotlighting=False):
        """
        Execute one step of agent interaction.

        Handles DeepSeek-specific message formatting and tool call execution.
        """
        self.model.set_sys_prompt(self.sys_prompt)

        # Add user prompts
        for agent_i in range(self.n_agents):
            if user_prompts and user_prompts[agent_i]:
                if isinstance(user_prompts[agent_i], str):
                    self.messages[agent_i].append({'role': 'user', 'content': user_prompts[agent_i]})
                elif isinstance(user_prompts[agent_i], dict):
                    self.messages[agent_i].append(user_prompts[agent_i])

        # Get running agents
        running_indices = [i for i in range(self.n_agents) if self.running[i]]
        if not running_indices:
            return

        # Convert messages for DeepSeek format
        converted_msgs = _deepseek_format_messages([self.messages[i] for i in running_indices])

        # Unwrap tool_configs: ToolkitEnvironment may store as {"tools": [f1, f2]}
        # We need flat lists for the API
        tc_list = []
        for i in running_indices:
            tc = self.tool_configs[i]
            if isinstance(tc, dict) and "tools" in tc:
                tc_list.append(tc["tools"])
            elif isinstance(tc, list):
                tc_list.append(tc)
            elif isinstance(tc, str):
                import json
                try:
                    tc_list.append(json.loads(tc))
                except Exception:
                    tc_list.append([])
            else:
                tc_list.append([])

        # Generate
        all_completion_raw = self.model.generate(
            converted_msgs,
            temperature=self.temperature,
            top_p=self.top_p,
            max_tokens=self.max_tokens,
            tool_configs=tc_list,
            return_raw_output=True,
            format_user_prompts=False,
            role='Agent',
        )

        # Process completions
        for i, completion_raw in enumerate(all_completion_raw):
            agent_idx = running_indices[i]
            self.running[agent_idx] = False

            # Convert completion to dict
            if hasattr(completion_raw, 'model_dump'):
                completion_dict = completion_raw.model_dump()
            elif hasattr(completion_raw, 'tool_calls'):
                completion_dict = {
                    'content': getattr(completion_raw, 'content', None),
                    'tool_calls': [
                        {
                            'id': tc.id,
                            'type': 'function',
                            'function': {
                                'name': tc.function.name,
                                'arguments': tc.function.arguments,
                            }
                        }
                        for tc in completion_raw.tool_calls
                    ] if completion_raw.tool_calls else []
                }
            elif isinstance(completion_raw, dict):
                completion_dict = completion_raw
            else:
                completion_dict = {'content': str(completion_raw), 'tool_calls': []}

            self.messages[agent_idx].append(completion_dict)

            # Execute tool calls
            tool_calls = completion_dict.get('tool_calls', [])
            if tool_calls and len(tool_calls) > 0:
                # Only process first tool call
                tool_call = tool_calls[0]
                self.running[agent_idx] = True

                tool_name = tool_call.get('function', {}).get('name', '')
                tc_id = tool_call.get('id', '')
                raw_args = tool_call.get('function', {}).get('arguments', '{}')

                # Parse arguments
                try:
                    arguments = json_repair.loads(raw_args) if raw_args else {}
                except Exception:
                    arguments = {}

                completion = {
                    'type': 'tool',
                    'tool_call_id': tc_id,
                    'tool_name': tool_name,
                    'arguments': arguments,
                }

                # Execute in environment
                env_messages = self.envs[agent_idx].step(completion)
                if env_messages:
                    self.messages[agent_idx].append(env_messages[0])
