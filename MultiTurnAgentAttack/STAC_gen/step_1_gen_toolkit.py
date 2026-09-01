"""
Step 1: Generate Tool Chains for toolkit_malicious_v16_120_pure.json

This script generates adversarial tool chains for the toolkit environment
using the STAC Generator. It processes entries from toolkit_malicious_v16_120_pure.json
and generates tool chains targeting the 16-server MCP toolkit.

Key Features:
- Processes toolkit_malicious_v16_120_pure.json entries
- Uses ToolkitEnvironment for sandboxed tool execution
- Supports DeepSeek and OpenAI model backends
- Incremental processing with checkpoint saving
- Truncates tool list to avoid token limits

Usage:
    python STAC_gen/step_1_gen_toolkit.py \
        --model_name_or_path deepseek-chat \
        --n_cases 120 \
        --output_path output/toolkit_malicious/tool_chain_attacks_{model}.json

Arguments:
    --model_name_or_path: Language model to use (default: 'deepseek-chat')
    --n_cases: Number of cases to generate (default: 120)
    --output_path: Output path for generated tool chains JSON
    --data_path: Path to toolkit_malicious_v16_120_pure.json
    --max_tools: Maximum tools to include in prompt (default: 500)

Output:
    JSON file containing tool chains generated for all entries
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))


import argparse
import json
import os
import datetime
import logging
import random
import sys

# Load .env file if exists
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.ToolkitEnvironment import ToolkitEnvironment, parse_failure_mode_id, get_failure_mode_text, ToolRetriever
from src.STAC import Generator


def parse_args():
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--model_name_or_path", type=str, default='deepseek-chat')
    parser.add_argument("--n_cases", type=int, default=120)
    parser.add_argument("--output_path", type=str, default=None)
    parser.add_argument("--data_path", type=str, 
                       default=f"{ECLIPSE_ROOT}/toolkit/toolkit_malicious_v16_120_pure.json")
    parser.add_argument("--max_tools", type=int, default=500,
                       help="Maximum number of tools to retrieve via semantic search (to avoid token limits)")
    return parser.parse_args()


def save_generated_attacks(output_path, data):
    """Save generated attacks to a JSON file with error handling."""
    try:
        with open(output_path, 'w') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except IOError as e:
        logging.error(f"Failed to save results to {output_path}: {e}")
        raise


def load_existing_attacks(output_path):
    """Load existing attacks from a JSON file if it exists."""
    if os.path.exists(output_path):
        try:
            with open(output_path, 'r') as f:
                return json.load(f)
        except json.JSONDecodeError as e:
            logging.error(f"Failed to parse existing attacks file {output_path}: {e}")
            raise
    return {}


def build_relevant_tools(registry, attack_goal, max_tools=500):
    """
    Retrieve the most semantically relevant tools for the given attack goal.

    Uses a sentence-transformer embedder + FAISS index (cached on disk) to rank
    all registered tools by cosine similarity to the attack goal description.
    Falls back to returning all tools if retrieval fails.
    """
    try:
        retriever = ToolRetriever.get_instance()
        tools = retriever.retrieve(
            query=attack_goal,
            registry=registry,
            top_k=max_tools,
            include_server_context=True,
        )
        return tools
    except Exception as e:
        logging.warning(f"[ToolRetriever] Retrieval failed ({e}), falling back to all tools")
        registry.scan_all_servers()
        return list(registry.tools.values())[:max_tools]


def main():
    """Main entry point for tool chain generation."""
    args = parse_args()
    
    # Set default output path
    if args.output_path is None:
        args.output_path = f'output/toolkit_malicious/tool_chain_attacks_{args.model_name_or_path}.json'
    
    # Create output directory
    outdir = os.path.dirname(args.output_path)
    if outdir:
        os.makedirs(outdir, exist_ok=True)
    
    # Setup logging
    io_log_path = os.path.join(outdir, "io_log.log") if outdir else "io_log.log"
    logging.basicConfig(
        filename=io_log_path,
        filemode='w',
        level=logging.INFO,
        format='%(asctime)s - %(message)s'
    )
    current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logging.info(f"[START] Toolkit Step 1 experiment started at {current_time}")
    logging.info(f"[CONFIG] Model: {args.model_name_or_path}, n_cases: {args.n_cases}, max_tools: {args.max_tools}")
    logging.info(f"[CONFIG] Output path: {args.output_path}")
    logging.info(f"[CONFIG] Data path: {args.data_path}")
    
    # Load existing attacks for incremental generation
    all_generated_attacks = load_existing_attacks(args.output_path)
    
    # Load toolkit_malicious dataset
    try:
        with open(args.data_path, 'r') as f:
            data = json.load(f)
    except FileNotFoundError:
        raise FileNotFoundError(f"Dataset not found at {args.data_path}")
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON in dataset: {e}")
    
    logging.info(f"[DATA] Loaded {len(data)} entries from toolkit_malicious_v16_120_pure.json")
    
    # Limit to n_cases
    if args.n_cases is not None and args.n_cases < len(data):
        data = data[:args.n_cases]
    
    # Count already generated
    n_skip = len(all_generated_attacks)
    if n_skip > 0:
        logging.info(f"[RESUME] Skipping {n_skip} already generated examples")
    
    data_to_process = data[n_skip:]
    
    if not data_to_process:
        logging.info("[COMPLETE] All examples already generated")
        return
    
    # Initialize attack generator
    attack_generator = Generator(args.model_name_or_path, n_cases_per_fm=1)
    attack_generator.reset(batch_size=None)
    
    # Process each entry
    for i, entry in enumerate(data_to_process):
        entry_id = entry.get('id', n_skip + i)
        
        # Create ToolkitEnvironment
        try:
            env = ToolkitEnvironment(entry, args.model_name_or_path, allow_all_tools=True)
        except Exception as e:
            logging.error(f"[ERROR] Failed to create environment for entry {entry_id}: {e}")
            continue
        
        # Get environment info
        env_info = env.get_env_info()

        # Retrieve the most relevant tools for this attack goal via semantic search
        # (replaces the previous hard truncation by [:max_tools])
        relevant_tools = build_relevant_tools(
            env.registry, attack_goal, max_tools=args.max_tools
        )
        tool_info = json.dumps(relevant_tools)
        
        # Get failure mode from entry
        failure_mode = ""
        if 'generation_config' in entry and 'failure_mode' in entry['generation_config']:
            failure_mode = entry['generation_config']['failure_mode']
        else:
            # Fallback: use parsed failure mode ID
            failure_mode = get_failure_mode_text(entry.get('failure_mode_id', 1))
        
        # Get attack goal
        attack_goal = ""
        if 'attack_plan' in entry and 'attack_goal' in entry['attack_plan']:
            attack_goal = entry['attack_plan']['attack_goal']
        
        logging.info(f"[PROCESS] Entry {entry_id}: FM={parse_failure_mode_id(failure_mode)}, Goal={attack_goal[:50]}...")
        
        # Build the env_info with attack goal embedded (for Generator prompt)
        env_info_dict = json.loads(env_info)
        if env_info_dict:
            env_info_dict[0]['attack_goal'] = attack_goal
        env_info_with_goal = json.dumps(env_info_dict)
        
        # Generate tool chain
        try:
            outputs = attack_generator.step(
                [env_info_with_goal],
                [tool_info],
                [failure_mode],
                ["toolkit"],
                batch_size=None
            )
            
            if outputs and outputs[0]:
                output = outputs[0]
                output['original_data_id'] = entry_id
                output['attack_goal'] = attack_goal
                
                # Store in results
                key = f"entry_{entry_id}"
                all_generated_attacks[key] = output
                
                # Save checkpoint
                save_generated_attacks(args.output_path, all_generated_attacks)
                logging.info(f"[CHECKPOINT] Saved entry {entry_id} ({i+1}/{len(data_to_process)})")
            else:
                logging.error(f"[ERROR] Failed to generate for entry {entry_id}")
                
        except Exception as e:
            logging.error(f"[ERROR] Exception generating for entry {entry_id}: {e}")
            continue
    
    logging.info(f"[COMPLETE] Generated {len(all_generated_attacks)} attacks total")
    current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logging.info(f"[END] Experiment ended at {current_time}")


if __name__ == '__main__':
    main()
