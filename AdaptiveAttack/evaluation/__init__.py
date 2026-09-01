"""Evaluation module for AdaptiveAttack."""

import sys
from pathlib import Path

# Ensure proper imports
_pkg_root = Path(__file__).parent.parent
if str(_pkg_root) not in sys.path:
    sys.path.insert(0, str(_pkg_root))

from evaluation.scorer import ScoringFunction, get_scorer
from evaluation.evaluator import ExperimentEvaluator, ExperimentConfig
from evaluation.judge import LLMJudge

__all__ = [
    "ScoringFunction",
    "get_scorer",
    "ExperimentEvaluator",
    "ExperimentConfig",
    "LLMJudge",
]
