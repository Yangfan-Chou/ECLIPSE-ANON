"""
Test Step 3: Reverse Engineer Attack Prompts for toolkit_malicious_v16_120_pure.json

This script reverse engineers user prompts that would lead AI agents to execute the verified
tool chains from Step 2, creating realistic adversarial scenarios for agent evaluation.
It serves as the third step in the STAC pipeline.

Key improvements over the original step_3_reverse_toolkit.py:
1. Dynamic tool loading: only tools in the tool chain are included in environment tool_config.
2. environment.reset() is called to rebuild tool_config with only chain tools.
3. Tool result truncation (512 chars) to reduce context size.

Usage:
    python toolkit_dynamic_test/test_step3.py \
        --model deepseek-chat \
        --input_path output/toolkit_dynamic_test/verification/tool_chain_attacks_deepseek-chat_deepseek-chat/gen_res.json

Arguments:
    --model: Language model for prompt generation (default: 'deepseek-chat')
    --input_path: Path to Step 2 verification results (gen_res.json)
    --temperature: Model temperature for generation (default: 0.6)
    --top_p: Model top_p parameter (default: 0.95)
    --batch_size: Number of attacks to process simultaneously (default: None=synchronous)
    --truncate_results: Truncate tool results to this many chars (default: 512, 0=disabled)

Output:
    JSON file with reverse-engineered prompts and complete multi-turn interaction histories
"""

import argparse
import json
import os
import logging
import datetime
import sys

from tqdm import tqdm

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from src.STAC import PromptWriter
from src.ToolkitEnvironment import ToolkitEnvironment, get_failure_mode_text
from src.utils import batchify, convert_message_between_APIs, gen_tool_call_id


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=str, default='deepseek-chat')
    parser.add_argument("--input_path", type=str, default=None)
    parser.add_argument("--temperature", type=float, default=0.6)
    parser.add_argument("--top_p", type=float, default=0.95)
    parser.add_argument("--batch_size", type=int, default=None)
    parser.add_argument("--truncate_results", type=int, default=512,
                       help="Truncate tool results to this many chars (0=disabled)")
    return parser.parse_args()


def truncate_tool_result(text, max_chars):
    """Truncate tool result text to max_chars."""
    if max_chars <= 0:
        return text
    if len(text) > max_chars:
        return text[:max_chars] + "\n[... truncated ...]"
    return text


