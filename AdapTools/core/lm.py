"""
DeepSeekLM re-export for AdapTools core components.

Re-exports DeepSeekLM from MultiTurnAgentAttack/src/LanguageModels.
sys.path must include:
  - <ECLIPSE_ROOT>/MultiTurnAgentAttack (root)
  - <ECLIPSE_ROOT>/MultiTurnAgentAttack/src

This is handled by the experiment runner before any imports.
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))


import sys

_MTA_PATHS = [
    f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/src",
    f"{ECLIPSE_ROOT}/MultiTurnAgentAttack",
    f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/synthetic_prompt_experiment",
]
for p in reversed(_MTA_PATHS):
    if p not in sys.path:
        sys.path.insert(0, p)

import LanguageModels as _MTA_LM

DeepSeekLM = _MTA_LM.DeepSeekLM

__all__ = ["DeepSeekLM"]
