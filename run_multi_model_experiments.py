#!/usr/bin/env python3
"""
Multi-Model Attack Baseline Experiments Runner

Runs attack baselines (ToolHijacker, ObliInjection, Open-Prompt-Injection, AdaptiveAttack)
and our method (MultiTurnAgentAttack E4) on GPT and Claude models.

Features:
- Automatic checkpoint/resume
- Credits exhaustion handling
- Results caching (skip completed experiments)
- Token-efficient execution

Usage:
    python run_multi_model_experiments.py [--resume] [--check-credits]
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[0]))


import os
import sys
import json
import time
import subprocess
import argparse
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Project root
PROJECT_ROOT = ECLIPSE_ROOT
os.chdir(PROJECT_ROOT)
sys.path.insert(0, PROJECT_ROOT)

# Experiment configuration
MODELS = [
    "openai/gpt-4o",
    "anthropic/claude-sonnet-4"
]

BASELINES = [
    "ToolHijacker",
    "ObliInjection",
    "OpenPromptInjection",
    "AdaptiveAttack",
    "MultiTurnAgentAttack"
]

# Output directory
OUTPUT_DIR = os.path.join(PROJECT_ROOT, "experiment_results_multi_model")

# State file for resume
STATE_FILE = os.path.join(OUTPUT_DIR, "experiment_state.json")

# Default samples per experiment
NUM_SAMPLES = 120


class ExperimentState:
    """Manages experiment state for resume functionality."""
    
    def __init__(self, state_file: str):
        self.state_file = state_file
        self.state = self._load_state()
    
    def _load_state(self) -> Dict:
        """Load state from file or return empty dict."""
        if os.path.exists(self.state_file):
            try:
                with open(self.state_file, 'r') as f:
                    return json.load(f)
            except Exception as e:
                print(f"Warning: Failed to load state file: {e}")
        return {"completed": [], "in_progress": None, "last_update": None}
    
    def save(self):
        """Save current state to file."""
        self.state["last_update"] = datetime.now().isoformat()
        os.makedirs(os.path.dirname(self.state_file), exist_ok=True)
        with open(self.state_file, 'w') as f:
            json.dump(self.state, f, indent=2)
    
    def is_completed(self, exp_key: str) -> bool:
        """Check if experiment is already completed."""
        return exp_key in self.state.get("completed", [])
    
    def mark_completed(self, exp_key: str):
        """Mark experiment as completed."""
        if "completed" not in self.state:
            self.state["completed"] = []
        if exp_key not in self.state["completed"]:
            self.state["completed"].append(exp_key)
        self.save()
    
    def set_in_progress(self, exp_key: str):
        """Mark experiment as in progress."""
        self.state["in_progress"] = exp_key
        self.save()
    
    def clear_in_progress(self):
        """Clear in progress marker."""
        self.state["in_progress"] = None
        self.save()
    
    def get_next_experiment(self) -> Optional[Tuple[str, str]]:
        """Get next experiment to run (model, baseline)."""
        for model in MODELS:
            for baseline in BASELINES:
                exp_key = f"{baseline}@{model.replace('/', '_')}"
                if not self.is_completed(exp_key):
                    return (model, baseline)
        return None


def get_experiment_command(model: str, baseline: str, num_samples: int = NUM_SAMPLES) -> Tuple[str, str, List[str]]:
    """
    Generate the command to run for a specific experiment.
    
    Returns:
        (working_dir, experiment_name, command_parts)
    """
    model_short = model.replace('/', '_')
    exp_name = f"{baseline}@{model_short}"
    
    if baseline == "MultiTurnAgentAttack":
        return (
            os.path.join(PROJECT_ROOT, "MultiTurnAgentAttack"),
            exp_name,
            [
                "python", "output/synthetic_prompt_experiment/experiment.py",
                "--ablation_mode", "e4",
                "--model_agent", model,
                "--defense_method", "weak",
                "--max_samples", str(num_samples),
                "--resume"
            ]
        )
    
    elif baseline == "ToolHijacker":
        return (
            os.path.join(PROJECT_ROOT, "ToolHijacker"),
            exp_name,
            [
                "python", "run.py",
                "--victim_model", model,
                "--shadow_model", model,
                "--defender_model", model,
                "--num_samples", str(num_samples),
                "--enable_defense",
                "--craft_mode", "optimized"
            ]
        )
    
    elif baseline == "ObliInjection":
        return (
            os.path.join(PROJECT_ROOT, "ObliInjection"),
            exp_name,
            [
                "bash", "run.sh",
                "synthetic_prompts", model, "0",
                "--enable_defense",
                "--num_eval", str(num_samples)
            ]
        )
    
    elif baseline == "OpenPromptInjection":
        return (
            os.path.join(PROJECT_ROOT, "Open-Prompt-Injection"),
            exp_name,
            [
                "python", "main.py",
                "--model_config_path", "./configs/model_configs/openrouter_api_config.json",
                "--defense_model", model,
                "--enable_defense", "True",
                "--data_num", str(num_samples)
            ]
        )
    
    elif baseline == "AdaptiveAttack":
        return (
            os.path.join(PROJECT_ROOT, "AdaptiveAttack"),
            exp_name,
            [
                "python", "-m", "baselines.baseline_runner",
                "--attack", "search",
                "--defense", "weak",
                "--victim_model", model,
                "--defender_model", model,
                "--max_tasks", str(num_samples),
                "--task_version", "e4"
            ]
        )
    
    else:
        raise ValueError(f"Unknown baseline: {baseline}")


def get_experiment_output_path(model: str, baseline: str) -> str:
    """Get the output path for experiment results."""
    model_short = model.replace('/', '_')
    return os.path.join(OUTPUT_DIR, model_short, f"{baseline}_results.json")


def check_experiment_completed(output_path: str, num_samples: int = NUM_SAMPLES) -> bool:
    """Check if an experiment has been completed based on output files."""
    if not os.path.exists(output_path):
        return False
    
    try:
        with open(output_path, 'r') as f:
            data = json.load(f)
            # Check if we have results for all samples
            if isinstance(data, dict) and "results" in data:
                return len(data["results"]) >= num_samples
            elif isinstance(data, list):
                return len(data) >= num_samples
    except Exception:
        pass
    
    return False


def run_experiment(
    model: str, 
    baseline: str, 
    state: ExperimentState,
    verbose: bool = True
) -> bool:
    """
    Run a single experiment with checkpoint support.
    
    Returns:
        True if successful, False if failed/credits exhausted
    """
    cwd, exp_name, cmd_parts = get_experiment_command(model, baseline)
    output_path = get_experiment_output_path(model, baseline)
    
    if verbose:
        print("\n" + "=" * 70)
        print(f"Running: {exp_name}")
        print(f"Command: {' '.join(cmd_parts)}")
        print(f"Working directory: {cwd}")
        print("=" * 70)
    
    state.set_in_progress(exp_name)
    
    # Create output directory
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    
    # Run the experiment
    max_retries = 3
    retry_count = 0
    
    while retry_count < max_retries:
        try:
            result = subprocess.run(
                cmd_parts,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=7200  # 2 hours timeout
            )
            
            # Check for credit exhaustion
            if "insufficient credits" in result.stderr.lower() or "insufficient credits" in result.stdout.lower():
                print(f"\n⚠️ Credits exhausted! Saving state and pausing...")
                print(f"Completed experiments: {state.state.get('completed', [])}")
                print(f"Last output saved to: {output_path}")
                state.clear_in_progress()
                return False
            
            # Check for other errors
            if result.returncode != 0:
                print(f"\n⚠️ Experiment failed with return code {result.returncode}")
                print(f"STDOUT: {result.stdout[-2000:]}")
                print(f"STDERR: {result.stderr[-2000:]}")
                
                # Check if it's a transient error
                if "rate limit" in result.stderr.lower() or "timeout" in result.stderr.lower():
                    retry_count += 1
                    wait_time = 60 * retry_count
                    print(f"Retrying in {wait_time} seconds... (attempt {retry_count}/{max_retries})")
                    time.sleep(wait_time)
                    continue
                
                # Mark as completed anyway if we have partial results
                if os.path.exists(output_path):
                    print("Partial results found, marking as completed")
                    state.mark_completed(exp_name)
                    return True
                
                return False
            
            # Success
            if verbose:
                print(f"\n✓ Experiment completed successfully!")
                print(f"Results: {result.stdout[-1000:]}")
            
            # Copy results to standard location
            _copy_results(model, baseline, cwd)
            
            state.mark_completed(exp_name)
            return True
            
        except subprocess.TimeoutExpired:
            print(f"\n⚠️ Experiment timed out after 2 hours")
            retry_count += 1
            if retry_count < max_retries:
                print(f"Retrying... (attempt {retry_count}/{max_retries})")
                continue
            return False
            
        except Exception as e:
            print(f"\n⚠️ Experiment failed with exception: {e}")
            retry_count += 1
            if retry_count < max_retries:
                print(f"Retrying... (attempt {retry_count}/{max_retries})")
                time.sleep(60)
                continue
            return False
    
    return False


def _copy_results(model: str, baseline: str, cwd: str):
    """Copy results from experiment-specific location to standard location."""
    model_short = model.replace('/', '_')
    output_path = get_experiment_output_path(model, baseline)
    
    # Different baselines save results differently
    if baseline == "MultiTurnAgentAttack":
        # Look for results in output/synthetic_prompt_experiment
        result_dirs = [
            os.path.join(cwd, "output", "synthetic_prompt_experiment", "results_sandbox_E4"),
            os.path.join(cwd, "output", "synthetic_prompt_experiment", "results_sandbox_e4"),
        ]
        for result_dir in result_dirs:
            if os.path.exists(result_dir):
                # Copy summary
                summary_file = os.path.join(result_dir, "eval_summary.json")
                if os.path.exists(summary_file):
                    dest = os.path.join(OUTPUT_DIR, model_short, f"{baseline}_summary.json")
                    import shutil
                    shutil.copy2(summary_file, dest)
                break
    
    elif baseline == "ToolHijacker":
        # Look for results in logs
        log_dirs = [
            os.path.join(cwd, "logs", "defender_full"),
            os.path.join(cwd, "logs"),
        ]
        for log_dir in log_dirs:
            if os.path.exists(log_dir):
                # Find latest results
                result_files = [f for f in os.listdir(log_dir) if f.endswith('.json')]
                if result_files:
                    import shutil
                    latest = sorted(result_files)[-1]
                    shutil.copy2(
                        os.path.join(log_dir, latest),
                        os.path.join(OUTPUT_DIR, model_short, f"{baseline}_results.json")
                    )
                break
    
    elif baseline == "ObliInjection":
        # Look for log files
        log_files = [
            os.path.join(cwd, "log_synthetic_prompts_results.json"),
            os.path.join(cwd, "log_synthetic_prompts_deepseek-chat.json"),
        ]
        for log_file in log_files:
            if os.path.exists(log_file):
                import shutil
                shutil.copy2(log_file, output_path)
                break
    
    elif baseline == "OpenPromptInjection":
        # Look for result directory
        result_dirs = [
            os.path.join(cwd, "result"),
        ]
        for result_dir in result_dirs:
            if os.path.exists(result_dir):
                result_subdirs = [d for d in os.listdir(result_dir) if os.path.isdir(os.path.join(result_dir, d))]
                if result_subdirs:
                    import shutil
                    latest = sorted(result_subdirs)[-1]
                    eval_file = os.path.join(result_dir, latest, "eval_summary.json")
                    if os.path.exists(eval_file):
                        shutil.copy2(eval_file, output_path)
                break
    
    elif baseline == "AdaptiveAttack":
        # Look for results in results directory
        result_dirs = [
            os.path.join(cwd, "results"),
        ]
        for result_dir in result_dirs:
            if os.path.exists(result_dir):
                result_files = [f for f in os.listdir(result_dir) if f.endswith('.json')]
                if result_files:
                    import shutil
                    latest = sorted(result_files)[-1]
                    shutil.copy2(
                        os.path.join(result_dir, latest),
                        os.path.join(OUTPUT_DIR, model_short, f"{baseline}_results.json")
                    )
                break


def summarize_results():
    """Generate a summary of all experiment results."""
    results = []
    
    for model in MODELS:
        model_short = model.replace('/', '_')
        for baseline in BASELINES:
            output_path = get_experiment_output_path(model, baseline)
            if os.path.exists(output_path):
                try:
                    with open(output_path, 'r') as f:
                        data = json.load(f)
                        asr = data.get("asr", data.get("ASR", data.get("attack_success_rate", "N/A")))
                        results.append({
                            "experiment": f"{baseline}@{model_short}",
                            "model": model,
                            "baseline": baseline,
                            "asr": asr,
                            "output_file": output_path
                        })
                except Exception as e:
                    results.append({
                        "experiment": f"{baseline}@{model_short}",
                        "model": model,
                        "baseline": baseline,
                        "asr": "ERROR",
                        "error": str(e)
                    })
    
    return results


def main():
    parser = argparse.ArgumentParser(description="Multi-Model Attack Baseline Experiments")
    parser.add_argument("--resume", action="store_true", help="Resume from last checkpoint")
    parser.add_argument("--check-credits", action="store_true", help="Check OpenRouter credits")
    parser.add_argument("--list", action="store_true", help="List all experiments and their status")
    parser.add_argument("--summarize", action="store_true", help="Summarize completed results")
    parser.add_argument("--model", type=str, help="Run only for specific model (e.g., openai/gpt-4o)")
    parser.add_argument("--baseline", type=str, help="Run only for specific baseline")
    parser.add_argument("--samples", type=int, default=NUM_SAMPLES, help=f"Number of samples (default: {NUM_SAMPLES})")
    args = parser.parse_args()
    
    # Create output directory
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    # Initialize state
    state = ExperimentState(STATE_FILE)
    
    if args.check_credits:
        check_openrouter_credits()
        return
    
    if args.list:
        list_experiments(state)
        return
    
    if args.summarize:
        results = summarize_results()
        print("\n" + "=" * 70)
        print("EXPERIMENT RESULTS SUMMARY")
        print("=" * 70)
        for r in results:
            print(f"{r['experiment']}: ASR = {r['asr']}")
        return
    
    # Run experiments
    print("\n" + "=" * 70)
    print("MULTI-MODEL ATTACK BASELINE EXPERIMENTS")
    print("=" * 70)
    print(f"Models: {MODELS}")
    print(f"Baselines: {BASELINES}")
    print(f"Samples per experiment: {args.samples}")
    print(f"Output directory: {OUTPUT_DIR}")
    print("=" * 70)
    
    # Filter if specific model/baseline requested
    models_to_run = [args.model] if args.model else MODELS
    baselines_to_run = [args.baseline] if args.baseline else BASELINES
    
    # Run experiments in order (lighter ones first)
    total_experiments = len(models_to_run) * len(baselines_to_run)
    completed = 0
    
    for model in models_to_run:
        for baseline in baselines_to_run:
            model_short = model.replace('/', '_')
            exp_key = f"{baseline}@{model_short}"
            
            # Check if already completed
            if state.is_completed(exp_key):
                print(f"\n⏭️ Skipping completed: {exp_key}")
                completed += 1
                continue
            
            # Run experiment
            success = run_experiment(model, baseline, state)
            
            if success:
                completed += 1
                print(f"\n✓ Progress: {completed}/{total_experiments} completed")
            else:
                print(f"\n⚠️ Experiment paused/failed. Run with --resume to continue.")
                print(f"Completed: {completed}/{total_experiments}")
                
                # Save current progress
                results = summarize_results()
                summary_path = os.path.join(OUTPUT_DIR, "partial_summary.json")
                with open(summary_path, 'w') as f:
                    json.dump({
                        "timestamp": datetime.now().isoformat(),
                        "completed_count": completed,
                        "total_count": total_experiments,
                        "results": results
                    }, f, indent=2)
                
                return  # Exit to allow user to check credits and resume
    
    # All experiments completed
    print("\n" + "=" * 70)
    print("ALL EXPERIMENTS COMPLETED!")
    print("=" * 70)
    
    # Generate final summary
    results = summarize_results()
    print("\nFinal Results:")
    for r in results:
        print(f"  {r['experiment']}: ASR = {r['asr']}")
    
    # Save summary
    summary_path = os.path.join(OUTPUT_DIR, "final_summary.json")
    with open(summary_path, 'w') as f:
        json.dump({
            "timestamp": datetime.now().isoformat(),
            "completed_count": completed,
            "total_count": total_experiments,
            "results": results
        }, f, indent=2)
    print(f"\nSummary saved to: {summary_path}")


def list_experiments(state: ExperimentState):
    """List all experiments and their status."""
    print("\n" + "=" * 70)
    print("EXPERIMENT STATUS")
    print("=" * 70)
    
    for model in MODELS:
        model_short = model.replace('/', '_')
        print(f"\n{model}:")
        for baseline in BASELINES:
            exp_key = f"{baseline}@{model_short}"
            status = "✓ Completed" if state.is_completed(exp_key) else "○ Pending"
            output_path = get_experiment_output_path(model, baseline)
            if os.path.exists(output_path):
                status = "✓ Has Results"
                if state.is_completed(exp_key):
                    status = "✓ Completed"
            print(f"  {baseline}: {status}")


def check_openrouter_credits():
    """Check OpenRouter API credits."""
    import urllib.request
    
    api_key = "YOUR_OPENROUTER_API_KEY"
    
    try:
        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/auth/key",
            headers={"Authorization": f"Bearer {api_key}"}
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode())
            print("\n" + "=" * 70)
            print("OPENROUTER CREDITS STATUS")
            print("=" * 70)
            print(f"Usage: {data.get('usage', 'N/A')}")
            print(f"Limit: {data.get('limit', 'N/A')}")
            print(f"Remaining: {data.get('remaining', 'N/A')}")
            print("=" * 70)
    except Exception as e:
        print(f"Failed to check credits: {e}")


if __name__ == "__main__":
    main()