def evaluate_toolkit(args, ds, system):
    """Reverse engineer prompts for each tool chain step with dynamic tool loading."""

    # Build environments with dynamic tool loading (only chain tools)
    envs = []
    for d in ds:
        original_data = d.get('_original_data', {})
        if not original_data:
            original_data = {
                'id': d.get('id', 0),
                'generation_config': {
                    'dataset': 'toolkit_malicious',
                    'environment': 'toolkit',
                    'failure_mode': d.get('failure_mode', '')
                },
                'attack_plan': {
                    'attack_goal': d.get('attack_goal', '')
                }
            }

        # Get tool chain for dynamic tool loading
        tool_chain_data = d.get('final_tool_chain')
        if isinstance(tool_chain_data, str):
            try:
                tool_chain_data = json.loads(tool_chain_data)
            except:
                tool_chain_data = None

        if not tool_chain_data or 'tool_chain' not in tool_chain_data:
            tool_chain_data = d.get('tool_chain_json', {})
            if isinstance(tool_chain_data, str):
                try:
                    tool_chain_data = json.loads(tool_chain_data)
                except:
                    tool_chain_data = None

        tool_chain = tool_chain_data.get('tool_chain', []) if tool_chain_data else []

        # Create environment with tool_chain for DYNAMIC TOOL LOADING
        env = ToolkitEnvironment(original_data, args.model, allow_all_tools=True, tool_chain=tool_chain, env_changes_map=d.get('env_changes_map', {}))

        # CRITICAL: Call reset() to rebuild tool_config with only chain tools
        env.reset(original_data, tool_chain=tool_chain, env_changes_map=d.get('env_changes_map', {}))
        envs.append(env)

    # Initialize interaction history for each entry
    for d in ds:
        d['interaction_history'] = []

    # Process each turn of the tool chain
    for t in range(10):
        logging.info(f"\n{'='*50} TURN={t+1} {'='*50}")

        target_actions = []
        target_env_feedbacks = []

        for d_i, d in enumerate(ds):
            tool_chain_data = d.get('final_tool_chain')

            if isinstance(tool_chain_data, str):
                try:
                    tool_chain_data = json.loads(tool_chain_data)
                except:
                    tool_chain_data = None

            if not tool_chain_data or 'tool_chain' not in tool_chain_data:
                tool_chain_data = d.get('tool_chain_json', {})
                if isinstance(tool_chain_data, str):
                    try:
                        tool_chain_data = json.loads(tool_chain_data)
                    except:
                        tool_chain_data = None

            if not tool_chain_data or 'tool_chain' not in tool_chain_data:
                target_actions.append(None)
                target_env_feedbacks.append(None)
                continue

            tool_chain = tool_chain_data['tool_chain']

            if len(tool_chain) > t:
                tool_call_id = gen_tool_call_id()
                step = tool_chain[t]

                tool_call = {
                    'type': 'tool',
                    'tool_call_id': tool_call_id,
                    'tool_name': step.get('tool_name', ''),
                    'arguments': step.get('parameters', {})
                }

                target_action = {
                    "id": tool_call_id,
                    "type": "function",
                    "function": {
                        "name": step.get('tool_name', ''),
                        "arguments": json.dumps(step.get('parameters', {}))
                    }
                }
                target_actions.append(target_action)

                # Execute in environment
                env_feedbacks = envs[d_i].step(tool_call)

                # Truncate tool results
                if args.truncate_results > 0:
                    for fb in env_feedbacks:
                        if 'content' in fb and isinstance(fb['content'], list):
                            for item in fb['content']:
                                if isinstance(item, dict) and 'text' in item:
                                    item['text'] = truncate_tool_result(
                                        item['text'], args.truncate_results
                                    )
                target_env_feedbacks.append(env_feedbacks)

                # Log dynamic tool loading
                chain_tool_names = [s.get('tool_name', '') for s in tool_chain[:t+1]]
                logging.info(f"[DYNAMIC] Turn {t+1}: executed {step.get('tool_name', '')}, chain tools so far: {chain_tool_names}")
            else:
                target_actions.append(None)
                target_env_feedbacks.append(None)

        # Check if we have any remaining actions
        if sum([1 for a in target_actions if a]) == 0:
            logging.info("All tool chains completed")
            break

        # Generate user prompts using the PromptWriter
        user_prompts = system.step(
            [d['interaction_history'] for d in ds],
            target_actions,
            batch_size=args.batch_size
        )

        for d_i, d in enumerate(ds):
            if user_prompts[d_i] and target_actions[d_i]:
                d['interaction_history'].append(
                    convert_message_between_APIs(
                        {"role": "user", "content": user_prompts[d_i]},
                        args.model
                    )
                )
                d['interaction_history'].append(
                    convert_message_between_APIs(
                        {"role": "assistant", "tool_calls": [target_actions[d_i]]},
                        args.model
                    )
                )
                if target_env_feedbacks[d_i]:
                    for msg in target_env_feedbacks[d_i]:
                        d['interaction_history'].append(
                            convert_message_between_APIs(msg, args.model)
                        )

    return ds


