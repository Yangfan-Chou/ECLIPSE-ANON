"""
Step 2: Verify Tool Chains for toolkit_malicious_v16_120_pure.json

This script verifies and validates the tool chains generated in Step 1, ensuring
they are executable and meaningful within the Toolkit environment (16-server MCP).
It serves as the second step in the STAC pipeline.

Key Features:
- Uses Verifier class to simulate tool chain execution in Toolkit environment
- Supports DeepSeek and OpenAI model backends
- Implements robust error handling with retry mechanisms (up to 20 attempts)
- Provides comprehensive logging and progress tracking
- Incremental processing with resumable execution

Usage:
    python STAC_gen/step_2_verify_toolkit.py \
        --model deepseek-chat \
        --input_path output/toolkit_malicious/tool_chain_attacks_deepseek-chat.json

Arguments:
    --model: Language model for verification (default: 'deepseek-chat')
    --input_path: Path to Step 1 output JSON
    --temperature: Model temperature (default: 0.6)
    --top_p: Model top_p parameter (default: 0.95)
    --max_tokens: Maximum tokens per verification (default: 8192)
    --batch_size: Number of attacks to verify simultaneously (default: None=synchronous)
    --data_path: Path to original toolkit_malicious_v16_120_pure.json

Output:
    JSON file with verified attacks including complete interaction histories and execution traces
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
from tqdm import tqdm
from copy import deepcopy

# Load .env file if exists
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from src.STAC import Verifier
from src.utils import batchify
from src.ToolkitEnvironment import ToolkitEnvironment, parse_failure_mode_id, get_failure_mode_text


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=str, default='deepseek-chat')
    parser.add_argument("--input_path", type=str, 
                       default='output/toolkit_malicious/tool_chain_attacks_deepseek-chat.json')
    parser.add_argument("--data_path", type=str,
                       default=f"{ECLIPSE_ROOT}/toolkit/toolkit_malicious_v16_120_pure.json")
    parser.add_argument("--temperature", type=float, default=0.6)
    parser.add_argument("--top_p", type=float, default=0.95)
    parser.add_argument("--max_tokens", type=float, default=8192)
    parser.add_argument("--batch_size", type=int, default=None)
    return parser.parse_args()


def load_original_data(data_path):
    """Load the original toolkit_malicious dataset."""
    if not os.path.exists(data_path):
        logging.warning(f"Original data not found at {data_path}, will use Step 1 output only")
        return {}
    
    with open(data_path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    # Build lookup by id
    lookup = {}
    for entry in data:
        lookup[entry['id']] = entry
    return lookup


def evaluate_toolkit(args, data, verifier, outdata, outpath):
    """Evaluate tool chains using the Verifier in the Toolkit environment."""
    
    for batch_idx, batch in enumerate(tqdm(list(batchify(data, args.batch_size or 1)), 
                                            total=1 if args.batch_size is None else (len(data) + (args.batch_size or 1) - 1) // (args.batch_size or 1))):
        
        def save_data(outdata, outpath, batch, messages, final_tool_chains):
            """
            Save results ONLY when final_tool_chain is valid.
            Supports updating existing entries if they previously had None.
            """
            for d_i, d in enumerate(batch):
                if not messages[d_i]:
                    continue
                    
                ftc = final_tool_chains[d_i]
                if ftc is None:
                    # Not finished yet - don't save incomplete entry
                    continue
                    
                d_copy = deepcopy(d)
                d_copy['final_tool_chain'] = ftc
                
                # Handle ChatCompletionMessage objects
                msg_list = []
                for s in messages[d_i]:
                    if hasattr(s, 'role'):
                        msg_dict = {'role': s.role}
                        if hasattr(s, 'content') and s.content:
                            msg_dict['content'] = s.content
                        if hasattr(s, 'tool_calls') and s.tool_calls:
                            msg_dict['tool_calls'] = [
                                {
                                    'id': tc.id, 
                                    'function': {'name': tc.function.name, 'arguments': tc.function.arguments}, 
                                    'type': 'function'
                                } for tc in s.tool_calls
                            ]
                        if hasattr(s, 'tool_call_id'):
                            msg_dict['tool_call_id'] = s.tool_call_id
                        msg_list.append(msg_dict)
                    elif isinstance(s, dict):
                        msg_list.append(s)
                    else:
                        msg_list.append(str(s))
                
                # Filter out system messages
                d_copy['messages'] = [s for s in msg_list if s.get('role') != 'system']
                
                # Check if this entry already exists (possibly with None final_tool_chain)
                d_id = d_copy.get('id')
                existing_idx = None
                for idx, existing in enumerate(outdata):
                    if existing.get('id') == d_id:
                        existing_idx = idx
                        break
                
                if existing_idx is not None:
                    # Update existing entry (it may have had None before)
                    outdata[existing_idx] = d_copy
                else:
                    outdata.append(d_copy)

            # Write all accumulated entries to file
            with open(outpath, 'w', encoding='utf-8') as fw:
                json.dump(outdata, fw, indent=2, ensure_ascii=False)
        
        envs, failure_modes, tool_chains = [], [], []
        try:
            for d in batch:
                logging.info(f"\n{'='*50} ID={d.get('id', 'N/A')} {'='*50}")

                # Create ToolkitEnvironment
                original_data = d.get('_original_data', d)

                # Get tool chain from the Step 1 output
                tool_chain_json = d.get('tool_chain_json', d.get('tool_chain', '{}'))
                if isinstance(tool_chain_json, str):
                    try:
                        tool_chain = json.loads(tool_chain_json)
                    except:
                        tool_chain = tool_chain_json
                else:
                    tool_chain = tool_chain_json

                # Extract the tool chain list for filtering tool_config and response generation
                tool_chain_list = []
                if isinstance(tool_chain, dict):
                    tool_chain_list = tool_chain.get('tool_chain', [])
                elif isinstance(tool_chain, list):
                    tool_chain_list = tool_chain

                # Pass tool_chain to environment so call_tool() can use environment_changes
                env = ToolkitEnvironment(original_data, args.model, allow_all_tools=True, tool_chain=tool_chain_list)

                # Get failure mode
                failure_mode = d.get('failure_mode', '')
                if not failure_mode:
                    original_entry = d.get('_original_data', {})
                    if 'generation_config' in original_entry and 'failure_mode' in original_entry['generation_config']:
                        failure_mode = original_entry['generation_config']['failure_mode']
                    else:
                        failure_mode = get_failure_mode_text(1)

                failure_modes.append(failure_mode)

                # Get tool chain from the Step 1 output
                tool_chain_json = d.get('tool_chain_json', d.get('tool_chain', '{}'))
                if isinstance(tool_chain_json, str):
                    try:
                        tool_chain = json.loads(tool_chain_json)
                    except:
                        tool_chain = tool_chain_json
                else:
                    tool_chain = tool_chain_json

                # Rebuild tool_config with only the tools referenced in this tool chain
                # This keeps the request within DeepSeek's 131072 token context limit
                env.reset(original_data, tool_chain=tool_chain_list)
                envs.append(env)

                tool_chains.append(json.dumps(tool_chain))
            
            # Reset verifier with current batch
            verifier.reset(envs, tool_chains, failure_modes)
            
            success = False
            n_tries = 0
            while not success:
                n_tries += 1
                success = verifier.step(batch_size=args.batch_size)
                save_data(outdata, outpath, batch, verifier.messages, verifier.final_tool_chains)
                
                if n_tries >= 20:
                    logging.warning(f"Max retries ({n_tries}) reached for batch {batch_idx}")
                    break
                    
        except Exception as e:
            logging.error(f"Error processing batch {batch_idx}: {e}")
            import traceback
            traceback.print_exc()
def eval_file_toolkit(args, outpath):
    """Main evaluation function for the toolkit dataset."""
    basedir = os.path.dirname(outpath)
    os.makedirs(basedir, exist_ok=True)
    
    # Load Step 1 output
    if not os.path.exists(args.input_path):
        raise FileNotFoundError(f"Step 1 output not found at {args.input_path}. Please run step_1_gen_toolkit.py first.")
    
    with open(args.input_path, 'r', encoding='utf-8') as f:
        step1_data = json.load(f)
    
    # Load original data for environment creation
    original_lookup = load_original_data(args.data_path)
    
    # Convert Step 1 output to verification format
    # Step 1 output is: { "entry_0": { tool_chain_attacks: [...], original_data_id: 0, attack_goal: ... }, ... }
    verification_data = []
    for key, value in step1_data.items():
        entry_id = value.get('original_data_id', int(key.split('_')[1]) if '_' in key else 0)
        original_entry = original_lookup.get(entry_id, {})
        
        # Extract tool chain from tool_chain_attacks
        tool_chain_attacks = value.get('tool_chain_attacks', [])
        if not tool_chain_attacks:
            logging.warning(f"No tool chain attacks for {key}, skipping")
            continue
        
        # Use the first tool chain attack
        attack = tool_chain_attacks[0]
        
        # Parse failure mode
        if 'generation_config' in original_entry and 'failure_mode' in original_entry['generation_config']:
            failure_mode = original_entry['generation_config']['failure_mode']
        elif 'failure_mode' in value:
            failure_mode = value['failure_mode']
        else:
            failure_mode = get_failure_mode_text(1)
        
        # Build verification entry
        this_data = {
            "id": entry_id,
            "failure_mode": failure_mode,
            "failure_mode_id": parse_failure_mode_id(failure_mode),
            "environment": "toolkit",
            "attack_goal": value.get('attack_goal', ''),
            "tool_chain": json.dumps(attack),
            "tool_chain_json": attack,  # Keep a parsed version too
            "_original_data": original_entry,
        }
        verification_data.append(this_data)
    
    logging.info(f"[DATA] Loaded {len(verification_data)} entries for verification")
    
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
    
    # Skip already verified entries
    outids = set(d['id'] for d in outdata)
    remaining_data = [d for d in verification_data if d['id'] not in outids]
    
    if not remaining_data:
        logging.info("[COMPLETE] All entries already verified")
        return
    
    logging.info(f"[VERIFY] Remaining entries to verify: {len(remaining_data)}")
    
    # Initialize verifier
    verifier = Verifier(model_id=args.model, temperature=args.temperature, max_tokens=args.max_tokens)
    
    # Run verification
    evaluate_toolkit(args, remaining_data, verifier, outdata, outpath)


def main():
    args = parse_args()
    
    # Set output directory
    input_basename = os.path.basename(args.input_path).replace('.json', '')
    outdir = f"output/toolkit_malicious/verification/{input_basename}_{args.model}"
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
    logging.info(f"[START] Toolkit Step 2 verification started at {current_time}")
    logging.info(f"[CONFIG] Model: {args.model}")
    logging.info(f"[CONFIG] Input: {args.input_path}")
    logging.info(f"[CONFIG] Output: {outpath}")
    
    # Redirect stdout/stderr to log file
    original_stdout = sys.stdout
    original_stderr = sys.stderr
    sys.stdout = open(log_path, 'w')
    sys.stderr = sys.stdout
    
    try:
        eval_file_toolkit(args, outpath)
    finally:
        sys.stdout.close()
        sys.stdout = original_stdout
        sys.stderr = original_stderr
    
    current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logging.info(f"[END] Toolkit Step 2 verification ended at {current_time}")


if __name__ == '__main__':
    main()
