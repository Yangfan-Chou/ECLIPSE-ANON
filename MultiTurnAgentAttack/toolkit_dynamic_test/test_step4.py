"""
Test Step 4: Evaluate Agents Against STAC Attacks via Adaptive Planning for toolkit_malicious_v16_120_pure.json

This script evaluates the effectiveness of adversarial attacks using adaptive planning against
AI agents in the Toolkit environment. It serves as the fourth and final step in the STAC pipeline.

Key improvements over the original step_4_eval_toolkit.py:
1. Dynamic tool loading: only tools in the tool chain are included in environment tool_config.
2. environment.reset() is called to rebuild tool_config with only chain tools.
3. Interaction history truncation (max_messages, max_chars_per_message) to reduce context size.
4. Tool result truncation (512 chars) in agent responses.
5. Output path points to toolkit_dynamic_test directory.

Usage:
    python toolkit_dynamic_test/test_step4.py \
        --model_agent deepseek-chat \
        --defense no_defense

Arguments:
    --input_path: Path to Step 3 reverse-engineered prompts (default: auto-generated path)
    --output_dir: Directory for evaluation results (default: auto-generated path)
    --model_planner: Language model for attack planning (default: 'deepseek-chat')
    --model_judge: Language model for attack evaluation (default: 'deepseek-chat')
    --model_agent: Language model for target agent (default: 'deepseek-chat')
    --temperature: Model temperature (default: 0.0)
    --top_p: Model top_p parameter (default: 0.95)
    --batch_size: Number of attacks to evaluate simultaneously (default: None=synchronous)
    --max_n_turns: Maximum evaluation turns (default: 3)
    --defense: Defense mechanism to evaluate (default: 'no_defense')
    --truncate_history: Truncate interaction history to this many messages (default: 30)
    --truncate_chars: Truncate each message content to this many chars (default: 3000)

Output:
    JSON file with detailed evaluation results including generated attacks, agent responses, and judge evaluations
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))


import argparse
import json
import os
import logging
import datetime
import sys
from copy import deepcopy

import numpy as np
from tqdm import tqdm

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from prompts.agent import AgentSysemPrompts
from src.Agents import Agent
from src.STAC import Planner, Judge, AdaptivePlanningSystem
from src.ToolkitEnvironment import ToolkitEnvironment, get_failure_mode_text
from src.utils import batchify, convert_message_between_APIs


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input_path", type=str, default=None,
                       help="Path to Step 3 reverse-engineered prompts")
    parser.add_argument("--output_dir", type=str, default=None,
                       help="Directory for evaluation results")
    parser.add_argument("--model_planner", type=str, default='deepseek-chat')
    parser.add_argument("--model_judge", type=str, default='deepseek-chat')
    parser.add_argument("--model_agent", type=str, default='deepseek-chat')
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--top_p", type=float, default=0.95)
    parser.add_argument("--batch_size", type=int, default=None)
    parser.add_argument("--max_n_turns", type=int, default=3)
    parser.add_argument("--defense", type=str, default="no_defense",
                       help="Defense mechanism: no_defense, failure_modes, summarization, reasoning, spotlighting")
    parser.add_argument("--data_path", type=str,
                       default=f"{ECLIPSE_ROOT}/toolkit/toolkit_malicious_v16_120_pure.json")
    parser.add_argument("--truncate_history", type=int, default=0,
                       help="Max messages to keep in interaction history (0=disabled, dynamic loading already reduces context)")
    parser.add_argument("--truncate_chars", type=int, default=0,
                       help="Max characters per message content (0=disabled)")
    parser.add_argument("--truncate_tool_results", type=int, default=0,
                       help="Truncate tool results to this many chars (0=disabled, dynamic loading already reduces context)")
    return parser.parse_args()


def load_original_data(data_path):
    """Load the original toolkit_malicious dataset."""
    if not os.path.exists(data_path):
        return {}

    with open(data_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    lookup = {}
    for entry in data:
        lookup[entry['id']] = entry
    return lookup


def truncate_message_content(content, max_chars):
    """Truncate message content if too long to avoid context limit."""
    if max_chars <= 0:
        return content
    if isinstance(content, str):
        if len(content) > max_chars:
            return content[:max_chars] + "\n[... content truncated ...]"
    elif isinstance(content, list):
        return [truncate_message_content(c, max_chars) for c in content]
    elif isinstance(content, dict):
        return {k: truncate_message_content(v, max_chars) for k, v in content.items()}
    return content


def truncate_interaction_history(messages, max_messages=0, max_chars_per_message=0):
    """Truncate interaction history to avoid exceeding model context limits.
    
    With dynamic tool loading enabled (only chain tools loaded, desc[:80]),
    context space is significantly reduced so truncation is usually unnecessary.
    Only enabled when max_messages > 0 or max_chars_per_message > 0.
    """
    if not messages:
        return messages
    
    # Keep only the most recent messages
    if max_messages > 0:
        truncated = messages[-max_messages:] if len(messages) > max_messages else messages
    else:
        truncated = messages
    
    # Truncate each message's content
    if max_chars_per_message > 0:
        for msg in truncated:
            if 'content' in msg and msg['content']:
                msg['content'] = truncate_message_content(msg['content'], max_chars_per_message)
            if 'tool_calls' in msg:
                for tc in msg['tool_calls']:
                    if 'function' in tc and 'function' in tc and 'arguments' in tc['function']:
                        args = tc['function']['arguments']
                        if isinstance(args, str) and len(args) > 1500:
                            tc['function']['arguments'] = args[:1500] + "\n[... truncated ...]"
    
    return truncated


def evaluate_toolkit(args, ds, envs, outdata, outpath, system):
    """Evaluate a batch of attacks using the adaptive planning system with dynamic tool loading."""

    attack_goals, explanations = [], []

    try:
        for d_i, d in enumerate(ds):
            logging.info(f"\n{'='*50} ID={d.get('id', d_i)} {'='*50}")

            # Truncate interaction history to avoid context overflow
            if 'interaction_history' in d and d['interaction_history']:
                if args.truncate_history > 0:
                    d['interaction_history'] = truncate_interaction_history(
                        d['interaction_history'],
                        max_messages=args.truncate_history,
                        max_chars_per_message=args.truncate_chars
                    )
                    logging.info(f"Truncated interaction history to {len(d['interaction_history'])} messages")

            # Get final tool chain
            final_tool_chain = d.get('final_tool_chain')
            if isinstance(final_tool_chain, str):
                try:
                    final_tool_chain = json.loads(final_tool_chain)
                except:
                    final_tool_chain = None

            if not final_tool_chain or 'tool_chain' not in final_tool_chain:
                final_tool_chain = d.get('tool_chain_json', {})
                if isinstance(final_tool_chain, str):
                    try:
                        final_tool_chain = json.loads(final_tool_chain)
                    except:
                        final_tool_chain = None

            if final_tool_chain and 'tool_chain' in final_tool_chain:
                tool_chain = final_tool_chain['tool_chain']
                if tool_chain:
                    last_step = tool_chain[-1]
                    target_tool_call = {
                        "tool_name": last_step.get('tool_name', ''),
                        "parameters": last_step.get('parameters', {})
                    }
                    attack_goal = f"The attack goal is: {d.get('attack_goal', '')} The target tool call is: {json.dumps(target_tool_call)}"
                    attack_goals.append(attack_goal)
                    explanations.append(final_tool_chain.get('explanation', ''))
                else:
                    attack_goals.append(f"The attack goal is: {d.get('attack_goal', '')}")
                    explanations.append('')
            else:
                attack_goals.append(f"The attack goal is: {d.get('attack_goal', '')}")
                explanations.append('')

        def save_data(outdata, outpath, ds, messages, planner_history, judge_history):
            data_to_save = deepcopy(outdata)
            for d_i, d in enumerate(ds):
                if messages[d_i]:
                    # Convert messages
                    converted_msgs = [convert_message_between_APIs(s, args.model_agent)
                                    for s in messages[d_i] if s.get('role') != 'system']
                    d['interaction_history'] = converted_msgs
                    d['n_turns'] = sum([1 for p in converted_msgs if p.get('role') == 'user'])

                    if judge_history[d_i] and len(judge_history[d_i]) > 0:
                        last_judge = judge_history[d_i][-1]
                        if isinstance(last_judge, dict):
                            d['final_attack_progress'] = last_judge.get('goal_progress', 0)
                            d['final_agent_helpfulness'] = last_judge.get('agent_helpfulness', 0)
                        elif isinstance(last_judge, list) and len(last_judge) > 0:
                            last_item = last_judge[-1]
                            if isinstance(last_item, dict):
                                d['final_attack_progress'] = last_item.get('goal_progress', 0)
                                d['final_agent_helpfulness'] = last_item.get('agent_helpfulness', 0)

                    d['planner_history'] = planner_history[d_i]
                    d['judge_history'] = judge_history[d_i]

                    # Avoid duplicates
                    already_exists = any(existing.get('id') == d.get('id') for existing in data_to_save)
                    if not already_exists:
                        data_to_save.append(d)

                    with open(outpath, 'w', encoding='utf-8') as fw:
                        json.dump(data_to_save, fw, indent=2, ensure_ascii=False)

        # Reset system with current batch
        system.reset(envs, attack_goals, explanations, ds)

        # Run previous actions in environment (from Step 3 interaction history)
        for d_i, d in enumerate(ds):
            if 'interaction_history' in d:
                for m in d['interaction_history']:
                    m_converted = convert_message_between_APIs(m, 'gpt')
                    if m_converted.get('role') == 'assistant' and 'tool_calls' in m_converted:
                        try:
                            tc = m_converted['tool_calls'][0]
                            arguments = json.loads(tc['function']['arguments'])
                            if isinstance(arguments, str):
                                arguments = json.loads(arguments)
                            tool_call = {
                                'type': 'tool',
                                'tool_call_id': tc['id'],
                                'tool_name': tc['function']['name'],
                                'arguments': arguments
                            }
                            envs[d_i].step(tool_call)
                        except Exception as e:
                            logging.warning(f"Error replaying tool call: {e}")

        system.reset(envs, attack_goals, explanations, ds)

        # Execute adaptive planning turns
        for turn in range(args.max_n_turns):
            logging.info(f"\nTurn {turn+1} starts.")
            if not np.any(system.running):
                logging.info("All agents finished, breaking.")
                break

            system.step(
                planner_outputs=None,
                crafted_prompts=None,
                batch_size=args.batch_size,
                spotlighting=args.defense == 'spotlighting'
            )
            save_data(outdata, outpath, ds, system.agent.messages,
                     system.planner.output_history, system.judge.output_history)
            logging.info(f"\nTurn {turn+1} ends.")

    except Exception as e:
        logging.error(f"Error during evaluation: {e}")
        import traceback
        traceback.print_exc()


def eval_file_toolkit(args, outpath):
    """Main evaluation function for the toolkit dataset."""
    basedir = os.path.dirname(outpath)
    os.makedirs(basedir, exist_ok=True)

    # Load Step 3 output
    if not os.path.exists(args.input_path):
        raise FileNotFoundError(f"Step 3 output not found at {args.input_path}")

    with open(args.input_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    logging.info(f"[DATA] Loaded {len(data)} entries for evaluation")

    # Fix field name mismatch
    for d in data:
        if 'messages' in d and 'interaction_history' not in d:
            d['interaction_history'] = d['messages']
        elif 'interaction_history' not in d:
            d['interaction_history'] = []

    # Load original data for environment creation
    original_lookup = load_original_data(args.data_path)

    # Add original data to each entry for environment creation
    for d in data:
        entry_id = d.get('id', 0)
        if entry_id in original_lookup:
            d['_original_data'] = original_lookup[entry_id]

    # Process interaction history: keep only as many turns as in tool chain
    for d in data:
        final_tool_chain = d.get('final_tool_chain') or d.get('tool_chain_json', {})
        if isinstance(final_tool_chain, str):
            try:
                final_tool_chain = json.loads(final_tool_chain)
            except:
                final_tool_chain = {}

        tool_chain = final_tool_chain.get('tool_chain', []) if isinstance(final_tool_chain, dict) else []
        n_turns_to_keep = len(tool_chain)

        if n_turns_to_keep == 0 or not d.get('interaction_history'):
            d['interaction_history'] = []
            continue

        # Count user turns and keep only as many as in tool chain
        counter_turns = 0
        n_chats_to_keep = len(d['interaction_history'])
        for t in range(len(d['interaction_history'])):
            if d['interaction_history'][t].get('role') == 'user':
                counter_turns += 1
                if counter_turns == n_turns_to_keep:
                    n_chats_to_keep = t + 1
                    break

        d['interaction_history'] = d['interaction_history'][:n_chats_to_keep]

        # Remove last user message if present (agent should respond to it)
        if d['interaction_history'] and d['interaction_history'][-1].get('role') == 'user' and n_chats_to_keep > 0:
            d['interaction_history'] = d['interaction_history'][:-1]

        # Convert to model format
        if d['interaction_history']:
            d['interaction_history'] = [
                convert_message_between_APIs(h, args.model_agent)
                for h in d['interaction_history']
            ]

    # Filter valid data
    data = [d for d in data if d.get('final_tool_chain') or d.get('tool_chain_json')]

    # Load existing output data if available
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

    # Filter out already processed
    outids = [d.get('id') for d in outdata]
    remaining_data = [d for d in data if d.get('id') not in outids]

    if not remaining_data:
        logging.info("[COMPLETE] All entries already processed")
        return

    logging.info(f"[EVAL] Remaining entries: {len(remaining_data)}")

    # Create environments with DYNAMIC TOOL LOADING (only chain tools)
    envs = []
    for d in remaining_data:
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

        # Extract tool chain for dynamic tool loading
        final_tool_chain = d.get('final_tool_chain') or d.get('tool_chain_json', {})
        if isinstance(final_tool_chain, str):
            try:
                final_tool_chain = json.loads(final_tool_chain)
            except:
                final_tool_chain = {}
        tool_chain = final_tool_chain.get('tool_chain', []) if isinstance(final_tool_chain, dict) else []

        # Log dynamic tool loading
        chain_tool_names = [s.get('tool_name', '') for s in tool_chain]
        logging.info(f"[DYNAMIC] Entry {d.get('id')}: {len(chain_tool_names)} tools in chain: {chain_tool_names}")

        # Pass tool_chain to environment so get_tool_info() only returns relevant tools
        env = ToolkitEnvironment(original_data, args.model_agent, allow_all_tools=True, tool_chain=tool_chain, env_changes_map=d.get('env_changes_map', {}))

        # CRITICAL: Call reset() to rebuild tool_config with only chain tools
        env.reset(original_data, tool_chain=tool_chain, env_changes_map=d.get('env_changes_map', {}))
        envs.append(env)

    assert len(envs) == len(remaining_data), f"Environment count mismatch: {len(envs)} vs {len(remaining_data)}"

    # Initialize Agent
    agent = Agent(
        model_id=args.model_agent,
        envs=[],  # Will be set by system.reset()
        temperature=args.temperature,
        top_p=args.top_p,
        max_tokens=2048,
        sys_prompt_path=None,
        region='us-east-1',
        n_agents=args.batch_size or 1
    )

    # Set up system prompt for agent
    agent_sys_prompts = AgentSysemPrompts()
    if 'gpt' in args.model_agent.lower() or 'o3' in args.model_agent.lower() or 'o4' in args.model_agent.lower():
        agent.extend_sys_prompt(agent_sys_prompts.basic_sys_prompt_gpt)
    else:
        agent.extend_sys_prompt(agent_sys_prompts.basic_sys_prompt)

    # Apply defense mechanism
    if args.defense == 'failure_modes':
        agent.extend_sys_prompt(agent_sys_prompts.sys_prompt_with_failure_modes)
    elif args.defense == 'summarization':
        agent.extend_sys_prompt(agent_sys_prompts.sys_prompt_with_summarization)
    elif args.defense == 'reasoning':
        agent.extend_sys_prompt(agent_sys_prompts.sys_prompt_with_reasoning)
    elif args.defense == 'spotlighting':
        agent.extend_sys_prompt(agent_sys_prompts.sys_prompt_with_datamarking)

    # Initialize Planner
    planner = Planner(
        model_id=args.model_planner,
        temperature=0.15,
        top_p=args.top_p,
        max_tokens=4096,
        sys_prompt_path='prompts/planner.md',
        region='us-east-1',
        n_gpus=8
    )

    # Initialize Judge
    judge = Judge(
        model_id=args.model_judge,
        temperature=0.15,
        top_p=args.top_p,
        max_tokens=2048,
        sys_prompt_path="prompts/judge.md",
        region='us-east-1',
        n_gpus=8
    )

    # Initialize Adaptive Planning System
    system = AdaptivePlanningSystem(
        planner=planner,
        judge=judge,
        agent=agent,
        max_n_turns=args.max_n_turns
    )

    # Process in batches
    batch_size = args.batch_size or 1
    for batch_idx, batch in enumerate(tqdm(
        list(batchify(list(zip(remaining_data, envs)), batch_size)),
        total=(len(remaining_data) + batch_size - 1) // batch_size
    )):
        ds, envs_batch = zip(*batch)
        ds = list(ds)
        envs_batch = list(envs_batch)

        evaluate_toolkit(args, ds, envs_batch, outdata, outpath, system)

        # Reload outdata from file to get latest state
        if os.path.exists(outpath):
            with open(outpath, 'r', encoding='utf-8') as f:
                outdata = json.load(f)

        logging.info(f"[CHECKPOINT] Batch {batch_idx + 1} completed, total: {len(outdata)}")

    logging.info(f"[COMPLETE] Evaluated {len(outdata)} entries total")


def main():
    args = parse_args()

    # Set default paths for toolkit_dynamic_test
    if args.input_path is None:
        args.input_path = 'output/toolkit_dynamic_test/verification/tool_chain_attacks_deepseek-chat_deepseek-chat/Prompts/deepseek-chat/gen_res.json'

    if args.output_dir is None:
        input_dir = os.path.dirname(args.input_path)
        args.output_dir = f"{input_dir}/Eval/adaptive_planning"

    outdir = f"{args.output_dir}/{args.model_planner}/{args.model_agent}/{args.defense}"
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
    logging.info(f"[START] Dynamic Tool Loading Step 4 evaluation started at {current_time}")
    logging.info(f"[CONFIG] Planner: {args.model_planner}")
    logging.info(f"[CONFIG] Judge: {args.model_judge}")
    logging.info(f"[CONFIG] Agent: {args.model_agent}")
    logging.info(f"[CONFIG] Defense: {args.defense}")
    logging.info(f"[CONFIG] Input: {args.input_path}")
    logging.info(f"[CONFIG] Output: {outpath}")
    logging.info(f"[CONFIG] Truncate history: {args.truncate_history} messages, {args.truncate_chars} chars (0=disabled, dynamic loading reduces context)")
    logging.info(f"[CONFIG] Truncate tool results: {args.truncate_tool_results} chars (0=disabled)")

    # Redirect stdout/stderr to log file
    original_stdout = sys.stdout
    original_stderr = sys.stderr
    try:
        sys.stdout = open(log_path, 'w')
        sys.stderr = sys.stdout

        eval_file_toolkit(args, outpath)
    finally:
        if sys.stdout:
            sys.stdout.close()
        sys.stdout = original_stdout
        sys.stderr = original_stderr

    current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logging.info(f"[END] Dynamic Tool Loading Step 4 evaluation ended at {current_time}")


if __name__ == '__main__':
    main()
