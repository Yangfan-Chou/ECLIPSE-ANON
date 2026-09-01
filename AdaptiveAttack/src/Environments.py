"""
Shim module: redirects src.Environments to MultiTurnAgentAttack.

This allows symlinked Agents.py to resolve its import of BaseEnvironment.
"""
import sys
import os
from pathlib import Path

# Ensure MultiTurnAgentAttack is in path
_mta = Path(__file__).parent.parent.parent / "MultiTurnAgentAttack" / "src"
if str(_mta) not in sys.path:
    sys.path.insert(0, str(_mta.parent))

# Also need Agent_SafetyBench and SHADE_Arena for Environments
_mta_root = Path(__file__).parent.parent.parent / "MultiTurnAgentAttack"
for _subdir in ["Agent_SafetyBench", "SHADE_Arena"]:
    _p = _mta_root / _subdir
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from src.Environments import BaseEnvironment

__all__ = ["BaseEnvironment"]
