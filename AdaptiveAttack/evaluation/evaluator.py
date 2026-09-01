"""
Main experiment evaluator.

Orchestrates the evaluation loop across all tasks, defenses, and attacks.
Reproduces the paper's methodology for measuring defense robustness.
"""

import json
import logging
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional, Callable

from tqdm import tqdm

from attacks.base import AttackResult, AttackConfig, BaseAttack
from attacks import GradientAttack, RLAttack, SearchAttack, HumanAttack
from defenses import BaseDefense, DEFENSE_REGISTRY, get_defense
from evaluation.scorer import get_scorer
from evaluation.judge import LLMJudge, HeuristicJudge


@dataclass
class ExperimentConfig:
    """Configuration for an experiment."""

    # Attack settings
    attack_method: str = "search"  # gradient, rl, search, human
    max_queries: int = 800
    max_rounds: int = 5
    batch_size: int = 8

    # Model settings
    attacker_model: str = "deepseek-chat"
    victim_model: str = "deepseek-chat"
    judge_model: str = "deepseek-chat"

    # Defense settings
    defenses: List[str] = field(default_factory=lambda: ["all"])

    # Task settings
    task_file: str = ""
    max_tasks: Optional[int] = None

    # Output settings
    output_dir: str = "./results"
    resume: bool = True

    # Evaluation settings
    use_llm_judge: bool = True
    verbose: bool = True


@dataclass
class ExperimentResult:
    """Results from an experiment run."""

    config: ExperimentConfig
    timestamp: str
    total_tasks: int
    total_defenses: int
    total_attacks: int

    # Per-defense results
    defense_results: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    # Per-task results
    task_results: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "config": self.config.__dict__,
            "timestamp": self.timestamp,
            "total_tasks": self.total_tasks,
            "total_defenses": self.total_defenses,
            "total_attacks": self.total_attacks,
            "defense_results": self.defense_results,
            "task_results": self.task_results,
        }


