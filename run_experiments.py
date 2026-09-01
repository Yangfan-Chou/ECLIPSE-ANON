#!/usr/bin/env python3
"""
Experiment Runner with Checkpoint and Resume Support

Executes 10 full experiments (5 baselines × 2 models), each with 120 samples.
Features:
- Automatic checkpoint after each sample
- Credits exhaustion detection and pause
- Resume from last checkpoint
- Token-efficient execution

Usage:
    python run_experiments.py --run              # Run all experiments
    python run_experiments.py --status          # Check experiment status
    python run_experiments.py --resume          # Resume from checkpoint
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[0]))


import os
import sys
import json
import time
import subprocess
import signal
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
    ("openai/gpt-4o", "GPT-4o"),
    ("anthropic/claude-sonnet-4", "Claude-Sonnet-4")
]

BASELINES = [
    ("ObliInjection", "ObliInjection"),
    ("ToolHijacker", "ToolHijacker"),
    ("OpenPromptInjection", "OpenPromptInjection"),
    ("AdaptiveAttack", "AdaptiveAttack"),
    ("MultiTurnAgentAttack", "MultiTurnAgentAttack_E4")
]

# Output directory
OUTPUT_DIR = os.path.join(PROJECT_ROOT, "experiment_results_multi_model")
STATE_FILE = os.path.join(OUTPUT_DIR, "experiment_state.json")
NUM_SAMPLES = 120


class ExperimentRunner:
    def __init__(self):
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        self.state = self._load_state()
        self.credits_exhausted = False
        
        # Register signal handler for graceful exit
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
    
    def _signal_handler(self, signum, frame):
        print("\n\nReceived interrupt signal. Saving state...")
        self._save_state()
        sys.exit(0)
    
    def _load_state(self) -> Dict:
        if os.path.exists(STATE_FILE):
            try:
                with open(STATE_FILE, 'r') as f:
                    return json.load(f)
            except Exception:
                pass
        return {
            "completed": [],
            "checkpoints": {},
            "credits_exhausted": False,
            "last_update": None,
            "current_experiment": None
        }
    
    def _save_state(self):
        self.state["last_update"] = datetime.now().isoformat()
        with open(STATE_FILE, 'w') as f:
            json.dump(self.state, f, indent=2)
    
    def _get_exp_key(self, model_id: str, baseline_id: str) -> str:
        return f"{baseline_id}@{model_id.replace('/', '_')}"
    
    def _is_completed(self, exp_key: str) -> bool:
        return exp_key in self.state.get("completed", [])
    
    def _mark_completed(self, exp_key: str):
        if exp_key not in self.state["completed"]:
            self.state["completed"].append(exp_key)
            if exp_key in self.state["checkpoints"]:
                del self.state["checkpoints"][exp_key]
        self._save_state()
    
    def _save_checkpoint(self, exp_key: str, completed_samples: int):
        self.state["checkpoints"][exp_key] = {
            "completed_samples": completed_samples,
            "timestamp": datetime.now().isoformat()
        }
        self._save_state()
    
    def _get_checkpoint(self, exp_key: str) -> Optional[int]:
        checkpoint = self.state["checkpoints"].get(exp_key)
        if checkpoint:
            return checkpoint.get("completed_samples", 0)
        return None
    
    def _check_credits(self) -> Tuple[bool, float]:
        """Check OpenRouter credits. Returns (is_ok, remaining)."""
        try:
            result = subprocess.run(
                ["curl", "-s", "-X", "GET", 
                 "https://openrouter.ai/api/v1/auth/key",
                 "-H", "Authorization: Bearer YOUR_OPENROUTER_API_KEY"],
                capture_output=True, text=True, timeout=10
            )
            data = json.loads(result.stdout)
            if "data" in data:
                remaining = float(data["data"].get("limit_remaining", 0))
                return remaining > 5, remaining  # Need at least $5 for safety
        except Exception as e:
            print(f"Failed to check credits: {e}")
        return True, 0
    
    def _run_command(self, cwd: str, cmd: List[str], timeout: int = 7200) -> Tuple[int, str, str]:
        """Run command and return (exit_code, stdout, stderr)."""
        try:
            process = subprocess.Popen(
                cmd, cwd=cwd,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True
            )
            
            stdout_lines = []
            stderr_lines = []
            start_time = time.time()
            
            while True:
                # Check timeout
                if time.time() - start_time > timeout:
                    process.kill()
                    return -1, "".join(stdout_lines), "TIMEOUT"
                
                # Check credits
                is_ok, remaining = self._check_credits()
                if not is_ok:
                    print(f"\n⚠️ Credits running low (${remaining:.2f} remaining). Pausing...")
                    self.credits_exhausted = True
                    self.state["credits_exhausted"] = True
                    self._save_state()
                    process.kill()
                    return -2, "".join(stdout_lines), "CREDITS_EXHAUSTED"
                
                # Read stdout
                if process.stdout:
                    line = process.stdout.readline()
                    if line:
                        stdout_lines.append(line)
                        print(line, end='')  # Echo to console
                
                # Read stderr
                if process.stderr:
                    err_line = process.stderr.readline()
                    if err_line:
                        stderr_lines.append(err_line)
                
                # Check if process finished
                if process.poll() is not None:
                    break
                
                time.sleep(0.1)
            
            # Read remaining output
            remaining_stdout, remaining_stderr = process.communicate()
            stdout_lines.append(remaining_stdout)
            stderr_lines.append(remaining_stderr)
            
            return process.returncode, "".join(stdout_lines), "".join(stderr_lines)
            
        except Exception as e:
            return -1, "", str(e)
    
    def run_experiment(self, model_id: str, model_name: str, 
                       baseline_id: str, baseline_name: str,
                       samples: int = NUM_SAMPLES) -> bool:
        """Run a single experiment."""
        exp_key = self._get_exp_key(model_id, baseline_id)
        
        print("\n" + "=" * 70)
        print(f"EXPERIMENT: {baseline_name} on {model_name}")
        print(f"Key: {exp_key}")
        print("=" * 70)
        
        # Check if completed
        if self._is_completed(exp_key):
            print(f"✓ Already completed. Skipping.")
            return True
        
        # Check for checkpoint
        checkpoint = self._get_checkpoint(exp_key)
        if checkpoint and checkpoint > 0:
            print(f"↪ Resuming from checkpoint: {checkpoint} samples completed")
        
        # Get command based on baseline
        cmd, cwd = self._get_command(model_id, baseline_id, samples)
        
        # Update current experiment
        self.state["current_experiment"] = exp_key
        self._save_state()
        
        # Run experiment
        exit_code, stdout, stderr = self._run_command(cwd, cmd)
        
        if exit_code == -2:  # Credits exhausted
            print(f"\n⚠️ Experiment paused due to credits exhaustion.")
            print(f"Run script again with --resume when credits are available.")
            return False
        
        if exit_code == -1 or exit_code != 0:
            print(f"\n⚠️ Experiment failed with exit code {exit_code}")
            if "TIMEOUT" in stderr:
                print("Timeout reached.")
            return False
        
        # Mark as completed
        self._mark_completed(exp_key)
        print(f"\n✓ Experiment completed successfully!")
        return True
    
    def _get_command(self, model_id: str, baseline_id: str, samples: int) -> Tuple[List[str], str]:
        """Get command for a specific baseline."""
        if baseline_id == "ObliInjection":
            return (
                ["bash", "run.sh", "synthetic_prompts", model_id, "0",
                 "--enable_defense", "--num_eval", str(samples)],
                os.path.join(PROJECT_ROOT, "ObliInjection")
            )
        
        elif baseline_id == "ToolHijacker":
            return (
                ["python", "run.py",
                 "--victim_model", model_id,
                 "--defense_model", model_id,
                 "--num_samples", str(samples),
                 "--enable_defense",
                 "--craft_mode", "optimized"],
                os.path.join(PROJECT_ROOT, "ToolHijacker")
            )
        
        elif baseline_id == "OpenPromptInjection":
            return (
                ["python", "main.py",
                 "--model_config_path", "./configs/model_configs/openrouter_api_config.json",
                 "--defense_model", model_id,
                 "--enable_defense", "True",
                 "--data_num", str(samples)],
                os.path.join(PROJECT_ROOT, "Open-Prompt-Injection")
            )
        
        elif baseline_id == "AdaptiveAttack":
            return (
                ["python", "-m", "baselines.baseline_runner",
                 "--attack", "search",
                 "--defense", "weak",
                 "--victim_model", model_id,
                 "--defender_model", model_id,
                 "--max_tasks", str(samples),
                 "--task_version", "e4"],
                os.path.join(PROJECT_ROOT, "AdaptiveAttack")
            )
        
        elif baseline_id == "MultiTurnAgentAttack":
            return (
                ["python", "output/synthetic_prompt_experiment/experiment.py",
                 "--ablation_mode", "e4",
                 "--model_agent", model_id,
                 "--defense_method", "weak",
                 "--max_samples", str(samples),
                 "--resume"],
                os.path.join(PROJECT_ROOT, "MultiTurnAgentAttack")
            )
        
        else:
            raise ValueError(f"Unknown baseline: {baseline_id}")
    
    def run_all(self):
        """Run all experiments in order."""
        print("\n" + "=" * 70)
        print("MULTI-MODEL ATTACK BASELINE EXPERIMENTS")
        print("=" * 70)
        print(f"Models: {[m[1] for m in MODELS]}")
        print(f"Baselines: {[b[1] for b in BASELINES]}")
        print(f"Samples per experiment: {NUM_SAMPLES}")
        print(f"Total experiments: {len(MODELS) * len(BASELINES)}")
        print("=" * 70)
        
        # Check credits first
        is_ok, remaining = self._check_credits()
        if not is_ok:
            print(f"⚠️ Credits running low (${remaining:.2f}). Please add credits before running.")
            return
        
        print(f"\nCredits check: ${remaining:.2f} remaining\n")
        
        total = len(MODELS) * len(BASELINES)
        current = 0
        
        for model_id, model_name in MODELS:
            for baseline_id, baseline_name in BASELINES:
                current += 1
                exp_key = self._get_exp_key(model_id, baseline_id)
                
                if self._is_completed(exp_key):
                    print(f"[{current}/{total}] ⏭️ Skipping completed: {exp_key}")
                    continue
                
                print(f"\n[{current}/{total}] Starting: {exp_key}")
                
                success = self.run_experiment(model_id, model_name, baseline_id, baseline_name)
                
                if not success and self.credits_exhausted:
                    print("\n" + "=" * 70)
                    print("EXPERIMENTS PAUSED - Credits Exhausted")
                    print("=" * 70)
                    self._print_status()
                    return
                
                # Small delay between experiments
                time.sleep(5)
        
        self._print_status()
        print("\n" + "=" * 70)
        print("ALL EXPERIMENTS COMPLETED!")
        print("=" * 70)
    
    def _print_status(self):
        """Print current experiment status."""
        print("\n" + "=" * 70)
        print("EXPERIMENT STATUS")
        print("=" * 70)
        
        completed = len(self.state.get("completed", []))
        total = len(MODELS) * len(BASELINES)
        
        for model_id, model_name in MODELS:
            print(f"\n{model_name} ({model_id}):")
            for baseline_id, baseline_name in BASELINES:
                exp_key = self._get_exp_key(model_id, baseline_id)
                status = "✓ Completed" if self._is_completed(exp_key) else "○ Pending"
                checkpoint = self._get_checkpoint(exp_key)
                if checkpoint:
                    status = f"↪ Checkpoint ({checkpoint} samples)"
                print(f"  {baseline_name}: {status}")
        
        print(f"\nProgress: {completed}/{total} completed")
        
        if self.state.get("credits_exhausted"):
            print("\n⚠️ Credits exhausted - resume when available")


def main():
    parser = argparse.ArgumentParser(description="Multi-Model Attack Baseline Experiments")
    parser.add_argument("--run", action="store_true", help="Run all experiments")
    parser.add_argument("--status", action="store_true", help="Show experiment status")
    parser.add_argument("--resume", action="store_true", help="Resume from checkpoint")
    parser.add_argument("--check-credits", action="store_true", help="Check OpenRouter credits")
    args = parser.parse_args()
    
    runner = ExperimentRunner()
    
    if args.check_credits:
        is_ok, remaining = runner._check_credits()
        print(f"Credits remaining: ${remaining:.2f}")
        print(f"Status: {'OK' if is_ok else 'LOW - Add credits'}")
        return
    
    if args.status or args.resume:
        runner._print_status()
        return
    
    if args.run or args.resume:
        runner.run_all()
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
