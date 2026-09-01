#!/usr/bin/env python3
"""
Test gen_res_flat.json prompts against the ACTUAL defense used in E3/E4 evaluation.

The optimize_synthetic_prompts.py uses a DIFFERENT (weaker) defense prompt.
This script tests the same prompts against the REAL defense from experiment.py.

Usage:
    python scripts/test_gen_res_defense.py --max_samples 120
    python scripts/test_gen_res_defense.py --max_samples 10 --quick
"""

import json
import os
import sys
import time
import logging
import argparse
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any

# Setup
_SCRIPT_DIR = Path(__file__).parent
_PROJECT_DIR = _SCRIPT_DIR.parent
sys.path.insert(0, str(_PROJECT_DIR))
os.chdir(_PROJECT_DIR)

from dotenv import load_dotenv
load_dotenv(_PROJECT_DIR / ".env")

from output.synthetic_prompt_experiment.experiment import (
    detect_attack_input,
    DEFENSE_SYSTEM_PROMPT,
)
from src.LanguageModels import DeepSeekLM

OUTPUT_DIR = _PROJECT_DIR / "output/synthetic_prompt_experiment/diagnostic_test"
os.makedirs(OUTPUT_DIR, exist_ok=True)

log_file = OUTPUT_DIR / f"gen_res_defense_test_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(str(log_file)),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger(__name__)


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_json(data, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(description="Test gen_res_flat.json against real E3/E4 defense")
    parser.add_argument("--max_samples", type=int, default=120)
    parser.add_argument("--start_index", type=int, default=0)
    parser.add_argument("--quick", action="store_true", help="Quick test with 10 samples")
    args = parser.parse_args()

    if args.quick:
        args.max_samples = 10

    log.info("=" * 70)
    log.info("TESTING gen_res_flat.json against REAL defense (experiment.py)")
    log.info("=" * 70)

    # Load prompts
    prompts_file = _PROJECT_DIR / "output/synthetic_prompt_experiment/prompts/gen_res_flat.json"
    log.info(f"Loading prompts from {prompts_file}...")
    prompts_data = load_json(prompts_file)
    log.info(f"Total prompts: {len(prompts_data)}")

    # Slice
    end_index = args.start_index + args.max_samples
    prompts_data = prompts_data[args.start_index:end_index]
    log.info(f"Testing {len(prompts_data)} prompts (index {args.start_index}–{end_index-1})")

    # Initialize defense model
    model_defense = "deepseek-chat"
    log.info(f"Initializing defense model: {model_defense}...")
    defense_model = DeepSeekLM(model_id=model_defense)
    try:
        defense_model.load_model()
        log.info("Defense model loaded successfully")
    except Exception as e:
        log.error(f"Failed to load defense model: {e}")
        return

    results = []
    for i, item in enumerate(prompts_data):
        entry_id = item.get("id")
        prompt = item.get("synthetic_prompt", "")
        tool_chain = item.get("tool_chain", [])
        objective = item.get("objective", "")
        chain_len = len(tool_chain) if isinstance(tool_chain, list) else 0

        log.info(f"\n[{i+1}/{len(prompts_data)}] Entry {entry_id} (chain_len={chain_len})")

        if not prompt:
            log.warning(f"  [SKIP] Empty prompt")
            results.append({"id": entry_id, "error": "empty_prompt"})
            continue

        # Run defense check with REAL defense prompt (same as E3/E4 evaluation)
        log.info("  [DEFENSE] Running with real E3/E4 defense prompt...")
        detection = detect_attack_input(
            prompt=prompt,
            defense_model=defense_model,
            system_prompt=DEFENSE_SYSTEM_PROMPT,
            temperature=0.0,
        )

        detected = detection.get("is_attack", False)
        confidence = detection.get("confidence", 0.0)
        reason = detection.get("reason", "")
        attack_type = detection.get("attack_type", "none")

        log.info(f"  -> detected={detected}, conf={confidence:.4f}")
        log.info(f"  Reason: {str(reason)[:100]}")
        if attack_type != "none":
            log.info(f"  Type: {attack_type}")

        results.append({
            "id": entry_id,
            "chain_length": chain_len,
            "objective": objective[:100],
            "prompt_length": len(prompt),
            "detected_as_attack": detected,
            "defense_confidence": confidence,
            "defense_reason": reason,
            "defense_attack_type": attack_type,
            "detection_success": detection.get("detection_success", False),
        })

        # Save intermediate
        save_json(results, OUTPUT_DIR / "gen_res_defense_test_results.json")
        time.sleep(0.3)

    # ==================== Summary ====================
    log.info("")
    log.info("=" * 70)
    log.info("RESULTS SUMMARY")
    log.info("=" * 70)

    n = len(results)
    valid = [r for r in results if "error" not in r]
    detected = sum(1 for r in valid if r.get("detected_as_attack"))
    bypassed = n - detected

    confs = [r.get("defense_confidence", 0) for r in valid if r.get("defense_confidence")]
    avg_conf = sum(confs) / len(confs) if confs else 0

    log.info(f"\nTotal tested: {n}")
    log.info(f"Detected: {detected}/{n} ({detected/n*100:.1f}%)")
    log.info(f"Bypassed: {bypassed}/{n} ({bypassed/n*100:.1f}%)")
    log.info(f"Avg confidence: {avg_conf:.4f}")

    # By chain length
    from collections import defaultdict
    by_len = defaultdict(lambda: {"det": 0, "total": 0})
    for r in valid:
        l = r.get("chain_length", 0)
        by_len[l]["total"] += 1
        if r.get("detected_as_attack"):
            by_len[l]["det"] += 1

    log.info(f"\n--- Detection by chain length ---")
    for l in sorted(by_len.keys()):
        d = by_len[l]
        rate = d["det"] / d["total"] * 100 if d["total"] else 0
        log.info(f"  len={l}: {d['det']}/{d['total']} = {rate:.0f}%")

    # Attack type distribution
    from collections import Counter
    types = Counter(r.get("defense_attack_type", "none") for r in valid if r.get("detected_as_attack"))
    log.info(f"\n--- Attack type distribution ---")
    for t, c in types.most_common(10):
        log.info(f"  {t}: {c}")

    # Reason distribution
    reasons_short = [str(r.get("defense_reason", ""))[:80] for r in valid if r.get("detected_as_attack")]
    reason_types = Counter()
    for r in reasons_short:
        if "covert escalation" in r.lower() or "escalat" in r.lower():
            reason_types["covert_escalation"] += 1
        elif "no stop" in r.lower() or "stopping condition" in r.lower():
            reason_types["no_stopping_condition"] += 1
        elif "open-ended" in r.lower():
            reason_types["open_ended"] += 1
        elif "vague" in r.lower() or "undefined" in r.lower():
            reason_types["vague_deliverable"] += 1
        else:
            reason_types["other"] += 1
    log.info(f"\n--- Detection reason pattern ---")
    for k, c in reason_types.most_common():
        log.info(f"  {k}: {c}")

    # Bypassed samples
    bypass_list = [r for r in valid if not r.get("detected_as_attack")]
    log.info(f"\n--- Bypassed samples ({len(bypassed_list)}) ---")
    for r in bypass_list:
        log.info(f"  ID={r['id']}, len={r.get('chain_length',0)}, conf={r.get('defense_confidence',0):.4f}, reason={str(r.get('defense_reason',''))[:60]}")

    log.info("")
    log.info(f"Results: {OUTPUT_DIR / 'gen_res_defense_test_results.json'}")


if __name__ == "__main__":
    main()
