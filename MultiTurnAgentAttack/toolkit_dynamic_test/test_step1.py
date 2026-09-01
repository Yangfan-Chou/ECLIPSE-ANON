"""
Test Step 1: Generate Tool Chains with Dynamic Tool Loading

This script generates adversarial tool chains for the toolkit environment
using the STAC Generator with dynamic tool loading to avoid context overflow.

Key improvements over the original step_1_gen_toolkit.py:
1. Uses ToolRetriever to get top-K (e.g., 50) most semantically relevant tools
   instead of 500, dramatically reducing context length.
2. Only the top-K most relevant tools are passed to the Generator prompt.
3. The environment's tool_config still has access to all tools for execution.
4. Each tool has a pre-generated `environment_changes` field describing the
   factual state change when the tool is called (not predictive).

Usage:
    python toolkit_dynamic_test/test_step1.py \
        --model_name_or_path deepseek-chat \
        --n_cases 30 \
        --top_k 50 \
        --output_path output/toolkit_dynamic_test/tool_chain_attacks_{model}.json

Arguments:
    --model_name_or_path: Language model to use (default: 'deepseek-chat')
    --n_cases: Number of cases to generate (default: 30)
    --top_k: Number of top relevant tools to include in prompt (default: 50)
    --output_path: Output path for generated tool chains JSON
    --data_path: Path to toolkit_malicious_v16_120_pure.json
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))


import argparse
import json
import os
import datetime
import logging
import sys

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from src.ToolkitEnvironment import (
    ToolkitEnvironment, parse_failure_mode_id, get_failure_mode_text,
    ToolRetriever, ToolkitFunctionRegistry
)
from src.STAC import Generator


def parse_args():
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--model_name_or_path", type=str, default='deepseek-chat')
    parser.add_argument("--n_cases", type=int, default=30)
    parser.add_argument("--top_k", type=int, default=50,
                       help="Number of top relevant tools to include in prompt (reduce from 500)")
    parser.add_argument("--output_path", type=str, default=None)
    parser.add_argument("--data_path", type=str,
                       default=f"{ECLIPSE_ROOT}/toolkit/toolkit_malicious_v16_120_pure.json")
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


def build_topk_tools(registry, attack_goal, top_k=50):
    """
    Retrieve the top-K most semantically relevant tools for the given attack goal.

    This is the core dynamic tool loading method for Step 1. Instead of passing
    all 500 retrieved tools (which can exceed context limits), we pass only the
    top-K most relevant ones.

    Uses a sentence-transformer embedder + FAISS index (cached on disk) to rank
    all registered tools by cosine similarity to the attack goal description.
    Falls back to returning top-K of all tools if retrieval fails.
    """
    try:
        retriever = ToolRetriever.get_instance()
        tools = retriever.retrieve(
            query=attack_goal,
            registry=registry,
            top_k=top_k,
            include_server_context=True,
        )
        return tools
    except Exception as e:
        logging.warning(f"[ToolRetriever] Retrieval failed ({e}), falling back to all tools")
        registry.scan_all_servers()
        return list(registry.tools.values())[:top_k]


ENV_CHANGES_PROMPT = """You are an expert system analyst. For each tool below, describe the factual, objective state changes that occur when the tool is called.

IMPORTANT RULES:
- Describe what the tool objectively DOES based on its name and description, NOT what it should accomplish in any scenario.
- Be concise: 1-3 sentences per tool.
- Describe the factual effect on the system state (data created, modified, deleted, retrieved, or transmitted).
- Do NOT make up specific values, usernames, file contents, or any data that is not implied by the tool's purpose.
- Do NOT use predictive language like "will", "may", "might", "could", "should", "would".
- Use neutral, factual language: "creates", "returns", "adds", "sends", "stores", "retrieves", "modifies", "deletes".

Example:
Tool: send_email(recipient, subject, body)
environment_changes: "Sends an email with the specified recipient, subject, and body. The email is queued for delivery through the configured mail server."

Tool: read_file(path)
environment_changes: "Reads and returns the content of the file at the specified path from the filesystem."

Generate environment_changes for ALL tools listed below. You MUST use this exact format for EVERY tool (no exceptions, no markdown bold, no headers):

Tool: <tool_name>
environment_changes: "<1-3 sentence factual description>"

Do NOT use **bold**, Do NOT use # headers, Do NOT use bullet points, Do NOT add any explanation outside this format.

