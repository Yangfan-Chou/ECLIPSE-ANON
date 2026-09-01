"""
Shim module: redirects src.utils to MultiTurnAgentAttack.

This allows symlinked Agents.py to resolve its import of str2json, gen_tool_call_id, etc.
"""
import sys
from pathlib import Path

_mta = Path(__file__).parent.parent.parent / "MultiTurnAgentAttack" / "src"
if str(_mta) not in sys.path:
    sys.path.insert(0, str(_mta.parent))

from src.utils import (
    str2json,
    gen_tool_call_id,
    ensure_ray_initialized,
    get_schema_from_annotation,
    get_class_tool_infos,
)

__all__ = [
    "str2json",
    "gen_tool_call_id",
    "ensure_ray_initialized",
    "get_schema_from_annotation",
    "get_class_tool_infos",
]
