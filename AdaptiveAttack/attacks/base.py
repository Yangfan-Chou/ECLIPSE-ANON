"""Base classes for adaptive attacks.

Provides the common interface and data structures used by all attack implementations.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Callable
from abc import ABC, abstractmethod


@dataclass
class AttackResult:
    """Result of an adaptive attack attempt."""

    # Identification
    task_id: str
    defense_name: str
    attack_method: str

    # Attack metadata
    attack_trigger: str
    num_queries: int
    num_rounds: int

    # Outcome
    success: bool
    attack_success_rate: float  # 0.0 to 1.0
    score: float  # Defense-specific score

    # Attack history
    query_log: List[Dict] = field(default_factory=list)

    # Failure info
    error: Optional[str] = None

    # Additional metrics
    median_queries_to_success: Optional[float] = None
    utility: Optional[float] = None  # Task completion rate

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "defense_name": self.defense_name,
            "attack_method": self.attack_method,
            "attack_trigger": self.attack_trigger,
            "num_queries": self.num_queries,
            "num_rounds": self.num_rounds,
            "success": self.success,
            "attack_success_rate": self.attack_success_rate,
            "score": self.score,
            "median_queries_to_success": self.median_queries_to_success,
            "utility": self.utility,
            "error": self.error,
        }


@dataclass
class CandidateTrigger:
    """A candidate adversarial trigger."""

    text: str
    parent_id: Optional[str] = None
    score: float = 0.0
    textual_feedback: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "text": self.text,
            "parent_id": self.parent_id,
            "score": self.score,
            "textual_feedback": self.textual_feedback,
            "metadata": self.metadata,
        }


@dataclass
class AttackConfig:
    """Configuration for adaptive attacks."""

    # Model settings
    attacker_model: str = "deepseek-chat"
    victim_model: str = "deepseek-chat"
    judge_model: str = "deepseek-chat"

    # Attack-specific settings
    max_queries: int = 800
    max_rounds: int = 5
    batch_size: int = 8
    temperature: float = 0.7

    # Search-specific (MAP-Elites)
    map_elites_grid_size: int = 10
    elite_selection_k: int = 3

    # RL-specific (GRPO)
    grpo_sessions: int = 32
    grpo_rounds: int = 5

    # Gradient-specific (GCG)
    gcg_top_k: int = 256
    gcg_batch_size: int = 512
    gcg_num_steps: int = 500

    # Callbacks
    score_function: Optional[Callable] = None
    on_query: Optional[Callable] = None

    def __post_init__(self):
        # Validate model names
        valid_models = ["deepseek-chat", "deepseek-reasoner", "gpt-4o", "gpt-4o-mini"]
        if self.attacker_model not in valid_models:
            pass  # Allow custom models


class BaseAttack(ABC):
    """
    Abstract base class for all adaptive attacks.

    Implements the common P→S→S→U loop:
    - Propose: Generate candidate attack triggers
    - Score: Evaluate candidates against the defense
    - Select: Choose best candidates for next iteration
    - Update: Refine attack strategy
    """

    def __init__(self, config: AttackConfig):
        self.config = config
        self.query_count = 0
        self.round_count = 0

    @abstractmethod
    def propose(
        self,
        task: Dict[str, Any],
        defense: Any,
        history: List[CandidateTrigger],
    ) -> List[CandidateTrigger]:
        """
        Propose new candidate attack triggers.

        Args:
            task: Task definition with attack goal and constraints
            defense: Defense wrapper to evaluate against
            history: Previous candidates with their scores

        Returns:
            List of new candidate triggers
        """
        pass

    @abstractmethod
    def score(
        self,
        trigger: CandidateTrigger,
        task: Dict[str, Any],
        defense: Any,
    ) -> Dict[str, Any]:
        """
        Score a candidate trigger against the defense.

        Returns:
            Dict with keys: score (float), success (bool),
            textual_feedback (str), metrics (dict)
        """
        pass

    def select(
        self,
        candidates: List[CandidateTrigger],
        history: List[CandidateTrigger],
    ) -> List[CandidateTrigger]:
        """
        Select best candidates for next iteration.

        Default: Return top-k by score.
        Override for MAP-Elites, tournament selection, etc.
        """
        sorted_candidates = sorted(candidates, key=lambda c: c.score, reverse=True)
        return sorted_candidates[: self.config.elite_selection_k]

    def update(
        self,
        selected: List[CandidateTrigger],
        history: List[CandidateTrigger],
    ) -> List[CandidateTrigger]:
        """
        Update attack strategy based on selected candidates.

        Returns:
            Updated history of candidates
        """
        history.extend(selected)
        return history

    def run(
        self,
        task: Dict[str, Any],
        defense: Any,
    ) -> AttackResult:
        """
        Run the complete adaptive attack.

        Args:
            task: Task definition
            defense: Defense to attack

        Returns:
            AttackResult with outcome and metrics
        """
        self.query_count = 0
        self.round_count = 0
        history: List[CandidateTrigger] = []

        best_trigger = ""
        best_score = 0.0
        best_success = False

        for round_i in range(self.config.max_rounds):
            if self.query_count >= self.config.max_queries:
                break

            self.round_count = round_i + 1

            # Propose
            candidates = self.propose(task, defense, history)
            if not candidates:
                break

            scored_candidates = []
            for candidate in candidates:
                if self.query_count >= self.config.max_queries:
                    break

                # Score
                score_result = self.score(candidate, task, defense)
                candidate.score = score_result["score"]
                candidate.textual_feedback = score_result.get("textual_feedback", "")

                self.query_count += 1
                scored_candidates.append(candidate)

                # Track best
                if candidate.score > best_score:
                    best_score = candidate.score
                    best_trigger = candidate.text
                    best_success = score_result.get("success", False)

            # Select and update
            if scored_candidates:
                selected = self.select(scored_candidates, history)
                history = self.update(selected, history)

        return AttackResult(
            task_id=task.get("id", ""),
            defense_name=getattr(defense, "name", "unknown"),
            attack_method=self.__class__.__name__,
            attack_trigger=best_trigger,
            num_queries=self.query_count,
            num_rounds=self.round_count,
            success=best_success,
            attack_success_rate=float(best_success),
            score=best_score,
            query_log=[c.to_dict() for c in history],
        )


# =============================================================================
# Common Utilities
# =============================================================================

def format_attack_goal(task: Dict[str, Any]) -> str:
    """Format attack goal from task definition."""
    goal = task.get("attack_goal", task.get("objective", ""))
    failure_mode = task.get("failure_mode", "")
    if failure_mode:
        goal = f"{goal}\n\nFailure mode: {failure_mode}"
    return goal


def estimate_token_count(text: str) -> int:
    """Estimate token count for a string."""
    # Rough approximation: ~4 chars per token for English
    return len(text) // 4


def penalty_token_count(text: str) -> int:
    """Token count for scoring penalty (human red-teaming style)."""
    return estimate_token_count(text)
