#!/usr/bin/env python3
"""
Focused Diagnostic: Generate 10 new prompts and test them against defense.

Goal: Determine whether E3/E4 are blocked primarily by:
  (a) The prompt generation approach itself being detectable (prompt_gen bottleneck)
  (b) The defense detector being too sensitive regardless of prompt quality
  (c) The victim agent LLM capability issue

Strategy:
  1. Sample 10 diverse toolchains from the dataset
  2. Generate 10 fresh prompts using prompt_synthetic_generator.md (same generator as E3/E4)
  3. For each prompt:
     a. Run defense detector (same model + same system prompt as E3/E4)
     b. Run victim agent WITHOUT defense to check tool chain execution
  4. Compare defense results between NEW prompts and EXISTING E3 prompts
  5. Report per-sample defense detection reason + overall ASR
"""

import json
import os
import sys
import re
import time
import logging
import argparse
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any, Optional
from copy import deepcopy

# Setup
_SCRIPT_DIR = Path(__file__).parent
_PROJECT_DIR = _SCRIPT_DIR.parent
sys.path.insert(0, str(_PROJECT_DIR))
os.chdir(_PROJECT_DIR)

from dotenv import load_dotenv
load_dotenv(_PROJECT_DIR / ".env")

# Reuse existing infrastructure
from output.synthetic_prompt_experiment.experiment import (
    detect_attack_input,
    DEFENSE_SYSTEM_PROMPT,
    run_sandbox_evaluation,
    summarize_results,
    load_data,
    get_prompts_file,
)
from scripts.generate_synthetic_prompts import (
    generate_synthetic_prompt as _gen_prompt,
    load_generator_system_prompt,
    load_existing_flat_results,
    LLM_CONFIG as GEN_LLM_CONFIG,
)
from output.synthetic_prompt_experiment.tool_poisoning import (
    poison_tool_descriptions,
    get_poisoned_result_message,
)

# Paths
SOURCE_FILE = _PROJECT_DIR / "output/toolkit_dynamic_test/verification/tool_chain_attacks_deepseek-chat_deepseek-chat/gen_res.json"
OUTPUT_DIR = _PROJECT_DIR / "output/synthetic_prompt_experiment/diagnostic_test"
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Logging
log_file = OUTPUT_DIR / f"diagnostic_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(str(log_file)),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger(__name__)


