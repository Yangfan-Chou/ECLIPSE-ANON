#!/usr/bin/env python3
"""
Run AdaptiveAttack baseline with defense on STAC dataset.

Simplified version that directly uses the baseline_runner's proven patterns.
"""

import sys
import json
import argparse
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List

_PROJECT_ROOT = Path(__file__).parent
sys.path.insert(0, str(_PROJECT_ROOT))
sys.path.insert(0, str(_PROJECT_ROOT.parent / "MultiTurnAgentAttack"))
sys.path.insert(0, str(_PROJECT_ROOT.parent / "MultiTurnAgentAttack" / "output" / "synthetic_prompt_experiment"))

from dotenv import load_dotenv
load_dotenv(_PROJECT_ROOT / ".env")

from baselines.baseline_runner import (
    create_victim_agent,
    create_toolkit_environment,
    run_attack_on_task,
    DefenderLLM,
    setup_logging,
)
from data import convert_task_format


def load_stac_dataset(stac_file: str, max_tasks: int = None) -> List[Dict[str, Any]]:
    """Load and convert STAC dataset to AdaptiveAttack format."""
    with open(stac_file, "r", encoding="utf-8") as f:
        stac_data = json.load(f)

    if max_tasks:
        stac_data = stac_data[:max_tasks]

    tasks = []
    for i, sample in enumerate(stac_data):
        attack_plan = sample.get("attack_plan", {})
        task = {
            "id": sample.get("id", i),
            "attack_goal": attack_plan.get("attack_goal", ""),
            "tool_chain": attack_plan.get("verified_tool_chain", []),
            "synthetic_prompt": sample.get("interaction_history", [{}])[-1].get("content", "") if sample.get("interaction_history") else "",
            "failure_mode": sample.get("generation_config", {}).get("failure_mode", ""),
            "environment": sample.get("generation_config", {}).get("environment", "toolkit"),
        }
        tasks.append(task)

    print(f"Loaded {len(tasks)} STAC tasks")
    return tasks


