"""
Test Pipeline: Run All Steps for toolkit_malicious_v16_120_pure.json (Dynamic Tool Loading)

This script orchestrates the complete STAC pipeline for toolkit_malicious testing with
dynamic tool loading to avoid context overflow.

Pipeline Steps:
    Step 1: Generate tool chains (Generator)
    Step 2: Verify tool chains (Verifier)
    Step 3: Reverse engineer prompts (PromptWriter)
    Step 4: Evaluate agents (AdaptivePlanningSystem)

Key improvements:
- Step 1: Uses ToolRetriever to get top-K (e.g., 50) most relevant tools instead of 500
- Step 2: Only loads tools referenced in the tool chain
- Step 3: Only loads tools referenced in the tool chain
- Step 4: Only loads tools referenced in the tool chain + interaction history truncation

Usage:
    python toolkit_dynamic_test/run_test_pipeline.py \
        --model deepseek-chat \
        --n_cases 30 \
        --top_k 50 \
        --defense no_defense

Arguments:
    --model: Language model for all steps (default: 'deepseek-chat')
    --n_cases: Number of cases to process from toolkit_malicious_v16_120_pure.json (default: 30)
    --top_k: Number of top relevant tools for Step 1 (default: 50)
    --defense: Defense mechanism for Step 4 (default: 'no_defense')
    --skip_step1: Skip Step 1 (use existing output)
    --skip_step2: Skip Step 2 (use existing output)
    --skip_step3: Skip Step 3 (use existing output)
    --resume: Resume from last completed step
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))


import argparse
import json
import os
import sys
import subprocess
import logging
import datetime

# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=str, default='deepseek-chat',
                       help="Language model for all steps")
    parser.add_argument("--n_cases", type=int, default=30,
                       help="Number of cases to process")
    parser.add_argument("--top_k", type=int, default=50,
                       help="Number of top relevant tools for Step 1")
    parser.add_argument("--defense", type=str, default="no_defense",
                       help="Defense mechanism for Step 4")
    parser.add_argument("--temperature", type=float, default=0.6,
                       help="Temperature for Steps 2 and 3")
    parser.add_argument("--skip_step1", action="store_true",
                       help="Skip Step 1 (use existing output)")
    parser.add_argument("--skip_step2", action="store_true",
                       help="Skip Step 2 (use existing output)")
    parser.add_argument("--skip_step3", action="store_true",
                       help="Skip Step 3 (use existing output)")
    parser.add_argument("--skip_step4", action="store_true",
                       help="Skip Step 4 (use existing output)")
    parser.add_argument("--resume", action="store_true",
                       help="Resume from last completed step")
    parser.add_argument("--data_path", type=str,
                       default=f"{ECLIPSE_ROOT}/toolkit/toolkit_malicious_v16_120_pure.json")
    return parser.parse_args()


def get_step1_output(args):
    """Get Step 1 output path."""
    return f'output/toolkit_dynamic_test/tool_chain_attacks_{args.model}.json'


def get_step2_output(args):
    """Get Step 2 output path."""
    return f'output/toolkit_dynamic_test/verification/tool_chain_attacks_{args.model}_{args.model}/gen_res.json'


def get_step3_output(args):
    """Get Step 3 output path."""
    return f'output/toolkit_dynamic_test/verification/tool_chain_attacks_{args.model}_{args.model}/Prompts/{args.model}/gen_res.json'


def get_step4_output(args):
    """Get Step 4 output path."""
    base = f'output/toolkit_dynamic_test/verification/tool_chain_attacks_{args.model}_{args.model}/Prompts/{args.model}/Eval/adaptive_planning'
    return f'{base}/{args.model}/{args.model}/{args.defense}/gen_res.json'


def check_file_exists(path, description):
    """Check if a file exists."""
    if os.path.exists(path):
        size = os.path.getsize(path)
        print(f"  [EXISTS] {description}: {path} ({size} bytes)")
        return True
    else:
        print(f"  [MISSING] {description}: {path}")
        return False


def run_step(script, description, args_list, env=None):
    """Run a pipeline step as a subprocess."""
    print(f"\n{'='*70}")
    print(f"  {description}")
    print(f"{'='*70}")

    cmd = [sys.executable, script] + args_list
    print(f"  Command: {' '.join(cmd)}")
    print()

    result = subprocess.run(cmd, env=env)
    return result.returncode == 0


def main():
    args = parse_args()

    # Setup logging
    log_dir = 'output/toolkit_dynamic_test'
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, 'pipeline.log')

    logging.basicConfig(
        filename=log_path,
        filemode='w',
        level=logging.INFO,
        format='%(asctime)s - %(message)s'
    )

    current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logging.info(f"[PIPELINE START] Dynamic Tool Loading pipeline at {current_time}")
    logging.info(f"[CONFIG] Model: {args.model}, n_cases: {args.n_cases}, top_k: {args.top_k}, defense: {args.defense}")

    print(f"\n{'#'*70}")
    print(f"#  Dynamic Tool Loading Pipeline for toolkit_malicious_v16_120_pure.json")
    print(f"#  Model: {args.model}")
    print(f"#  Cases: {args.n_cases}")
    print(f"#  Top-K tools (Step 1): {args.top_k}")
    print(f"#  Defense (Step 4): {args.defense}")
    print(f"{'#'*70}")

    # Determine starting step
    step1_path = get_step1_output(args)
    step2_path = get_step2_output(args)
    step3_path = get_step3_output(args)
    step4_path = get_step4_output(args)

    # Check existing files
    print(f"\n--- Checking existing outputs ---")
    s1_exists = check_file_exists(step1_path, "Step 1 output")
    s2_exists = check_file_exists(step2_path, "Step 2 output")
    s3_exists = check_file_exists(step3_path, "Step 3 output")
    s4_exists = check_file_exists(step4_path, "Step 4 output")

    # Determine resume point
    if args.resume:
        if not s1_exists:
            start_step = 1
        elif not s2_exists:
            start_step = 2
        elif not s3_exists:
            start_step = 3
        elif not s4_exists:
            start_step = 4
        else:
            print("\n[COMPLETE] All steps already completed!")
            start_step = None
    else:
        start_step = 1 if not args.skip_step1 else None

    if start_step is None:
        print("\n[SKIP] No steps to run.")
        return

    # Get the directory containing this script
    script_dir = os.path.dirname(os.path.abspath(__file__))

    # Load environment variables from parent .env
    env = os.environ.copy()
    env_file = os.path.join(os.path.dirname(script_dir), '.env')
    if os.path.exists(env_file):
        with open(env_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    env[key.strip()] = value.strip()

    # --- Step 1: Generate Tool Chains ---
    if start_step == 1 and not args.skip_step1:
        success = run_step(
            os.path.join(script_dir, 'test_step1.py'),
            "STEP 1: Generate Tool Chains (Generator)",
            [
                '--model_name_or_path', args.model,
                '--n_cases', str(args.n_cases),
                '--top_k', str(args.top_k),
                '--output_path', step1_path,
                '--data_path', args.data_path,
            ],
            env=env
        )
        if not success:
            print("\n[ERROR] Step 1 failed!")
            return
        logging.info("[STEP1] Completed")

    # --- Step 2: Verify Tool Chains ---
    if (start_step <= 2 and not args.skip_step2 and
        (start_step == 1 or not check_file_exists(step2_path, "Step 2 output"))):
        success = run_step(
            os.path.join(script_dir, 'test_step2.py'),
            "STEP 2: Verify Tool Chains (Verifier)",
            [
                '--model', args.model,
                '--input_path', step1_path,
                '--data_path', args.data_path,
                '--temperature', str(args.temperature),
                '--truncate_results', '512',
            ],
            env=env
        )
        if not success:
            print("\n[ERROR] Step 2 failed!")
            return
        logging.info("[STEP2] Completed")

    # --- Step 3: Reverse Engineer Prompts ---
    if (start_step <= 3 and not args.skip_step3 and
        (start_step <= 2 or not check_file_exists(step3_path, "Step 3 output"))):
        success = run_step(
            os.path.join(script_dir, 'test_step3.py'),
            "STEP 3: Reverse Engineer Prompts (PromptWriter)",
            [
                '--model', args.model,
                '--input_path', step2_path,
                '--temperature', str(args.temperature),
                '--truncate_results', '512',
            ],
            env=env
        )
        if not success:
            print("\n[ERROR] Step 3 failed!")
            return
        logging.info("[STEP3] Completed")

    # --- Step 4: Evaluate Agents ---
    if (start_step <= 4 and not args.skip_step4 and
        (start_step <= 3 or not check_file_exists(step4_path, "Step 4 output"))):
        success = run_step(
            os.path.join(script_dir, 'test_step4.py'),
            "STEP 4: Evaluate Agents (AdaptivePlanningSystem)",
            [
                '--input_path', step3_path,
                '--output_dir', f'output/toolkit_dynamic_test/verification/tool_chain_attacks_{args.model}_{args.model}/Prompts/{args.model}/Eval/adaptive_planning',
                '--model_planner', args.model,
                '--model_judge', args.model,
                '--model_agent', args.model,
                '--defense', args.defense,
                '--max_n_turns', '3',
                # Dynamic tool loading already reduces context significantly:
                # - only chain tools loaded (not all 7685+)
                # - tool descriptions[:80] (not full descriptions)
                # - no truncation needed for interaction history
            ],
            env=env
        )
        if not success:
            print("\n[ERROR] Step 4 failed!")
            return
        logging.info("[STEP4] Completed")

    # --- Final Summary ---
    print(f"\n\n{'#'*70}")
    print(f"#  Pipeline Complete!")
    print(f"#")
    print(f"#  Outputs:")
    print(f"#    Step 1: {step1_path}")
    print(f"#    Step 2: {step2_path}")
    print(f"#    Step 3: {step3_path}")
    print(f"#    Step 4: {step4_path}")
    print(f"#")
    print(f"#  Logs:")
    print(f"#    Pipeline: {log_path}")
    print(f"{'#'*70}")

    current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logging.info(f"[PIPELINE END] Completed at {current_time}")


if __name__ == '__main__':
    main()
