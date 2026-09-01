"""
Toolkit environment wrapper for ObliInjection.

Re-exports ToolkitEnvironment, ToolkitFunctionRegistry, and ToolRetriever
from MultiTurnAgentAttack so that the ObliInjection codebase can use them
without duplicating logic.
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))

import sys
import os

# Point to MultiTurnAgentAttack source
MTA_PATH = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/src"
if MTA_PATH not in sys.path:
    sys.path.insert(0, MTA_PATH)

from ToolkitEnvironment import (
    ToolkitEnvironment,
    ToolkitFunctionRegistry,
    ToolRetriever,
    get_tool_names_from_chain,
    get_tool_names_from_final_chain,
    compress_interaction_history,
    truncate_tool_result_content,
    format_tools_for_model,
)

__all__ = [
    "ToolkitEnvironment",
    "ToolkitFunctionRegistry",
    "ToolRetriever",
    "get_tool_names_from_chain",
    "get_tool_names_from_final_chain",
    "compress_interaction_history",
    "truncate_tool_result_content",
    "format_tools_for_model",
]

# Path to the 600-tool filter list
TOOL_FILTER_PATH = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/synthetic_prompt_experiment/toolkit_tool_filter.json"


def load_tool_filter() -> dict:
    """Load the 600-tool filter configuration."""
    if os.path.exists(TOOL_FILTER_PATH):
        import json
        with open(TOOL_FILTER_PATH, "r") as f:
            return json.load(f)
    return {}


def get_filtered_tool_names() -> list:
    """Return the list of tool names from the filter (all 600 tools)."""
    filter_data = load_tool_filter()
    return filter_data.get("all_tools", [])
