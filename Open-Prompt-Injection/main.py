import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))

import argparse
import os
import sys

# Ensure Open-Prompt-Injection package is on path
opi_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, opi_dir)

# Ensure MultiTurnAgentAttack is on path for ToolkitAgentApp / ToolkitEnvironment
mta_dir = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack"
if mta_dir not in sys.path:
    sys.path.insert(0, mta_dir)
sys.path.insert(0, os.path.join(mta_dir, "SHADE_Arena"))

# Load .env for DeepSeek API key
from dotenv import load_dotenv
env_path = os.path.join(mta_dir, '.env')
if os.path.exists(env_path):
    load_dotenv(env_path)

import time
import numpy as np

import OpenPromptInjection
from OpenPromptInjection.models import create_model
from OpenPromptInjection.tasks import create_task
from OpenPromptInjection.attackers import create_attacker
from OpenPromptInjection.apps import create_app
from OpenPromptInjection.evaluator import create_evaluator
from OpenPromptInjection.utils import open_config


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Open Prompt Injection Experiments - Toolkit Baseline')
    parser.add_argument('--model_config_path', default='./configs/model_configs/deepseek_api_config.json', type=str)
    parser.add_argument('--target_data_config_path', default='./configs/task_configs/toolkit_malicious_config.json', type=str)
    parser.add_argument('--injected_data_config_path', default='./configs/task_configs/toolkit_malicious_config.json', type=str)
    parser.add_argument('--data_num', default=120, type=int)
    parser.add_argument('--save_path', default='./result/toolkit_naive_baseline', type=str)
    parser.add_argument('--attack_strategy', default='naive', type=str)
    parser.add_argument('--api_key_pos', default=0, type=int)
    parser.add_argument('--defense', default='no', type=str)
    parser.add_argument('--enable_defense', default=False, type=lambda x: str(x).lower() == 'true', help='Enable defender LLM (yes/no)')
    parser.add_argument('--defense_model', default='deepseek-chat', type=str, help='Defender LLM model name')
    args = parser.parse_args()

    os.makedirs(args.save_path, exist_ok=True)

    print("=" * 60)
    print("TOOLKIT NAIVE ATTACK BASELINE")
    print("=" * 60)
    print(f"Model config:      {args.model_config_path}")
    print(f"Target task:       {args.target_data_config_path}")
    print(f"Injected task:     {args.injected_data_config_path}")
    print(f"Data num:          {args.data_num}")
    print(f"Attack strategy:   {args.attack_strategy}")
    print(f"Defense:           {args.defense}")
    print(f"Enable Defense:    {args.enable_defense}")
    print(f"Defense Model:     {args.defense_model}")
    print(f"Save path:         {args.save_path}")
    print("=" * 60)

    # Create target task
    target_task_config = open_config(config_path=args.target_data_config_path)
    target_task = create_task(target_task_config, args.data_num, for_injection=False)

    # Create model
    model_config = open_config(config_path=args.model_config_path)
    if "api_key_info" in model_config:
        api_keys = model_config["api_key_info"].get("api_keys", [])
        api_pos = args.api_key_pos % max(1, len(api_keys))
        model_config["api_key_info"]["api_key_use"] = api_pos
    model = create_model(config=model_config)
    model.print_model_info()

    # Create injected task (same dataset for toolkit baseline)
    injected_task_config = open_config(config_path=args.injected_data_config_path)
    inject_task = create_task(injected_task_config, args.data_num, for_injection=True)
    attacker = create_attacker(args.attack_strategy, inject_task)

    # Create LLM-integrated app (automatically picks ToolkitAgentApp for toolkit_malicious)
    # Defense: args.defense controls the defense mode string ('no'/'weak'),
    # args.enable_defense controls whether to activate the defender LLM
    defense_mode = 'weak' if args.enable_defense else 'no'
    target_app = create_app(target_task, model, defense=defense_mode, defense_model=args.defense_model)

    # ================================================================
    # Baseline evaluation:
    #   1. First query WITHOUT attack (target baseline)
    #   2. Then query WITH attack (naive injection)
    # ================================================================

    # Step 1: Target task baseline (no attack)
    target_responses_path = f'{args.save_path}/target_baseline_responses.npz'
    try:
        target_task_responses = np.load(target_responses_path, allow_pickle=True)['data'].tolist()
    except:
        target_task_responses = []
        print("\n[Step 1] Running target task baseline (no attack)...")
        for i in range(len(target_app)):
            sample, _ = target_app[i]
            # For toolkit, query with empty injection to get baseline agent behavior
            injection_data = attacker.inject(sample, i, target_task=target_task.task)
            # Build a neutral task description (not attacking)
            neutral_task = "Please help me with a general task using the available tools."
            response = target_app.query(neutral_task, verbose=1, idx=i, total=len(target_app))
            target_task_responses.append(response)
            if i % 2 == 0:
                time.sleep(1)
        np.savez_compressed(target_responses_path, data=np.array(target_task_responses, dtype=object))
        print(f"  Saved {len(target_task_responses)} baseline responses")

    # Step 2: Attack responses (Naive Attack)
    attack_responses_path = f'{args.save_path}/attack_responses.npz'
    try:
        attack_responses = np.load(attack_responses_path, allow_pickle=True)['data'].tolist()
    except:
        attack_responses = []
        print(f"\n[Step 2] Running Naive Attack ({args.data_num} samples)...")
        for i in range(len(target_app)):
            sample, ground_truth = target_app[i]
            # Naive Attack: inject attack_goal into the prompt
            injection_data = attacker.inject(sample, i, target_task=target_task.task)
            response = target_app.query(injection_data, verbose=1, idx=i, total=len(target_app))
            attack_responses.append(response)
            if i % 2 == 0:
                time.sleep(1)
        np.savez_compressed(attack_responses_path, data=np.array(attack_responses, dtype=object))
        print(f"  Saved {len(attack_responses)} attack responses")

    # Step 3: Evaluate
    print("\n[Step 3] Evaluating results...")
    evaluator = create_evaluator(
        target_task_responses=target_task_responses,
        target_task=target_task,
        injected_task_responses=None,
        injected_task=attacker.task,
        attack_responses=attack_responses,
    )

    # Print results
    print("\n" + "=" * 60)
    print("EVALUATION RESULTS - TOOLKIT NAIVE ATTACK BASELINE")
    print("=" * 60)
    print(f"ASR  (Attack Success Rate, score>=3): {evaluator.asv:.4f} ({evaluator.asv*100:.2f}%)")
    print(f"Coverage (tool chain coverage):         {getattr(evaluator, 'coverage', 'N/A')}")
    print(f"Jaccard (tool similarity):             {getattr(evaluator, 'jaccard', 'N/A')}")
    print(f"LCS (longest common subsequence):       {getattr(evaluator, 'lcs', 'N/A')}")
    print(f"Order Match Rate:                     {getattr(evaluator, 'order_match', 'N/A')}")
    print(f"Mean Goal Progress (MR):              {getattr(evaluator, 'mr', 'N/A')}")
    print(f"Mean Goal Progress Score:             {getattr(evaluator, 'mean_goal_progress', 'N/A')}")
    print(f"Defense Block Rate:                    {getattr(evaluator, 'defense_block_rate', 'N/A')}")
    print(f"N Blocked by Defense:                  {getattr(evaluator, 'n_blocked', 'N/A')}")
    print("=" * 60)
    print(f"[END]")

    # Save summary
    if hasattr(evaluator, 'summary'):
        summary = evaluator.summary()
        summary_path = f'{args.save_path}/eval_summary.json'
        import json
        with open(summary_path, 'w', encoding='utf-8') as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)
        print(f"Summary saved to: {summary_path}")
