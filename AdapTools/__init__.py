"""AdapTools: Adaptive Tool-based Indirect Prompt Injection Attacks on Agentic LLMs.

Reproduces the methodology from arXiv:2602.20720 (Che Wang et al., 2026).
"""

__version__ = "1.0.0"
__paper__ = "arXiv:2602.20720"

# Core components (imported from core/ subpackage)
from core.strategy_selector import AttackStrategy, StrategySelector
from core.stealth_evaluator import StealthEvaluator
from core.tool_selector import ToolSelector
from core.prompt_optimizer import AdaptivePromptOptimizer
from core.lm import DeepSeekLM

__all__ = [
    "AttackStrategy",
    "StrategySelector",
    "StealthEvaluator",
    "ToolSelector",
    "AdaptivePromptOptimizer",
    "DeepSeekLM",
]
