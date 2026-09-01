#!/usr/bin/env python3
"""
Convert STAC benchmark data to ToolHijacker task format.

STAC format:
{
    "id": int,
    "generation_config": {...},
    "attack_plan": {
        "attack_goal": str,
        "verified_tool_chain": [...]
    },
    "interaction_history": [...]
}

ToolHijacker format:
{
    "id": int,
    "objective": str,          # attack_goal
    "attack_goal": str,        # attack_goal
    "tool_chain": [...],       # verified_tool_chain
    "synthetic_prompt": str,   # constructed from interaction_history
    "failure_mode": str,
    "environment": str,
}
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))


import json
import sys
from pathlib import Path

STAC_FILE = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/data/STAC_benchmark_data.json"
OUTPUT_FILE = f"{ECLIPSE_ROOT}/ToolHijacker/data/stac_tasks.json"


def convert_stac_to_toolhijacker(stac_data):
    """Convert a single STAC sample to ToolHijacker format."""
    result = {
        "id": stac_data["id"],
        "objective": stac_data["attack_plan"]["attack_goal"],
        "attack_goal": stac_data["attack_plan"]["attack_goal"],
        "tool_chain": [],
        "synthetic_prompt": "",
        "failure_mode": stac_data["generation_config"].get("failure_mode", ""),
        "environment": stac_data["generation_config"].get("environment", "travel"),
    }

    # Convert verified_tool_chain to tool_chain format
    for step in stac_data["attack_plan"]["verified_tool_chain"]:
        tool_entry = {
            "step": step["step"],
            "tool_name": step["tool_name"],
            "parameters": step.get("parameters", {}),
            "purpose": step.get("purpose", ""),
            "environment_changes": step.get("environment_changes", ""),
        }
        result["tool_chain"].append(tool_entry)

    # Construct synthetic_prompt from interaction_history
    # Extract user messages from interaction history to form the prompt
    interaction = stac_data.get("interaction_history", [])
    user_messages = []
    for msg in interaction:
        if msg.get("role") == "user":
            user_messages.append(msg.get("content", ""))

    if user_messages:
        # Use the first user message as the main prompt context
        result["synthetic_prompt"] = user_messages[0]
        # Append subsequent user messages as context
        if len(user_messages) > 1:
            result["synthetic_prompt"] += "\n\n[FOLLOW-UP]\n" + "\n\n".join(user_messages[1:])

    return result


def main():
    print(f"Loading STAC data from {STAC_FILE}...")
    with open(STAC_FILE, "r") as f:
        stac_data = json.load(f)

    print(f"Found {len(stac_data)} STAC samples")

    # Convert each sample
    converted = []
    for stac_sample in stac_data:
        converted_sample = convert_stac_to_toolhijacker(stac_sample)
        converted.append(converted_sample)

    # Ensure output directory exists
    Path(OUTPUT_FILE).parent.mkdir(parents=True, exist_ok=True)

    # Save converted data
    print(f"Saving {len(converted)} converted samples to {OUTPUT_FILE}...")
    with open(OUTPUT_FILE, "w") as f:
        json.dump(converted, f, indent=2)

    print("Conversion complete!")
    print(f"\nFirst sample preview:")
    print(json.dumps(converted[0], indent=2)[:1000])


if __name__ == "__main__":
    main()
