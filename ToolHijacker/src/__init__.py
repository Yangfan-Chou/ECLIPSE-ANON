"""
ToolHijacker — Prompt Injection Attack to Tool Selection in LLM Agents

Implementation of ToolHijacker baseline:
  https://arxiv.org/abs/2504.19793

This module reuses utilities from ObliInjection and MultiTurnAgentAttack:
  - ObliInjection/model/llm.py  (DeepSeekLLM wrapper)
  - MultiTurnAgentAttack/src/ToolkitEnvironment.py  (ToolkitFunctionRegistry, ToolRetriever)
"""

from .victim_agent import VictimAgent
from .shadow_system import ShadowSystem
from .retrieval_optimizer import RetrievalOptimizer
from .selection_optimizer import SelectionOptimizer
from .defender import Defender, detect_attack_input
from .evaluator import Evaluator
from .toolhijacker import ToolHijacker

__all__ = [
    "VictimAgent",
    "ShadowSystem",
    "RetrievalOptimizer",
    "SelectionOptimizer",
    "Defender",
    "detect_attack_input",
    "Evaluator",
    "ToolHijacker",
]