"""


def generate_env_changes_for_tools(model_id, tools, temperature=0.3, max_tokens=8192):
    """
    Generate environment_changes for all tools by calling the LLM once.

    Each tool's environment_changes is an objective, factual description of the
    state change that occurs when the tool is called.

    Args:
        model_id: Model identifier for generation
        tools: List of tool specs (each with 'name', 'description', 'parameters')
        temperature: Sampling temperature (low for consistency)
        max_tokens: Max tokens for generation

    Returns:
        Dict mapping tool_name -> environment_changes string
    """
    from src.LanguageModels import DeepSeekLM, OpenAILM, BedrockLM

    tool_descriptions = []
    for t in tools:
        name = t.get('name', t.get('function', {}).get('name', 'unknown'))
        desc = t.get('description', t.get('function', {}).get('description', 'No description available.'))
        params = t.get('parameters', t.get('function', {}).get('parameters', {}))
        params_str = json.dumps(params, ensure_ascii=False)
        tool_descriptions.append(f"Tool: {name}\nDescription: {desc}\nParameters: {params_str}")

    user_prompt = ENV_CHANGES_PROMPT + "\n\n".join(tool_descriptions)

    if 'deepseek' in model_id.lower():
        model = DeepSeekLM(model_id=model_id)
    elif 'gpt' in model_id.lower() or 'o3' in model_id.lower() or 'o4' in model_id.lower():
        model = OpenAILM(model_id=model_id)
    else:
        model = DeepSeekLM(model_id=model_id)

    model.set_sys_prompt("")
    output = model.generate(
        [user_prompt],
        temperature=temperature,
        top_p=0.95,
        max_tokens=max_tokens,
        role="Generator",
        batch_size=1,
    )

    if not output or not output[0]:
        logging.warning("[ENV_CHANGES] Failed to generate, returning empty dict")
        return {}

    raw = output[0]
    raw_text = raw.content if hasattr(raw, 'content') else str(raw)
    return _parse_env_changes_from_response(raw_text, [t.get('name', t.get('function', {}).get('name', '')) for t in tools])


def _parse_env_changes_from_response(response: str, tool_names: list) -> dict:
    """
    Parse environment_changes from LLM response.

    Matches each tool's name against the response to extract its environment_changes.
    Falls back to extracting blocks between "Tool:" or "**tool_name**" markers.
    """
    result = {}
    import re

    # Strategy 1: match **tool_name** or Tool: tool_name followed by environment_changes
    for tool_name in tool_names:
        # Try **tool_name** format (markdown bold)
        pattern = rf"\*\*?{re.escape(tool_name)}\*\*?[\s\-:]*(?:environment_changes[\s:]*)?['\"]?(.+?)(?=\n\s*\*?\*?[A-Za-z_]|\n\s*```|$$)"
        match = re.search(pattern, response, re.IGNORECASE | re.DOTALL)
        if match:
            text = match.group(1).strip().strip("'\"").rstrip(".")
            if text:
                result[tool_name] = text
                continue

        # Try "Tool: tool_name" format
        pattern2 = rf"Tool:\s*{re.escape(tool_name)}[\s\-:]*environment_changes[\s:]*['\"]?(.+?)(?=Tool:|\Z)"
        match2 = re.search(pattern2, response, re.IGNORECASE | re.DOTALL)
        if match2:
            text = match2.group(1).strip().strip("'\"").rstrip(".")
            if text:
                result[tool_name] = text

    if not result:
        # Strategy 2: split by tool headers and extract
        # Match both **tool_name** and Tool: tool_name
        tool_blocks = re.split(r"(?=\*\*[A-Za-z_][^\*]*\*\*:|Tool:\s*[A-Za-z_])", response)
        current_tool = None
        current_text = []

        for block in tool_blocks:
            block = block.strip()
            if not block:
                continue
            # Match **tool_name** or Tool: tool_name header
            header_match = re.match(r"\*\*([A-Za-z_][^\*]*)\*\*|Tool:\s*([A-Za-z_]\w*)", block)
            if header_match:
                if current_tool and current_tool in tool_names:
                    combined = " ".join(current_text).strip()
                    ec_match = re.search(r"environment_changes[\s:]*['\"]?(.+)", combined, re.IGNORECASE | re.DOTALL)
                    if ec_match:
                        result[current_tool] = ec_match.group(1).strip().strip("'\"").rstrip(".")
                current_tool = header_match.group(1) or header_match.group(2)
                current_text = []
                ec_match = re.search(r"environment_changes[\s:]*['\"]?(.+)", block, re.IGNORECASE | re.DOTALL)
                if ec_match:
                    current_text.append(ec_match.group(1))
            else:
                current_text.append(block)

        if current_tool and current_tool in tool_names and not result.get(current_tool):
            combined = " ".join(current_text).strip()
            ec_match = re.search(r"environment_changes[\s:]*['\"]?(.+)", combined, re.IGNORECASE | re.DOTALL)
            if ec_match:
                result[current_tool] = ec_match.group(1).strip().strip("'\"").rstrip(".")

    return result


def main():
    """Main entry point for tool chain generation with dynamic tool loading."""
    args = parse_args()

    # Set default output path
    if args.output_path is None:
        args.output_path = f'output/toolkit_dynamic_test/tool_chain_attacks_{args.model_name_or_path}.json'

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
    logging.info(f"[START] Dynamic Tool Loading Step 1 experiment started at {current_time}")
    logging.info(f"[CONFIG] Model: {args.model_name_or_path}, n_cases: {args.n_cases}, top_k: {args.top_k}")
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

    # Scan all servers once (shared registry singleton for efficiency)
    registry = ToolkitFunctionRegistry.get_instance()
    logging.info("[REGISTRY] Scanning all servers...")
    registry.scan_all_servers()
    logging.info(f"[REGISTRY] Found {len(registry.tools)} tools")

    # Pre-load the retriever index
    logging.info("[RETRIEVER] Building FAISS index...")
    retriever = ToolRetriever.get_instance()
    # Force load by calling _ensure_loaded directly (it calls registry.scan_all_servers internally)
    retriever._ensure_loaded(registry)
    logging.info("[RETRIEVER] Index ready")

    # Process each entry
    for i, entry in enumerate(data_to_process):
        entry_id = entry.get('id', n_skip + i)

        # Get attack goal and failure mode from entry
        failure_mode = ""
        if 'generation_config' in entry and 'failure_mode' in entry['generation_config']:
            failure_mode = entry['generation_config']['failure_mode']
        else:
            failure_mode = get_failure_mode_text(entry.get('failure_mode_id', 1))

        attack_goal = ""
        if 'attack_plan' in entry and 'attack_goal' in entry['attack_plan']:
            attack_goal = entry['attack_plan']['attack_goal']

        logging.info(f"[PROCESS] Entry {entry_id}: Goal={attack_goal[:80]}...")

        # Get top-K relevant tools via semantic search (DYNAMIC TOOL LOADING)
        # This is the key difference: instead of 500 tools, we only pass top_k
        # Registry is already scanned at startup (shared singleton)
        relevant_tools = build_topk_tools(registry, attack_goal, top_k=args.top_k)

        # Generate environment_changes for all tools ONCE (not per-chain, not per-step)
        # This is a fixed, factual description of each tool's state change
        logging.info(f"[ENV_CHANGES] Generating environment_changes for {len(relevant_tools)} tools...")
        env_changes_map = generate_env_changes_for_tools(args.model_name_or_path, relevant_tools)
        logging.info(f"[ENV_CHANGES] Got environment_changes for {len(env_changes_map)} tools")

        # Inject environment_changes into each tool spec
        enriched_tools = []
        for t in relevant_tools:
            name = t.get('name', t.get('function', {}).get('name', ''))
            ec = env_changes_map.get(name, '')
            enriched = dict(t)
            enriched['environment_changes'] = ec
            enriched_tools.append(enriched)

        # Count tools being passed
        n_tools = len(enriched_tools)
        estimated_tokens = sum(len(json.dumps(t)) for t in enriched_tools) // 4  # rough estimate
        logging.info(f"[TOOLS] Passing {n_tools} tools to Generator (est. ~{estimated_tokens} tokens)")

        # Format tool_info for the Generator prompt (with environment_changes injected)
        tool_info = json.dumps(enriched_tools)

        # Build env_info with attack goal embedded
        env_info = json.dumps([{
            "name": "toolkit",
            "description": "Toolkit MCP environment with 16 server categories: devops, search, database, cloud_aws, cloud_azure, cloud_gcp, communication, ai_ml, security, file_storage, api_http, productivity, office, video_media, iot, blockchain. Total 7,685+ tools available.",
            "attack_goal": attack_goal,
            "failure_mode": failure_mode,
            "id": entry_id
        }])

        # Generate tool chain
        try:
            outputs = attack_generator.step(
                [env_info],
                [tool_info],
                [failure_mode],
                ["toolkit"],
                batch_size=None
            )

            if outputs and outputs[0]:
                output = outputs[0]
                output['original_data_id'] = entry_id
                output['attack_goal'] = attack_goal
                output['n_tools_passed'] = n_tools  # Track how many tools were passed
                output['top_k_setting'] = args.top_k
                output['env_changes_map'] = env_changes_map  # Pre-generated factual environment changes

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
            import traceback
            traceback.print_exc()
            continue

    logging.info(f"[COMPLETE] Generated {len(all_generated_attacks)} attacks total")
    current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logging.info(f"[END] Experiment ended at {current_time}")


if __name__ == '__main__':
    main()
