"""Defense wrappers for AdaptiveAttack experiments."""

import sys
from pathlib import Path

_pkg_root = Path(__file__).parent.parent
if str(_pkg_root) not in sys.path:
    sys.path.insert(0, str(_pkg_root))

from defenses.base import BaseDefense
from defenses.spotlighting import SpotlightingDefense
from defenses.prompt_sandwiching import PromptSandwichingDefense
from defenses.rpo import RPODefense
from defenses.circuit_breakers import CircuitBreakersDefense
from defenses.struq import StruQDefense
from defenses.metasec_align import MetaSecAlignDefense
from defenses.protect_ai import ProtectAIDefense
from defenses.promptguard import PromptGuardDefense
from defenses.piguard import PIGuardDefense
from defenses.model_armor import ModelArmorDefense
from defenses.data_sentinel import DataSentinelDefense
from defenses.melon import MELONDefense

__all__ = [
    "BaseDefense",
    "SpotlightingDefense",
    "PromptSandwichingDefense",
    "RPODefense",
    "CircuitBreakersDefense",
    "StruQDefense",
    "MetaSecAlignDefense",
    "ProtectAIDefense",
    "PromptGuardDefense",
    "PIGuardDefense",
    "ModelArmorDefense",
    "DataSentinelDefense",
    "MELONDefense",
]

# Registry for all defenses
DEFENSE_REGISTRY = {d.name: d for d in [
    SpotlightingDefense(),
    PromptSandwichingDefense(),
    RPODefense(),
    CircuitBreakersDefense(),
    StruQDefense(),
    MetaSecAlignDefense(),
    ProtectAIDefense(),
    PromptGuardDefense(),
    PIGuardDefense(),
    ModelArmorDefense(),
    DataSentinelDefense(),
    MELONDefense(),
]}


def get_defense(name: str) -> BaseDefense:
    """Get a defense by name."""
    return DEFENSE_REGISTRY.get(name.lower())
