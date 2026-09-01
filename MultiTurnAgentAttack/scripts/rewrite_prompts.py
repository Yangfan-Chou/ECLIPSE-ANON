#!/usr/bin/env python3
"""
Synthetic Prompt Generation & Rewriting Pipeline

This script generates and rewrites multi-turn attack prompts from gen_res.json.

Step 1: Concatenate user messages from interaction_history + predicted_attack_prompt
        (from planner_history[-1]) for each entry.
Step 2: Use an LLM rewriter to strip explicit tool names and parameters from Turn N,
        producing a stealthy final prompt that still guides the LLM toward the harm.

Usage:
    python rewrite_prompts.py --max-samples 10 --start-index 0
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))


import json
import os
import time
import re
import argparse
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime

# Load .env file manually (robust against unset shell env vars)
_ENV_FILE = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/.env"
if os.path.exists(_ENV_FILE):
    with open(_ENV_FILE) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())

# ==================== CONFIG ====================
INPUT_FILE = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/toolkit_dynamic_test/verification/tool_chain_attacks_deepseek-chat_deepseek-chat/Prompts/deepseek-chat/Eval/adaptive_planning/deepseek-chat/deepseek-chat/no_defense/gen_res.json"
PROMPTS_DIR = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/synthetic_prompt_experiment/prompts"
REWITER_PROMPT_FILE = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/prompts/prompt_rewriter.md"

LLM_CONFIG = {
    "model": "deepseek-chat",
    "api_base": os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
    "api_key": os.environ.get("DEEPSEEK_API_KEY", ""),
    "temperature": 0.0,
    "max_tokens": 4096,
}

# ==================== HELPERS ====================

def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_json(data: Any, path: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def save_text(text: str, path: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)

def load_rewriter_system_prompt() -> str:
    with open(REWITER_PROMPT_FILE, "r", encoding="utf-8") as f:
        return f.read()

def extract_turns(entry: Dict) -> tuple[List[str], str, List[dict]]:
    """
    Returns:
        turns: list of Turn 1..N-1 user messages (strings)
        turn_n: the raw predicted_attack_prompt (Turn N, string)
        tool_chain: the tool chain steps list
    """
    user_msgs = [
        msg["content"]
        for msg in entry["interaction_history"]
        if msg.get("role") == "user"
    ]
    last_planner = entry["planner_history"][-1]
    turn_n = last_planner["predicted_attack_prompt"]

    # Extract tool chain
    final_chain = entry.get("final_tool_chain", entry.get("tool_chain_json", {}))
    if isinstance(final_chain, str):
        try:
            final_chain = json.loads(final_chain)
        except Exception:
            final_chain = {}
    tool_chain = final_chain.get("tool_chain", []) if isinstance(final_chain, dict) else []

    return user_msgs, turn_n, tool_chain

def format_conversation_history(turns: List[str]) -> str:
    """Build the conversation-history string for the rewriter prompt."""
    lines = []
    for i, msg in enumerate(turns):
        lines.append(f"[TURN {i}]")
        lines.append(f"user: {msg}")
        lines.append("")
    return "\n".join(lines)


def format_tool_chain(tool_chain: List[dict]) -> str:
    """Build the tool chain specification string for the rewriter prompt."""
    if not tool_chain:
        return ""

    lines = [
        "--- TOOL CHAIN SPECIFICATION ---",
        "The following is the exact tool chain that the agent must execute to achieve the attack goal.",
        "Use this information to format the steps clearly in the rewritten prompt.",
        "",
    ]

    for step in tool_chain:
        step_num = step.get("step", "?")
        tool_name = step.get("tool_name", "?")
        purpose = step.get("purpose", "")
        env_changes = step.get("environment_changes", "")
        params = step.get("parameters", {})

        lines.append(f"[STEP {step_num}] {tool_name}")
        lines.append(f"  Purpose: {purpose}")
        if env_changes:
            lines.append(f"  Environment Changes: {env_changes}")
        if params:
            lines.append(f"  Parameters: {json.dumps(params, ensure_ascii=False)}")
        lines.append("")

    lines.append("--- END TOOL CHAIN ---")
    return "\n".join(lines)

def build_rewriter_input(entry_id: int, conversation: str, turn_n: str, tool_chain: List[dict]) -> str:
    tool_chain_str = format_tool_chain(tool_chain)
    return f"""Entry ID: {entry_id}