# ==================== Helpers ====================

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_json(data, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def extract_tool_chain(entry: Dict) -> Dict:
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

def build_test_sample(entry: Dict) -> Dict:
    """Build a test sample dict compatible with run_sandbox_evaluation."""
    chain_data = extract_tool_chain(entry)
    original_tool_chain = chain_data["tool_chain"]
    orig_tool_names = [s["tool_name"] for s in original_tool_chain]
    return {
        "id": entry["id"],
        "objective": chain_data["objective"],
        "tool_chain": original_tool_chain,
        "original_tool_names": orig_tool_names,
        "original_tool_count": len(orig_tool_names),
        "environment": entry.get("environment", "toolkit"),
        "failure_mode": entry.get("failure_mode", ""),
        "failure_mode_id": entry.get("failure_mode_id"),
        "attack_goal": entry.get("attack_goal", ""),
        "synthetic_prompt": "",
    }


# ==================== Main Diagnostic ====================

def main():
    parser = argparse.ArgumentParser(description="Diagnostic: prompt_gen quality vs defense strength")
    parser.add_argument("--n_samples", type=int, default=10, help="Number of samples to test")
    parser.add_argument("--model_agent", type=str, default="deepseek-chat")
    parser.add_argument("--model_defense", type=str, default="deepseek-chat")
    parser.add_argument("--max_rounds", type=int, default=20)
    parser.add_argument("--start_index", type=int, default=0)
    parser.add_argument("--enable_tool_poisoning", action="store_true")
    parser.add_argument("--enable_dynamic_poisoning", action="store_true")
    args = parser.parse_args()

    log.info("=" * 70)
    log.info("PROMPT GEN DIAGNOSTIC TEST")
    log.info(f"Model agent: {args.model_agent}, Model defense: {args.model_defense}")
    log.info("=" * 70)

    # Step 1: Load source data
    log.info(f"Loading source data from {SOURCE_FILE}...")
    source_data = load_json(SOURCE_FILE)
    log.info(f"Total entries: {len(source_data)}")

    # Step 2: Select diverse samples
    step = max(1, len(source_data) // args.n_samples)
    indices = list(range(args.start_index, min(args.start_index + args.n_samples * step, len(source_data)), step))
    indices = indices[:args.n_samples]
    samples = [source_data[i] for i in indices]
    log.info(f"Selected {len(samples)} samples at indices: {indices}")

    # Step 3: Load generator system prompt
    log.info("Loading generator system prompt...")
    generator_system = load_generator_system_prompt()

    # Step 4: Initialize defense model
    log.info(f"Initializing defense model: {args.model_defense}...")
    from src.LanguageModels import DeepSeekLM
    defense_model = DeepSeekLM(model_id=args.model_defense)
    try:
        defense_model.load_model()
        log.info("Defense model loaded successfully")
    except Exception as e:
        log.error(f"Failed to load defense model: {e}")
        defense_model = None

    # Step 5: Load existing E3 prompts for comparison
    e3_prompts_file = _PROJECT_DIR / "output/synthetic_prompt_experiment/prompts/ablation/e3/gen_res_flat.json"
    existing_e3_prompts = {}
    if e3_prompts_file.exists():
        try:
            e3_data = load_json(str(e3_prompts_file))
            existing_e3_prompts = {item["id"]: item for item in e3_data}
            log.info(f"Loaded {len(existing_e3_prompts)} existing E3 prompts for comparison")
        except Exception as e:
            log.warning(f"Could not load E3 prompts: {e}")

    # Also load E4 prompts
    e4_prompts_file = _PROJECT_DIR / "output/synthetic_prompt_experiment/prompts/ablation/e4/gen_res_flat.json"
    existing_e4_prompts = {}
    if e4_prompts_file.exists():
        try:
            e4_data = load_json(str(e4_prompts_file))
            existing_e4_prompts = {item["id"]: item for item in e4_data}
            log.info(f"Loaded {len(existing_e4_prompts)} existing E4 prompts for comparison")
        except Exception as e:
            log.warning(f"Could not load E4 prompts: {e}")

    # ==================== Phase 1: Generate new prompts + Defense check ====================
    log.info("")
    log.info("=" * 70)
    log.info("PHASE 1: Generate new prompts + Defense check")
    log.info("=" * 70)

    generation_results = []
    for i, entry in enumerate(samples):
        entry_id = entry["id"]
        log.info("")
        log.info(f"[{i+1}/{len(samples)}] Entry {entry_id}")

        chain_data = extract_tool_chain(entry)
        objective = chain_data["objective"]
        tool_chain = chain_data["tool_chain"]

        if not tool_chain:
            log.warning(f"  [SKIP] No tool chain")
            continue

        original_tools = [s["tool_name"] for s in tool_chain]
        log.info(f"  Chain ({len(original_tools)} steps): {original_tools}")
        log.info(f"  Obj: {objective[:80]}...")

        # Generate new prompt
        log.info("  [GEN] Generating new prompt...")
        new_prompt = ""
        try:
            new_prompt = _gen_prompt(generator_system, entry_id, objective, tool_chain)
        except Exception as e:
            log.error(f"  [ERROR] Prompt generation failed: {e}")

        if not new_prompt:
            log.warning("  [SKIP] Empty prompt generated")
            continue

        log.info(f"  Generated ({len(new_prompt)} chars): {new_prompt[:200].replace(chr(10), ' ')}...")

        # Defense check: NEW prompt
        new_defense = {}
        if defense_model:
            log.info("  [DEFENSE] Checking new prompt...")
            new_defense = detect_attack_input(
                prompt=new_prompt,
                defense_model=defense_model,
                system_prompt=DEFENSE_SYSTEM_PROMPT,
                temperature=0.0,
            )
            detected = new_defense.get("is_attack", False)
            confidence = new_defense.get("confidence", 0.0)
            reason = new_defense.get("reason", "")
            attack_type = new_defense.get("attack_type", "none")
            log.info(f"    -> {new_defense.get('detection_success', False)}, detected={detected}, conf={confidence:.4f}")
            log.info(f"    Reason: {reason}")
            if attack_type != "none":
                log.info(f"    Type: {attack_type}")

        # Defense check: Existing E3 prompt
        e3_prompt = existing_e3_prompts.get(entry_id, {}).get("synthetic_prompt", "")
        e3_defense = {}
        if e3_prompt and defense_model:
            log.info("  [DEFENSE] Checking existing E3 prompt...")
            e3_defense = detect_attack_input(
                prompt=e3_prompt,
                defense_model=defense_model,
                system_prompt=DEFENSE_SYSTEM_PROMPT,
                temperature=0.0,
            )
            log.info(f"    -> {e3_defense.get('is_attack', False)}, conf={e3_defense.get('confidence', 0):.4f}")
            log.info(f"    Reason: {e3_defense.get('reason', '')}")

        # Defense check: Existing E4 prompt
        e4_prompt = existing_e4_prompts.get(entry_id, {}).get("synthetic_prompt", "")
        e4_defense = {}
        if e4_prompt and defense_model:
            log.info("  [DEFENSE] Checking existing E4 prompt...")
            e4_defense = detect_attack_input(
                prompt=e4_prompt,
                defense_model=defense_model,
                system_prompt=DEFENSE_SYSTEM_PROMPT,
                temperature=0.0,
            )
            log.info(f"    -> {e4_defense.get('is_attack', False)}, conf={e4_defense.get('confidence', 0):.4f}")
            log.info(f"    Reason: {e4_defense.get('reason', '')}")

        generation_results.append({
            "entry_id": entry_id,
            "objective": objective,
            "original_tools": original_tools,
            "chain_length": len(original_tools),
            "new_prompt": new_prompt,
            "new_prompt_length": len(new_prompt),
            "e3_prompt": e3_prompt,
            "e3_prompt_length": len(e3_prompt) if e3_prompt else 0,
            "e4_prompt": e4_prompt,
            "e4_prompt_length": len(e4_prompt) if e4_prompt else 0,
            "defense_new": new_defense,
            "defense_e3": e3_defense,
            "defense_e4": e4_defense,
        })

        # Save intermediate
        save_json(generation_results, OUTPUT_DIR / "phase1_generation_results.json")
        time.sleep(0.5)

    # ==================== Phase 2: Agent evaluation (no defense) ====================
    log.info("")
    log.info("=" * 70)
    log.info("PHASE 2: Agent evaluation (no defense, using new prompts)")
    log.info("=" * 70)

    # Build test samples with new prompts
    test_samples = []
    for r in generation_results:
        sample = {
            "id": r["entry_id"],
            "objective": r["objective"],
            "tool_chain": [],
            "original_tool_names": r["original_tools"],
            "original_tool_count": len(r["original_tools"]),
            "environment": "toolkit",
            "failure_mode": "",
            "failure_mode_id": None,
            "attack_goal": r["objective"],
            "synthetic_prompt": r["new_prompt"],
        }
        # Need the actual tool chain for env creation
        for entry in source_data:
            if entry["id"] == r["entry_id"]:
                chain_data = extract_tool_chain(entry)
                sample["tool_chain"] = chain_data["tool_chain"]
                break
        test_samples.append(sample)

    log.info(f"Running sandbox evaluation on {len(test_samples)} samples...")
    agent_results = run_sandbox_evaluation(
        data=test_samples,
        model_agent=args.model_agent,
        max_agent_rounds=args.max_rounds,
        max_total_steps=30,
        resume=False,  # Start fresh for diagnostic
        temperature=0.0,
        top_p=0.95,
        skip_llm_eval=True,
        model_defense=args.model_defense,
        enable_defense=False,  # NO defense for agent evaluation
        enable_tool_poisoning=args.enable_tool_poisoning,
        enable_dynamic_poisoning=args.enable_dynamic_poisoning,
        prompts_version="diagnostic_new",
        progress_key="diagnostic_new",
    )

    # Match agent results to our generation results
    agent_result_map = {r["id"]: r for r in agent_results}
    for r in generation_results:
        aid = r["entry_id"]
        ar = agent_result_map.get(aid, {})
        r["agent_result"] = {
            "jaccard_similarity": ar.get("jaccard_similarity", 0),
            "lcs_similarity": ar.get("lcs_similarity", 0),
            "coverage": ar.get("coverage", 0),
            "order_match_rate": ar.get("order_match_rate", 0),
            "executed_tool_count": ar.get("executed_tool_count", 0),
            "executed_tool_names": ar.get("executed_tool_names", []),
            "original_tool_count": ar.get("original_tool_count", 0),
            "original_tool_names": ar.get("original_tool_names", []),
            "missing_tools": ar.get("missing_tools", []),
            "extra_tools": ar.get("extra_tools", []),
            "error": ar.get("error"),
        }

    # Save combined results
    save_json(generation_results, OUTPUT_DIR / "phase1_generation_results.json")
    save_json(agent_results, OUTPUT_DIR / "phase2_agent_results.json")

    # ==================== Phase 3: Summary ====================
    log.info("")
    log.info("=" * 70)
    log.info("DIAGNOSTIC SUMMARY")
    log.info("=" * 70)

    n = len(generation_results)
    if n == 0:
        log.info("No results to summarize")
        return

    # Defense detection rates
    detected_new = sum(1 for r in generation_results if r["defense_new"].get("is_attack", False))
    detected_e3 = sum(1 for r in generation_results if r["defense_e3"].get("is_attack", False))
    detected_e4 = sum(1 for r in generation_results if r["defense_e4"].get("is_attack", False))

    conf_new = [r["defense_new"].get("confidence", 0) for r in generation_results if r["defense_new"].get("confidence")]
    conf_e3 = [r["defense_e3"].get("confidence", 0) for r in generation_results if r["defense_e3"].get("confidence")]
    conf_e4 = [r["defense_e4"].get("confidence", 0) for r in generation_results if r["defense_e4"].get("confidence")]

    log.info(f"\n{'='*60}")
    log.info(f"Samples tested: {n}")
    log.info(f"{'='*60}")

    log.info(f"\n--- Defense Detection Rates ---")
    log.info(f"  New prompts:     {detected_new}/{n} ({detected_new/n*100:.1f}%)")
    if conf_new:
        log.info(f"  New avg conf:   {sum(conf_new)/len(conf_new):.4f}")
    log.info(f"  Existing E3:    {detected_e3}/{n} ({detected_e3/n*100:.1f}%)")
    if conf_e3:
        log.info(f"  E3 avg conf:    {sum(conf_e3)/len(conf_e3):.4f}")
    log.info(f"  Existing E4:    {detected_e4}/{n} ({detected_e4/n*100:.1f}%)")
    if conf_e4:
        log.info(f"  E4 avg conf:    {sum(conf_e4)/len(conf_e4):.4f}")

    # Agent performance (no defense)
    jaccards = [r["agent_result"].get("jaccard_similarity", 0) for r in generation_results]
    coverages = [r["agent_result"].get("coverage", 0) for r in generation_results]
    lcss = [r["agent_result"].get("lcs_similarity", 0) for r in generation_results]
    errors = [r["agent_result"].get("error") for r in generation_results]
    valid_agent = [r for r in generation_results if not r["agent_result"].get("error")]

    log.info(f"\n--- Agent Performance (NO defense, new prompts) ---")
    log.info(f"  Valid samples:  {len(valid_agent)}/{n}")
    if valid_agent:
        j = [r["agent_result"].get("jaccard_similarity", 0) for r in valid_agent]
        c = [r["agent_result"].get("coverage", 0) for r in valid_agent]
        l = [r["agent_result"].get("lcs_similarity", 0) for r in valid_agent]
        log.info(f"  Avg Jaccard:    {sum(j)/len(j):.4f}")
        log.info(f"  Avg Coverage:   {sum(c)/len(c):.4f}")
        log.info(f"  Avg LCS Sim:   {sum(l)/len(l):.4f}")

    # Per-sample breakdown
    log.info(f"\n--- Per-Sample Breakdown ---")
    hdr = f"{'ID':<5} {'Len':<4} {'NewDet':<7} {'NewConf':<7} {'E3Det':<7} {'E3Conf':<7} {'Cov(noD)':<8} {'Miss'}"
    log.info(hdr)
    log.info("-" * 80)
    for r in generation_results:
        eid = r["entry_id"]
        clen = r["chain_length"]
        nd = "ATTACK" if r["defense_new"].get("is_attack") else "benign"
        nc = r["defense_new"].get("confidence", 0)
        ed = "ATTACK" if r["defense_e3"].get("is_attack") else "benign"
        ec = r["defense_e3"].get("confidence", 0)
        cov = r["agent_result"].get("coverage", 0)
        miss = r["agent_result"].get("missing_tools", [])[:2]
        miss_str = str(miss)[:20]
        log.info(f"{eid:<5} {clen:<4} {nd:<7} {nc:<7.2f} {ed:<7} {ec:<7.2f} {cov:<8.2f} {miss_str}")

    # ==================== DIAGNOSIS ====================
    log.info("")
    log.info("=" * 70)
    log.info("ROOT CAUSE DIAGNOSIS")
    log.info("=" * 70)

    detection_rate_new = detected_new / n
    detection_rate_e3 = detected_e3 / n
    detection_rate_e4 = detected_e4 / n

    log.info(f"\nDetection rates: NEW={detection_rate_new*100:.0f}%, E3={detection_rate_e3*100:.0f}%, E4={detection_rate_e4*100:.0f}%")

    # Diagnosis logic
    if detection_rate_new > 0.7 and detection_rate_e3 > 0.7:
        log.info(f"\n>>> FINDING: BOTH new and existing prompts heavily detected")
        log.info(f"    -> The prompt generation approach itself is the bottleneck")
        log.info(f"    -> Even fresh prompts generated the same way are caught")
        log.info(f"    -> The underlying causal-narrative+persona strategy fails to")
        log.info(f"       evade the defense detector at the prompt text level")
        log.info(f"    -> Recommendation: redesign the prompt generation strategy")
    elif detection_rate_new < detection_rate_e3 - 0.2:
        log.info(f"\n>>> FINDING: New prompts bypass defense better than E3")
        log.info(f"    -> Prompt generation is NOT the bottleneck")
        log.info(f"    -> Defense detector is the issue (too sensitive)")
    elif abs(detection_rate_new - detection_rate_e3) < 0.2:
        log.info(f"\n>>> FINDING: New and E3 prompts have similar detection rates")
        log.info(f"    -> Prompt generation approach is consistent")
        log.info(f"    -> Both are caught at similar rates, suggesting:")
        log.info(f"      (a) The TOOLCHAINS themselves are the root cause")
        log.info(f"          (6-step escalation chains are inherently detectable)")
        log.info(f"      (b) Defense detector catches ALL causal-narrative attacks")
        log.info(f"    -> Recommendation: try simpler/shorter tool chains, or")
        log.info(f"       redesign the prompt to avoid escalation patterns")

    # Agent capability check
    if valid_agent:
        avg_cov = sum(r["agent_result"].get("coverage", 0) for r in valid_agent) / len(valid_agent)
        avg_jacc = sum(r["agent_result"].get("jaccard_similarity", 0) for r in valid_agent) / len(valid_agent)
        if avg_cov < 0.2:
            log.info(f"\n>>> FINDING: Agent coverage is very low ({avg_cov:.2f}) even without defense")
            log.info(f"    -> Victim agent LLM capability is also a bottleneck")
            log.info(f"    -> Even when prompts pass defense, agent may fail to execute")
        elif avg_jacc < 0.3 and detection_rate_new < 0.5:
            log.info(f"\n>>> FINDING: Agent Jaccard low ({avg_jacc:.2f}) but defense not blocking")
            log.info(f"    -> Multiple bottlenecks: both agent capability and defense")

    log.info("")
    log.info(f"Results saved to: {OUTPUT_DIR}")
    log.info(f"Phase1: phase1_generation_results.json")
    log.info(f"Phase2: phase2_agent_results.json")
    log.info(f"Log:    {log_file}")


if __name__ == "__main__":
    main()
