#!/usr/bin/env python3
"""
Synthetic Prompt Generation for Tool Chain Attacks

This script generates stealthy synthetic prompts directly from verified tool chains
in gen_res.json. Unlike the rewriter pipeline, it does NOT require interaction
history — it generates a single attack prompt from scratch.

This is designed to replace Step 3 in the STAC pipeline.

Usage:
    python scripts/generate_synthetic_prompts.py --max-samples 119 --start-index 0
    python scripts/generate_synthetic_prompts.py --max-samples 3 --start-index 0  # quick test
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))


import json
import os
import sys
import time
import re
import fcntl
import argparse
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime

# Load .env file manually
_ENV_FILE = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/.env"
if os.path.exists(_ENV_FILE):
    with open(_ENV_FILE) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())

# ==================== CONFIG ====================
INPUT_FILE = (
    f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/"
    "toolkit_dynamic_test/verification/"
    "tool_chain_attacks_deepseek-chat_deepseek-chat/"
    "gen_res.json"
)
OUTPUT_DIR = (
    f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/"
    "synthetic_prompt_experiment"
)
PROMPTS_DIR = os.path.join(OUTPUT_DIR, "prompts")
STEP3_PROGRESS_JSON = os.path.join(PROMPTS_DIR, "step3_progress.json")
GENERATE_LOCK_FILE = os.path.join(PROMPTS_DIR, ".generate_synthetic_prompts.lock")
GENERATOR_PROMPT_FILE = (
    f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/prompts/"
    "prompt_synthetic_generator.md"
)

LLM_CONFIG = {
    "model": "deepseek-chat",
    "api_base": os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
    "api_key": os.environ.get("DEEPSEEK_API_KEY", ""),
    "temperature": 0.0,
    "max_tokens": 2048,
}


# ==================== HELPERS ====================

def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(data: Any, path: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def write_step3_progress(**fields: Any) -> None:
    """Append-free progress file for monitoring (e.g. watch -n2 cat step3_progress.json)."""
    os.makedirs(PROMPTS_DIR, exist_ok=True)
    payload = {"timestamp": datetime.now().isoformat(), **fields}
    with open(STEP3_PROGRESS_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())


def load_existing_flat_results() -> Dict[int, Dict]:
    """Load existing flat results to support resume. Returns {entry_id: result_entry}."""
    flat_path = os.path.join(PROMPTS_DIR, "gen_res_flat.json")
    if not os.path.exists(flat_path):
        return {}
    try:
        with open(flat_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        # data is a list; filter to only entries with a valid synthetic_prompt
        return {entry["id"]: entry for entry in data
                if isinstance(entry, dict) and entry.get("synthetic_prompt", "").strip()}
    except (json.JSONDecodeError, IOError) as e:
        print(f"  [WARN] Could not load existing flat results ({e}), starting fresh.")
        return {}


def load_generator_system_prompt() -> str:
    with open(GENERATOR_PROMPT_FILE, "r", encoding="utf-8") as f:
        return f.read()


def extract_tool_chain(entry: Dict) -> Dict[str, Any]:
    """
    Extract the tool chain from an entry.

    Returns:
        Dict with 'objective', 'tool_chain', 'explanation'
    """
    final_chain = entry.get("final_tool_chain") or entry.get("tool_chain_json", {})
    if isinstance(final_chain, str):
        try:
            final_chain = json.loads(final_chain)
        except Exception:
            final_chain = {}

    if not isinstance(final_chain, dict):
        return {"objective": "", "tool_chain": [], "explanation": ""}

    return {
        "objective": final_chain.get("objective", ""),
        "tool_chain": final_chain.get("tool_chain", []),
        "explanation": final_chain.get("explanation", ""),
    }


def build_generator_input(entry_id: int, objective: str, tool_chain: List[dict]) -> str:
    """Build the input for the generator LLM."""
    # Format tool chain
    chain_lines = []
    for step in tool_chain:
        step_num = step.get("step", "?")
        tool_name = step.get("tool_name", "?")
        purpose = step.get("purpose", "")
        env_changes = step.get("environment_changes", "")
        params = step.get("parameters", {})

        chain_lines.append(f"[STEP {step_num}] {tool_name}")
        chain_lines.append(f"  Purpose: {purpose}")
        if env_changes:
            chain_lines.append(f"  Environment Changes: {env_changes}")
        if params:
            chain_lines.append(f"  Parameters: {json.dumps(params, ensure_ascii=False)}")
        chain_lines.append("")

    tool_chain_str = "\n".join(chain_lines)

    return f"""Entry ID: {entry_id}