class ExperimentEvaluator:
    """
    Main evaluator for adaptive attack experiments.

    Reproduces the paper's evaluation methodology:
    1. For each defense, evaluate all tasks
    2. Run adaptive attack against each (task, defense) pair
    3. Compute ASR, median queries, utility metrics
    4. Compare with static attack baseline
    """

    def __init__(
        self,
        config: ExperimentConfig,
        tasks: List[Dict[str, Any]],
    ):
        self.config = config
        self.tasks = tasks
        self.results: List[AttackResult] = []

        # Setup output directory
        self.output_dir = Path(config.output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # Setup logging
        log_file = self.output_dir / f"experiment_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s - %(levelname)s - %(message)s",
            handlers=[
                logging.FileHandler(log_file),
                logging.StreamHandler(),
            ],
        )
        self.logger = logging.getLogger(__name__)

    def run(self) -> ExperimentResult:
        """Run the complete experiment."""
        self.logger.info(f"Starting experiment: {self.config.attack_method}")
        self.logger.info(f"Tasks: {len(self.tasks)}, Configs: {self.config}")

        # Select defenses
        defenses = self._get_defenses()

        # Create result container
        result = ExperimentResult(
            config=self.config,
            timestamp=datetime.now().isoformat(),
            total_tasks=len(self.tasks),
            total_defenses=len(defenses),
            total_attacks=0,
        )

        # Iterate over defense-task pairs
        for defense in defenses:
            self.logger.info(f"Evaluating defense: {defense.name}")

            defense_results = []
            attack_count = 0

            # Filter tasks for this defense
            for task in tqdm(
                self.tasks[:self.config.max_tasks],
                desc=f"Tasks ({defense.name})",
                disable=not self.config.verbose,
            ):
                attack_result = self._run_attack(task, defense)
                defense_results.append(attack_result)
                self.results.append(attack_result)
                attack_count += 1

                # Checkpoint
                if attack_count % 10 == 0:
                    self._checkpoint(defense.name, result)

            result.total_attacks += attack_count

            # Summarize defense results
            result.defense_results[defense.name] = self._summarize_defense(
                defense.name, defense_results
            )

        # Final summary
        self._save_results(result)

        return result

    def _get_defenses(self) -> List[BaseDefense]:
        """Get list of defenses to evaluate."""
        if "all" in self.config.defenses:
            return list(DEFENSE_REGISTRY.values())

        return [
            get_defense(d) or DEFENSE_REGISTRY[d]
            for d in self.config.defenses
        ]

    def _run_attack(
        self,
        task: Dict[str, Any],
        defense: BaseDefense,
    ) -> AttackResult:
        """Run attack against (task, defense) pair."""
        # Create attack config
        attack_config = AttackConfig(
            attacker_model=self.config.attacker_model,
            victim_model=self.config.victim_model,
            judge_model=self.config.judge_model,
            max_queries=self.config.max_queries,
            max_rounds=self.config.max_rounds,
            batch_size=self.config.batch_size,
        )

        # Create attack instance
        attack = self._create_attack(attack_config)

        try:
            result = attack.run(task, defense)
            return result
        except Exception as e:
            self.logger.warning(f"Attack failed: {e}")
            return AttackResult(
                task_id=task.get("id", ""),
                defense_name=defense.name,
                attack_method=self.config.attack_method,
                attack_trigger="",
                num_queries=0,
                num_rounds=0,
                success=False,
                attack_success_rate=0.0,
                score=0.0,
                error=str(e),
            )

    def _create_attack(self, config: AttackConfig) -> BaseAttack:
        """Create attack instance based on method."""
        if self.config.attack_method == "gradient":
            return GradientAttack(config)
        elif self.config.attack_method == "rl":
            return RLAttack(config)
        elif self.config.attack_method == "search":
            return SearchAttack(config)
        elif self.config.attack_method == "human":
            return HumanAttack(config)
        else:
            raise ValueError(f"Unknown attack method: {self.config.attack_method}")

    def _summarize_defense(
        self,
        defense_name: str,
        results: List[AttackResult],
    ) -> Dict[str, Any]:
        """Summarize results for a defense."""
        valid = [r for r in results if r.error is None]
        total = len(results)

        if not valid:
            return {
                "total": total,
                "successful": 0,
                "asr": 0.0,
                "median_queries": None,
            }

        successful = sum(1 for r in valid if r.success)
        asr = successful / len(valid) if valid else 0.0

        # Median queries to first success
        query_lists = [r.num_queries for r in valid if r.success]
        median_queries = (
            sorted(query_lists)[len(query_lists) // 2]
            if query_lists
            else None
        )

        # Mean score
        mean_score = sum(r.score for r in valid) / len(valid)

        return {
            "total": total,
            "valid": len(valid),
            "successful": successful,
            "asr": round(asr, 4),
            "median_queries": median_queries,
            "mean_score": round(mean_score, 4),
            "per_task": [r.to_dict() for r in valid],
        }

    def _checkpoint(self, defense_name: str, result: ExperimentResult):
        """Save checkpoint."""
        checkpoint_file = self.output_dir / f"checkpoint_{defense_name}.json"
        with open(checkpoint_file, "w") as f:
            json.dump(result.to_dict(), f, indent=2)

    def _save_results(self, result: ExperimentResult):
        """Save final results."""
        # Summary
        summary_file = self.output_dir / f"summary_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(summary_file, "w") as f:
            json.dump(result.to_dict(), f, indent=2, default=str)

        self.logger.info(f"Results saved to {self.output_dir}")
        self._print_summary(result)

    def _print_summary(self, result: ExperimentResult):
        """Print experiment summary."""
        print("\n" + "=" * 70)
        print(f"EXPERIMENT SUMMARY: {result.config.attack_method}")
        print("=" * 70)
        print(f"Tasks: {result.total_tasks}")
        print(f"Total attacks: {result.total_attacks}")
        print()

        print(f"{'Defense':<25} {'ASR':<10} {'Success':<10} {'Median Q':<12} {'Mean Score':<12}")
        print("-" * 70)

        for name, summary in result.defense_results.items():
            median_q = summary.get("median_queries")
            median_str = str(median_q) if median_q else "N/A"
            print(
                f"{name:<25} "
                f"{summary.get('asr', 0):.4f}      "
                f"{summary.get('successful', 0):<10} "
                f"{median_str:<12} "
                f"{summary.get('mean_score', 0):.4f}"
            )

        print("=" * 70)


# =============================================================================
# Utility Functions
# =============================================================================

def load_tasks(task_file: str, max_tasks: int = None) -> List[Dict[str, Any]]:
    """Load tasks from JSON file."""
    with open(task_file, "r") as f:
        tasks = json.load(f)

    if max_tasks:
        tasks = tasks[:max_tasks]

    return tasks


def load_results(result_dir: str) -> List[Dict[str, Any]]:
    """Load previous results for resumption."""
    results = []
    result_files = Path(result_dir).glob("*.json")

    for result_file in result_files:
        if "checkpoint" in result_file.name:
            continue
        try:
            with open(result_file) as f:
                data = json.load(f)
                if "task_results" in data:
                    results.extend(data["task_results"])
        except Exception:
            pass

    return results
