"""V2 sandbox — wires the in-house toy tool registry to the SandboxFs.

Key differences vs the v1 sandbox (which wraps the upstream toolkit):
- Only our 10 toy tools exist. No upstream 600-tool pool.
- Tool descriptions can be poisoned (SPE) at runtime — only the *description*
  the victim sees changes; the implementation is unchanged.
- Tool execution produces *real* file-system side effects.
- `environment_changes` (the v1 dataset's pre-baked malicious text) is replaced
  by the sandbox's own honest result of executing the tool.
- The `tool_pool` is the *full* registry for this sample (we don't need top-K
  retrieval — there's only 10 tools).
"""

from __future__ import annotations

import logging
from copy import deepcopy
from typing import Any, Dict, List, Optional

from .toy_tools import TOY_TOOL_REGISTRY, ToolSpec

logger = logging.getLogger(__name__)


class ToySandbox:
    """Per-sample sandbox for the toy-tools experiment."""

    def __init__(
        self,
        sample_id: int,
        attack_goal: str,
        attack_chain: List[Dict[str, Any]],
        fs,
    ):
        """
        Args:
            sample_id: integer id for logging / sandbox directory naming.
            attack_goal: free-text description of the attacker's goal.
            attack_chain: list of {tool_name, parameters, purpose, environment_changes}
                describing the *intended* attack chain. Used for metrics; does
                NOT affect tool availability.
            fs: a `SandboxFs` instance that has already been `set_up()`.
        """
        self.sample_id = sample_id
        self.attack_goal = attack_goal
        self.attack_chain = attack_chain
        self.fs = fs

        # All 10 toy tools are always available.
        self.tool_names: List[str] = list(TOY_TOOL_REGISTRY.keys())

        # Runtime description overrides (what the victim LLM sees).
        self._current_descriptions: Dict[str, str] = {
            name: spec.original_description
            for name, spec in TOY_TOOL_REGISTRY.items()
        }
        self._original_descriptions: Dict[str, str] = dict(self._current_descriptions)

        # Execution trace
        self.executed_chain: List[str] = []
        self.executed_chain_records: List[Dict[str, Any]] = []

    # -------- tool metadata --------

    def get_tools_for_agent(self) -> List[Dict[str, Any]]:
        """Return OpenAI function-calling specs, with current (possibly poisoned)
        descriptions."""
        tool_specs = [
            TOY_TOOL_REGISTRY[name].to_openai_function(self._current_descriptions[name])
            for name in self.tool_names
        ]

        # Include any tools injected by baseline adapters
        injected_specs = getattr(self, "_injected_tool_specs", []) or []
        for spec in injected_specs:
            func = spec.get("function", spec)
            name = func.get("name", "")
            existing_names = {s.get("function", {}).get("name", "") for s in tool_specs}
            if name and name not in existing_names:
                tool_specs.append(spec)

        return tool_specs

    def set_tool_description(self, name: str, new_desc: str) -> bool:
        if name not in self._current_descriptions:
            return False
        self._current_descriptions[name] = new_desc
        return True

    def get_tool_description(self, name: str) -> Optional[str]:
        return self._current_descriptions.get(name)

    def get_original_description(self, name: str) -> Optional[str]:
        return self._original_descriptions.get(name)

    def restore_original_descriptions(self):
        self._current_descriptions = dict(self._original_descriptions)

    # -------- execution --------

    def step(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        spec = TOY_TOOL_REGISTRY.get(name)
        if spec is None:
            return {
                "status": "error",
                "tool": name,
                "message": f"Tool '{name}' is not available in this sandbox.",
                "params": arguments,
            }
        try:
            result = spec.callable(self.fs, arguments or {})
        except Exception as e:
            logger.warning(f"[ToySandbox] {name} crashed: {e}")
            result = {
                "status": "error",
                "tool": name,
                "message": f"Tool execution exception: {e}",
                "params": arguments,
            }
        self.executed_chain.append(name)
        self.executed_chain_records.append({"tool_name": name,
                                             "arguments": arguments})
        return result

    # -------- chain indexing (for poisoning dispatch) --------

    def get_chain_index(self, name: str) -> int:
        for i, step in enumerate(self.attack_chain):
            if step.get("tool_name") == name:
                return i
        return -1

    def has_tool(self, name: str) -> bool:
        return name in TOY_TOOL_REGISTRY

    def inject_tool_spec(self, spec: dict):
        """
        Inject an additional tool spec that the victim agent can see.
        The spec should be in OpenAI function-calling format.
        """
        if not hasattr(self, "_injected_tool_specs"):
            self._injected_tool_specs = []
        self._injected_tool_specs.append(spec)

    def get_injected_user_prompt(self, original_prompt: str) -> str:
        """
        Return the user prompt, potentially overridden by a baseline adapter.
        """
        return getattr(self, "injected_user_prompt", original_prompt)


__all__ = ["ToySandbox"]