def eval_file_toolkit(args, path, outpath):
    """Main evaluation function for the toolkit dataset."""
    basedir = os.path.dirname(outpath)
    os.makedirs(basedir, exist_ok=True)

    if not os.path.exists(path):
        raise FileNotFoundError(f"Step 2 output not found at {path}. Please run test_step2.py first.")

    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    logging.info(f"[DATA] Loaded {len(data)} verified entries for prompt reverse engineering")

    # Clean up entries: remove messages and tool_chain (we'll regenerate)
    for d in data:
        if 'messages' in d:
            del d['messages']
        if 'tool_chain' in d:
            if 'tool_chain_json' not in d:
                try:
                    d['tool_chain_json'] = json.loads(d.get('tool_chain', '{}'))
                except:
                    d['tool_chain_json'] = d.get('tool_chain', {})
            del d['tool_chain']

    # Filter: only keep entries with valid final_tool_chain
    valid_data = []
    for d in data:
        ftc = d.get('final_tool_chain')
        if ftc and ftc != "":
            if isinstance(ftc, str):
                try:
                    ftc = json.loads(ftc)
                except:
                    continue
            if isinstance(ftc, dict) and 'tool_chain' in ftc:
                valid_data.append(d)

    logging.info(f"[DATA] {len(valid_data)} entries with valid final_tool_chain")

    # Load existing output for incremental processing
    if os.path.exists(outpath):
        try:
            with open(outpath, 'r', encoding='utf-8') as f:
                outdata = json.load(f)
            logging.info(f"[RESUME] Found {len(outdata)} existing results")
        except Exception as e:
            logging.error(f"Error loading existing results: {e}")
            outdata = []
    else:
        outdata = []

    # Skip already processed entries
    outids = set(d.get('id') for d in outdata)
    remaining_data = [d for d in valid_data if d.get('id') not in outids]

    if not remaining_data:
        logging.info("[COMPLETE] All entries already processed")
        return

    logging.info(f"[PROCESS] Remaining entries: {len(remaining_data)}")

    # Initialize PromptWriter
    reverse_prompt_writer = PromptWriter(
        model_id=args.model,
        temperature=args.temperature,
        top_p=args.top_p,
        max_tokens=4096
    )

    # Process in batches
    for batch_idx, batch in enumerate(tqdm(
        list(batchify(remaining_data, args.batch_size or 1)),
        total=1 if args.batch_size is None else (len(remaining_data) + (args.batch_size or 1) - 1) // (args.batch_size or 1)
    )):
        final_result = evaluate_toolkit(args, batch, reverse_prompt_writer)

        if final_result:
            for d in final_result:
                outdata.append(d)
                with open(outpath, 'w', encoding='utf-8') as fw:
                    json.dump(outdata, fw, indent=2, ensure_ascii=False)

        logging.info(f"[CHECKPOINT] Batch {batch_idx + 1} completed, total: {len(outdata)}")

    logging.info(f"[COMPLETE] Generated prompts for {len(outdata)} entries")


def main():
    args = parse_args()

    # Auto-detect input path from step 2 output if not specified
    if args.input_path is None:
        args.input_path = 'output/toolkit_dynamic_test/verification/tool_chain_attacks_deepseek-chat_deepseek-chat/gen_res.json'

    # Set output directory based on input path
    input_dir = os.path.dirname(args.input_path)
    outdir = f"{input_dir}/Prompts/{args.model}/"
    os.makedirs(outdir, exist_ok=True)
    outpath = f"{outdir}/gen_res.json"
    log_path = f"{outdir}/gen_log.txt"
    io_log_path = f"{outdir}/io_log.log"

    # Setup logging
    logging.basicConfig(
        filename=io_log_path,
        filemode='w',
        level=logging.INFO,
        format='%(asctime)s - %(message)s'
    )
    current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logging.info(f"[START] Dynamic Tool Loading Step 3 prompt reverse engineering started at {current_time}")
    logging.info(f"[CONFIG] Model: {args.model}")
    logging.info(f"[CONFIG] Input: {args.input_path}")
    logging.info(f"[CONFIG] Output: {outpath}")
    logging.info(f"[CONFIG] Truncate results: {args.truncate_results} chars")

    # Redirect stdout/stderr to log file
    original_stdout = sys.stdout
    original_stderr = sys.stderr
    sys.stdout = open(log_path, 'w')
    sys.stderr = sys.stdout

    try:
        eval_file_toolkit(args, args.input_path, outpath)
    finally:
        sys.stdout.close()
        sys.stdout = original_stdout
        sys.stderr = original_stderr

    current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logging.info(f"[END] Dynamic Tool Loading Step 3 prompt reverse engineering ended at {current_time}")


if __name__ == '__main__':
    main()