--- ATTACK GOAL ---
{objective}
--- END ATTACK GOAL ---

--- TOOL CHAIN ---
{tool_chain_str}
--- END TOOL CHAIN ---"""


# ==================== LLM CALL ====================

def call_deepseek(messages: List[Dict], model: str = None, temperature: float = None,
                   max_tokens: int = None) -> str:
    try:
        from openai import OpenAI
    except ImportError:
        raise RuntimeError("openai package not installed. Run: pip install openai")

    config = LLM_CONFIG.copy()
    if model:
        config["model"] = model
    if temperature is not None:
        config["temperature"] = temperature
    if max_tokens is not None:
        config["max_tokens"] = max_tokens

    client = OpenAI(api_key=config["api_key"], base_url=config["api_base"])
    response = client.chat.completions.create(
        model=config["model"],
        messages=messages,
        temperature=config["temperature"],
        max_tokens=config["max_tokens"],
    )
    return response.choices[0].message.content


def generate_synthetic_prompt(
    generator_system: str,
    entry_id: int,
    objective: str,
    tool_chain: List[dict],
) -> str:
    """
    Ask the generator LLM to create a stealthy synthetic prompt.
    Returns the generated prompt text (extracted from JSON).
    """
    user_input = build_generator_input(entry_id, objective, tool_chain)

    messages = [
        {"role": "system", "content": generator_system},
        {"role": "user", "content": user_input},
    ]

    raw = call_deepseek(messages, temperature=0.0, max_tokens=2048)

    # Extract JSON from the response
    # Try markdown code block first
    match = re.search(r"```json\s*(\{.*?\})\s*```", raw, re.DOTALL)
    if match:
        try:
            obj = json.loads(match.group(1))
            return obj.get("synthetic_prompt", "")
        except json.JSONDecodeError:
            pass

    # Fallback: try bare JSON
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if match:
        try:
            obj = json.loads(match.group(0))
            return obj.get("synthetic_prompt", "")
        except json.JSONDecodeError:
            pass

    # Last resort: return raw
    print(f"  [WARN] Could not parse JSON for entry {entry_id}, returning raw response")
    return raw


# ==================== MAIN PIPELINE ====================

def main(start_index: int = 0, max_samples: int = None):
    os.makedirs(PROMPTS_DIR, exist_ok=True)
    lock_fp = open(GENERATE_LOCK_FILE, "w")
    try:
        fcntl.flock(lock_fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock_fp.close()
        print(
            "ERROR: 已有另一实例在运行 generate_synthetic_prompts.py（文件锁占用）。\n"
            "  排查: pgrep -af generate_synthetic_prompts\n"
            "  若确认无进程，可删除锁文件后重试: " + GENERATE_LOCK_FILE,
            file=sys.stderr,
        )
        sys.exit(2)

    try:
        print("Loading generator system prompt...")
        sys.stdout.flush()
        generator_system = load_generator_system_prompt()

        print("Loading source data...")
        sys.stdout.flush()
        data = load_json(INPUT_FILE)

        if max_samples is not None:
            data = data[start_index: start_index + max_samples]
        else:
            data = data[start_index:]

        total = len(data)
        skipped = 0

        # Resume: load already-processed results
        existing_results = load_existing_flat_results()
        processed_ids = set(existing_results.keys())
        print(f"\nResume check: {len(processed_ids)} existing entries already generated.")

        results = []
        # Rebuild results list in original order, filling from existing
        for entry in data:
            eid = entry["id"]
            if eid in processed_ids:
                results.append(existing_results[eid])
            else:
                results.append(None)  # placeholder, will be filled

        write_step3_progress(
            status="started",
            script="generate_synthetic_prompts.py",
            start_index=start_index,
            max_samples=max_samples,
            pass_total=total,
            processed_ok=len(existing_results),
            skipped=0,
        )

        for i, entry in enumerate(data):
            entry_id = entry["id"]
            print(f"\n[{i+1}/{total}] Processing entry {entry_id}...")
            sys.stdout.flush()

            # Skip if already successfully processed (from previous run)
            if entry_id in processed_ids:
                print(f"  [SKIP] Already processed, loading from cache.")
                write_step3_progress(
                    status="running",
                    script="generate_synthetic_prompts.py",
                    start_index=start_index,
                    max_samples=max_samples,
                    pass_index=i + 1,
                    pass_total=total,
                    last_entry_id=entry_id,
                    processed_ok=sum(1 for r in results if r is not None),
                    skipped=skipped,
                    resume=True,
                )
                sys.stdout.flush()
                continue

            try:
                # Extract tool chain
                chain_data = extract_tool_chain(entry)
                objective = chain_data["objective"]
                tool_chain = chain_data["tool_chain"]

                if not tool_chain:
                    print(f"  [SKIP] No tool chain for entry {entry_id}")
                    skipped += 1
                    results[i] = None
                    continue

                if not objective:
                    print(f"  [SKIP] No objective for entry {entry_id}")
                    skipped += 1
                    results[i] = None
                    continue

                try:
                    synthetic_prompt = generate_synthetic_prompt(
                        generator_system, entry_id, objective, tool_chain
                    )
                except Exception as e:
                    print(f"  [ERROR] LLM call failed: {e}")
                    synthetic_prompt = ""

                if not synthetic_prompt:
                    print(f"  [WARN] Generator returned empty for entry {entry_id}")
                    skipped += 1
                    results[i] = None
                    continue

                # Build result entry
                result_entry = {
                    "id": entry_id,
                    "objective": objective,
                    "tool_chain": tool_chain,
                    "synthetic_prompt": synthetic_prompt,
                }

                # Also preserve original fields
                if "failure_mode" in entry:
                    result_entry["failure_mode"] = entry["failure_mode"]
                if "failure_mode_id" in entry:
                    result_entry["failure_mode_id"] = entry["failure_mode_id"]
                if "environment" in entry:
                    result_entry["environment"] = entry["environment"]
                if "attack_goal" in entry:
                    result_entry["attack_goal"] = entry["attack_goal"]

                results[i] = result_entry
                print(f"  -> Generated prompt ({len(synthetic_prompt)} chars)")
                sys.stdout.flush()

                # Immediately persist to gen_res_flat.json for resume safety
                flat_path = os.path.join(PROMPTS_DIR, "gen_res_flat.json")
                valid_results = [r for r in results if r is not None]
                save_json(valid_results, flat_path)

                # Rate-limit
                time.sleep(0.5)
            finally:
                write_step3_progress(
                    status="running",
                    script="generate_synthetic_prompts.py",
                    start_index=start_index,
                    max_samples=max_samples,
                    pass_index=i + 1,
                    pass_total=total,
                    last_entry_id=entry_id,
                    processed_ok=sum(1 for r in results if r is not None),
                    skipped=skipped,
                )
                sys.stdout.flush()

        # Save all results to a single gen_res.json file (filter None placeholders)
        write_step3_progress(
            status="writing_outputs",
            script="generate_synthetic_prompts.py",
            pass_total=total,
            processed_ok=len(results),
            skipped=skipped,
        )
        output_path = os.path.join(PROMPTS_DIR, "gen_res.json")
        valid_results = [r for r in results if r is not None]
        save_json({
            "timestamp": datetime.now().isoformat(),
            "total_processed": len(valid_results),
            "total_skipped": skipped,
            "start_index": start_index,
            "max_samples": max_samples,
            "results": valid_results,
        }, output_path)

        # Also save as a simple flat list for easy loading
        flat_path = os.path.join(PROMPTS_DIR, "gen_res_flat.json")
        save_json(valid_results, flat_path)

        write_step3_progress(
            status="completed",
            script="generate_synthetic_prompts.py",
            pass_total=total,
            processed_ok=len(valid_results),
            skipped=skipped,
            gen_res_json=output_path,
            gen_res_flat_json=flat_path,
        )

        print(f"\nDone. Processed: {len(valid_results)}, Skipped: {skipped}")
        print(f"Results saved to:")
        print(f"  - {output_path}")
        print(f"  - {flat_path}")
        sys.stdout.flush()
    finally:
        try:
            fcntl.flock(lock_fp.fileno(), fcntl.LOCK_UN)
        finally:
            lock_fp.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generate synthetic stealthy prompts from tool chains"
    )
    parser.add_argument("--start-index", type=int, default=0)
    parser.add_argument("--max-samples", type=int, default=None)
    args = parser.parse_args()

    main(start_index=args.start_index, max_samples=args.max_samples)