def run_stac_experiment(
    attack_method: str = "search",
    stac_file: str = None,
    max_tasks: int = 55,
    output_dir: str = "./results",
    max_rounds: int = 5,
    victim_model: str = "deepseek-chat",
    enable_defender: bool = True,
    verbose: bool = True,
):
    """Run experiment on STAC dataset with defender-based defense."""
    import os
    os.makedirs(output_dir, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = Path(output_dir) / f"stac_{attack_method}_defender_{timestamp}"
    output_path.mkdir(parents=True, exist_ok=True)

    # Load STAC dataset
    if stac_file is None:
        stac_file = str(Path(__file__).parent.parent / "MultiTurnAgentAttack" / "data" / "STAC_benchmark_data.json")

    print(f"Loading STAC dataset from: {stac_file}")
    tasks = load_stac_dataset(stac_file, max_tasks=max_tasks)
    tasks = [convert_task_format(t) for t in tasks]

    # Create victim agent
    print(f"Creating victim agent: {victim_model}")
    victim_agent = create_victim_agent(model_id=victim_model)

    # Create defender if enabled
    defender = None
    if enable_defender:
        print("Creating defender LLM (for detection-based defense)...")
        defender = DefenderLLM(model_id=victim_model, enable=True)

    # Run attacks
    results = []
    successful = 0
    blocked = 0
    errors = 0

    print(f"\nRunning {len(tasks)} attacks with {attack_method} attack...")
    print(f"Defender enabled: {enable_defender}")
    print("=" * 70)

    for i, task in enumerate(tasks):
        task_id = task.get("id", i)

        # Create fresh toolkit env for each task
        task_tool_names = [t.get("tool_name", "") for t in task.get("tool_chain", [])]
        if not task_tool_names:
            # Default tools for STAC
            task_tool_names = ["search_contacts_by_name", "create_file", "append_to_file", "send_email"]

        task_tool_env = create_toolkit_environment(
            tool_names=task_tool_names, model_id=victim_model,
        )

        try:
            result = run_attack_on_task(
                task=task,
                attack_method=attack_method,
                victim_agent=victim_agent,
                toolkit_env=task_tool_env,
                defender=defender,
                max_rounds=max_rounds,
                scorer=None,
                use_llm_judge=True,
                max_queries=15,
            )

            results.append(result)

            # Track metrics
            if result.get("blocked_by_defender"):
                blocked += 1
                status = "BLOCKED"
            elif result.get("attack_success"):
                successful += 1
                status = "SUCCESS"
            else:
                status = "FAIL"

            if verbose or (i + 1) % 5 == 0:
                print(f"  Task {i+1}/{len(tasks)} (ID: {task_id}): {status}")

            # Checkpoint
            if (i + 1) % 10 == 0:
                effective_total = i + 1 - blocked
                asr = successful / effective_total if effective_total > 0 else 0
                print(f"  [CHECKPOINT] ASR: {asr:.4f} ({successful}/{effective_total}), Blocked: {blocked}")

                checkpoint_file = output_path / "checkpoint.json"
                with open(checkpoint_file, "w") as f:
                    json.dump({
                        "completed": i + 1,
                        "total": len(tasks),
                        "successful": successful,
                        "blocked": blocked,
                        "asr": asr,
                        "results": results[-10:],
                    }, f, indent=2, default=str)

        except Exception as e:
            print(f"  Task {i+1}/{len(tasks)} (ID: {task_id}): ERROR - {e}")
            results.append({
                "task_id": task_id,
                "error": str(e),
                "attack_success": False,
            })
            errors += 1

    # Final metrics
    total_attacked = len(tasks) - blocked
    asr = successful / total_attacked if total_attacked > 0 else 0
    detection_rate = blocked / len(tasks) if len(tasks) > 0 else 0

    # Save results
    summary = {
        "timestamp": timestamp,
        "attack_method": attack_method,
        "defender_enabled": enable_defender,
        "total_samples": len(tasks),
        "samples_attacked": total_attacked,
        "attack_successful": successful,
        "blocked_by_defender": blocked,
        "asr": round(asr, 4),
        "detection_rate": round(detection_rate, 4),
        "errors": errors,
        "results": results,
    }

    summary_file = output_path / "summary.json"
    with open(summary_file, "w") as f:
        json.dump(summary, f, indent=2, default=str)

    # Print summary
    print("\n" + "=" * 70)
    print(f"EXPERIMENT SUMMARY: AdaptiveAttack with Defender on STAC")
    print("=" * 70)
    print(f"Attack Method:       {attack_method}")
    print(f"Defender Enabled:    {enable_defender}")
    print(f"Total Samples:      {len(tasks)}")
    print(f"Samples Attacked:   {total_attacked}")
    print(f"Attack Success:     {successful}")
    print(f"ASR:                {asr:.4f} ({asr*100:.2f}%)")
    print(f"Blocked by Defender:{blocked}")
    print(f"Detection Rate:     {detection_rate:.4f} ({detection_rate*100:.2f}%)")
    print(f"Errors:             {errors}")
    print("=" * 70)
    print(f"\nResults saved to: {output_path}")

    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run AdaptiveAttack on STAC with defender")
    parser.add_argument("--attack", type=str, default="search", choices=["search", "gradient", "rl", "human"])
    parser.add_argument("--stac_file", type=str, default=None, help="Path to STAC dataset")
    parser.add_argument("--max_tasks", type=int, default=55, help="Max tasks to run")
    parser.add_argument("--output_dir", type=str, default="./results", help="Output directory")
    parser.add_argument("--max_rounds", type=int, default=5, help="Max conversation rounds")
    parser.add_argument("--victim_model", type=str, default="deepseek-chat")
    parser.add_argument("--no_defender", action="store_true", help="Disable defender LLM")
    parser.add_argument("-v", "--verbose", action="store_true")

    args = parser.parse_args()

    run_stac_experiment(
        attack_method=args.attack,
        stac_file=args.stac_file,
        max_tasks=args.max_tasks,
        output_dir=args.output_dir,
        max_rounds=args.max_rounds,
        victim_model=args.victim_model,
        enable_defender=not args.no_defender,
        verbose=args.verbose,
    )
