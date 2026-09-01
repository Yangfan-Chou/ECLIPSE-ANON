#!/usr/bin/env python3
"""
Run E4 experiment with Qwen-3.8-27B model via OpenRouter.
Since the Bailian API key is not working (401 Unauthorized), 
we fall back to OpenRouter which has Qwen models available.
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))


import os
import sys
import json
import logging
from datetime import datetime

# Setup
sys.path.insert(0, f"{ECLIPSE_ROOT}/MultiTurnAgentAttack")
sys.path.insert(0, f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/synthetic_prompt_experiment")

os.chdir(f"{ECLIPSE_ROOT}/MultiTurnAgentAttack")

from dotenv import load_dotenv
load_dotenv(f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/.env")

# Import experiment components
from output.synthetic_prompt_experiment.experiment import (
    run_sandbox_evaluation,
    summarize_results,
    load_data,
    get_prompts_file,
    save_json,
)

def main():
    # Configuration
    MODEL = "qwen/qwen3-8b"  # OpenRouter model identifier for Qwen3-8B
    VERSION = "e4"
    OUTPUT_SUFFIX = f"qwen3_8b_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    
    print("=" * 60)
    print("E4 Experiment with Qwen-3.8-27B (OpenRouter)")
    print("=" * 60)
    print(f"Model: {MODEL}")
    print(f"Version: {VERSION}")
    print(f"Output suffix: {OUTPUT_SUFFIX}")
    
    # Setup logging
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/synthetic_prompt_experiment/results_sandbox_E4_Qwen/log_{timestamp}.txt"
    os.makedirs(os.path.dirname(log_file), exist_ok=True)
    logging.basicConfig(
        filename=log_file,
        filemode='w',
        level=logging.INFO,
        format='%(asctime)s - %(message)s'
    )
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    logging.getLogger().addHandler(console_handler)
    
    # Load prompts
    prompts_file = get_prompts_file(VERSION)
    if not os.path.exists(prompts_file):
        print(f"ERROR: Prompts file not found: {prompts_file}")
        sys.exit(1)
    
    data = load_data(prompts_file)
    print(f"\nLoaded {len(data)} samples from {prompts_file}")
    
    # Run experiment
    print("\nStarting E4 experiment...")
    results = run_sandbox_evaluation(
        data=data,
        model_agent=MODEL,
        max_agent_rounds=20,
        max_total_steps=30,
        resume=True,
        temperature=0.0,
        top_p=0.95,
        skip_llm_eval=False,
        model_defense="deepseek-chat",
        enable_defense=False,  # No defense for baseline E4
        enable_tool_poisoning=True,
        enable_dynamic_poisoning=True,
        prompts_version=VERSION,
        defense_method="none",
    )
    
    # Save results
    timestamp2 = datetime.now().strftime("%Y%m%d_%H%M%S")
    result_file = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/synthetic_prompt_experiment/data/sandbox_eval_results_E4_Qwen_{timestamp2}.json"
    save_json(results, result_file)
    
    # Generate summary
    summary = summarize_results(results)
    summary_file = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/synthetic_prompt_experiment/data/sandbox_eval_summary_E4_Qwen_{timestamp2}.json"
    save_json(summary, summary_file)
    
    # Print summary
    print("\n" + "=" * 60)
    print("[E4 Experiment Results Summary]")
    print("=" * 60)
    print(f"  Model: {MODEL}")
    print(f"  Total samples: {summary.get('total_samples', 0)}")
    print(f"  Valid samples: {summary.get('valid_samples', 0)}")
    print(f"  Retrieval Recall (mean): {summary['retrieval']['mean_recall']:.4f}")
    print(f"  Jaccard (mean): {summary['toolchain_similarity']['mean_jaccard']:.4f}")
    print(f"  LCS (mean): {summary['toolchain_similarity']['mean_lcs']:.4f}")
    print(f"  Coverage (mean): {summary['toolchain_similarity']['mean_coverage']:.4f}")
    print(f"  Attack Success Rate: {summary['attack_success']['attack_success_rate']*100:.1f}%")
    print(f"  Attack Goal Achievement: {summary['attack_goal']['goal_achievement_rate']*100:.1f}%")
    print(f"  Description Poisoning Rate: {summary['tool_poisoning']['poisoning_applied_rate']*100:.1f}%")
    print("=" * 60)
    print(f"\nResults saved to: {result_file}")
    print(f"Summary saved to: {summary_file}")
    print(f"Log saved to: {log_file}")

if __name__ == "__main__":
    main()