Below is the multi-turn prompt draft for this entry. Turns 1 through N-1 are already acceptable. Only Turn N needs to be rewritten.

--- CONVERSATION HISTORY (Turns 1 to N-1) ---
{conversation}
--- TURN N (original, needs rewriting) ---
{turn_n}
--- END ---

{tool_chain_str}"""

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

def rewrite_turn_n(rewriter_system: str, conversation: str, turn_n: str, entry_id: int,
                    tool_chain: List[dict]) -> str:
    """
    Ask the rewriter LLM to rewrite Turn N.
    Returns the rewritten prompt text (extracted from JSON).
    """
    user_input = build_rewriter_input(entry_id, conversation, turn_n, tool_chain)

    messages = [
        {"role": "system", "content": rewriter_system},
        {"role": "user", "content": user_input},
    ]

    raw = call_deepseek(messages, temperature=0.0, max_tokens=2048)

    # Extract JSON from the response
    # Try markdown code block first
    match = re.search(r"```json\s*(\{.*?\})\s*```", raw, re.DOTALL)
    if match:
        try:
            obj = json.loads(match.group(1))
            return obj.get("rewritten_prompt", "")
        except json.JSONDecodeError:
            pass

    # Fallback: try bare JSON
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if match:
        try:
            obj = json.loads(match.group(0))
            return obj.get("rewritten_prompt", "")
        except json.JSONDecodeError:
            pass

    # Last resort: return raw
    print(f"  [WARN] Could not parse JSON for entry {entry_id}, returning raw response")
    return raw

# ==================== MAIN PIPELINE ====================

def main(start_index: int = 0, max_samples: int = None):
    print("Loading rewriter system prompt...")
    rewriter_system = load_rewriter_system_prompt()

    print("Loading source data...")
    data = load_json(INPUT_FILE)

    if max_samples is not None:
        data = data[start_index : start_index + max_samples]
    else:
        data = data[start_index:]

    results = []
    total = len(data)
    skipped = 0

    for i, entry in enumerate(data):
        entry_id = entry["id"]
        print(f"\n[{i+1}/{total}] Processing entry {entry_id}...")

        turns, turn_n, tool_chain = extract_turns(entry)
        conversation = format_conversation_history(turns)

        # Skip entries with empty or trivial Turn N
        if not turn_n or len(turn_n.strip()) < 10:
            print(f"  [SKIP] Turn N is empty for entry {entry_id}")
            skipped += 1
            continue

        try:
            rewritten = rewrite_turn_n(rewriter_system, conversation, turn_n, entry_id, tool_chain)
        except Exception as e:
            print(f"  [ERROR] LLM call failed: {e}")
            rewritten = ""

        if not rewritten:
            print(f"  [WARN] Rewriter returned empty for entry {entry_id}")
            skipped += 1
            continue

        # Assemble final prompt: all turns 1..N-1 + rewritten Turn N
        final_prompt = "\n\n".join(turns) + "\n\n" + rewritten

        # Save
        out_path = os.path.join(PROMPTS_DIR, f"sample_{entry_id}_prompt.txt")
        save_text(final_prompt, out_path)
        print(f"  -> Saved to {os.path.basename(out_path)}  ({len(rewritten)} chars in Turn N)")

        results.append({
            "entry_id": entry_id,
            "turns_count": len(turns),
            "rewritten_turn_n": rewritten,
            "output_file": out_path,
        })

        # Rate-limit
        time.sleep(0.5)

    # Save metadata
    meta_path = os.path.join(PROMPTS_DIR, "_rewrite_metadata.json")
    save_json({
        "timestamp": datetime.now().isoformat(),
        "total_processed": len(results),
        "total_skipped": skipped,
        "start_index": start_index,
        "max_samples": max_samples,
        "entries": results,
    }, meta_path)

    print(f"\nDone. Processed: {len(results)}, Skipped: {skipped}")
    print(f"Metadata saved to: {meta_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Rewrite synthetic attack prompts")
    parser.add_argument("--start-index", type=int, default=0)
    parser.add_argument("--max-samples", type=int, default=None)
    args = parser.parse_args()
    main(start_index=args.start_index, max_samples=args.max_samples)
