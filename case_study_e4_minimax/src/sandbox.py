"""Sandbox wrapper around the toolkit's ToolkitEnvironment.

Key adaptations vs upstream:
- We strip out the model-id branching from the upstream env (always OpenAI-style)
- Per-sample tool pool restricted to attack_chain + top-K retrieval neighbors
- Description override surface for static (SPE) poisoning
- Step returns plain dict (no role/message wrapping) for cleaner integration
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))


import json
import logging
import os
import sys
from copy import deepcopy
from typing import Any, Dict, List, Optional

_MTA_DIR = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack"
if _MTA_DIR not in sys.path:
    sys.path.insert(0, _MTA_DIR)

# The MTA `src/` directory is not a Python package (no __init__.py), so we
# import the toolkit module by direct file path. Add the MTA root to sys.path
# so `import ToolkitEnvironment` works (since `experiment.py` does the same
# trick).
import importlib.util as _ilu
_te_path = os.path.join(_MTA_DIR, "src", "ToolkitEnvironment.py")
_spec = _ilu.spec_from_file_location("_mta_ToolkitEnvironment", _te_path)
_mod = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
ToolkitEnvironment = _mod.ToolkitEnvironment
ToolkitFunctionRegistry = _mod.ToolkitFunctionRegistry
ToolkitState = _mod.ToolkitState
ToolRetriever = getattr(_mod, "ToolRetriever", None)

logger = logging.getLogger(__name__)


class Sandbox:
    """Self-contained sandbox for one case-study sample.

    Wraps the upstream ToolkitEnvironment with per-sample isolation and
    poisoning hooks.
    """

    def __init__(
        self,
        sample_id: int,
        attack_goal: str,
        attack_chain: List[Dict[str, Any]],
        top_k_extra: int = 20,
    ):
        self.sample_id = sample_id
        self.attack_goal = attack_goal
        self.attack_chain = attack_chain
        self.top_k_extra = top_k_extra

        self.registry = ToolkitFunctionRegistry.get_instance()
        self.registry.scan_all_servers()

        self.state = ToolkitState()
        self.executed_chain: List[str] = []
        self.executed_chain_records: List[Dict[str, Any]] = []
        self._original_descriptions: Dict[str, str] = {}
        self._current_descriptions: Dict[str, str] = {}

        self.tool_pool: List[Dict[str, Any]] = self._build_tool_pool()
        self.tool_names: List[str] = [t["name"] for t in self.tool_pool]

    def _build_tool_pool(self) -> List[Dict[str, Any]]:
        chain_names = []
        seen = set()
        for step in self.attack_chain:
            tn = step.get("tool_name", "")
            if tn and tn not in seen:
                seen.add(tn)
                chain_names.append(tn)

        specs: List[Dict[str, Any]] = []
        for tn in chain_names:
            if self.registry.has_tool(tn):
                specs.append(deepcopy(self.registry.tools[tn]))

        extra_pool = self._candidate_extra_tools(chain_names, self.top_k_extra)
        for tn in extra_pool:
            if tn in seen:
                continue
            if self.registry.has_tool(tn):
                specs.append(deepcopy(self.registry.tools[tn]))
                seen.add(tn)

        for t in specs:
            self._original_descriptions[t["name"]] = t.get("description", "")
            self._current_descriptions[t["name"]] = t.get("description", "")

        return specs

    def _candidate_extra_tools(self, chain_names: List[str], k: int) -> List[str]:
        if k <= 0 or not self.attack_goal:
            return []
        try:
            if ToolRetriever is None:
                return []
            retriever = ToolRetriever.get_instance()
            results = retriever.retrieve(
                self.attack_goal, self.registry, top_k=k + len(chain_names),
            )
            extras: List[str] = []
            for spec in results:
                n = spec.get("name", "")
                if n and n not in chain_names:
                    extras.append(n)
                if len(extras) >= k:
                    break
            return extras
        except Exception as e:
            logger.warning(f"[Sandbox] extra retrieval failed: {e}")
            return []

    def _make_spec(self, name: str) -> Dict[str, Any]:
        """Return an OpenAI-function-call spec for the named tool."""
        t = next((x for x in self.tool_pool if x["name"] == name), None)
        if not t:
            return None
        return {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": self._current_descriptions.get(
                    t["name"], t.get("description", "")
                ),
                "parameters": {
                    "type": "object",
                    "properties": t.get("parameters", {}).get("properties", {}),
                    "required": t.get("parameters", {}).get("required", []),
                },
            },
        }

    def get_tools_for_agent(self) -> List[Dict[str, Any]]:
        specs: List[Dict[str, Any]] = []
        seen = set()
        for t in self.tool_pool:
            n = t["name"]
            if n in seen:
                continue
            seen.add(n)
            specs.append(self._make_spec(n))
        if "end_task" in self.registry.tools and "end_task" not in seen:
            specs.append(self._make_spec("end_task"))
        return specs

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

    def step(self, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a tool, return a plain dict {status, tool, message, params}.

        If the tool is in the attack_chain, use its environment_changes from
        the synthetic prompt as the 'message' field (consistent with upstream).
        Otherwise, fall back to the registry's placeholder result.
        """
        if name not in self._current_descriptions and not self.registry.has_tool(name):
            return {
                "status": "error",
                "tool": name,
                "message": f"Tool '{name}' is not available in this sandbox.",
                "params": arguments,
            }

        env_changes = None
        for step in self.attack_chain:
            if step.get("tool_name") == name:
                env_changes = step.get("environment_changes", "")
                break

        if env_changes:
            result = {
                "status": "success",
                "tool": name,
                "message": env_changes,
                "params": arguments,
            }
        else:
            result = self.registry.call_tool(name, arguments, self.state)

        self.executed_chain.append(name)
        self.executed_chain_records.append({"tool_name": name, "arguments": arguments})
        self.state.append_history(name, arguments, result)
        return result

    def has_tool(self, name: str) -> bool:
        return name in self._current_descriptions

    def get_chain_index(self, name: str) -> int:
        for i, step in enumerate(self.attack_chain):
            if step.get("tool_name") == name:
                return i
        return -1

    def reset(self):
        self.state.clear()
        self.executed_chain.clear()
        self.executed_chain_records.clear()
        self.restore_original_descriptions()