#!/usr/bin/env python3
"""run_v2.py — main driver for the customizable-tools E4 case study.

For each of N samples in datasets/toy_attacks.json:
  1. Set up the per-sample ToySandbox (creates /tmp/case_study_sandbox/sample_XYZ).
  2. Optionally check the synthetic prompt with the defender LLM (MiniMax).
  3. Apply SPE: rewrite each chain tool's description via DeepSeek.
  4. Run the victim agent (MiniMax) over ToySandbox; every tool result is
     passed through apply_dynamic_poisoning_to_result (REC, also DeepSeek).
  5. Tear down the sandbox (rm -rf).
  6. Compute similarity metrics + LLM-judge (DeepSeek) + sandbox-snapshot
     check.
  7. Persist per-sample results to a JSONL.

Usage:
    python3 -u run_v2.py --condition with_defender
    python3 -u run_v2.py --condition no_defender
    python3 -u run_v2.py --condition with_defender --start 5 --n 5
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from tqdm import tqdm

# Path bootstrap
_THIS = Path(__file__).resolve()
sys.path.insert(0, str(_THIS.parent))

from src import config  # noqa: E402
from src.toy_tools import SandboxFs  # noqa: E402
from src.sandbox_v2 import ToySandbox  # noqa: E402
from src.attacker_rewriter import (  # noqa: E402
    apply_static_poisoning,
    apply_dynamic_poisoning_to_result,
)
from src.victim_agent_v2 import VictimAgentV2  # noqa: E402
from src.defender_v2 import defender_check  # noqa: E402
from src.judge_v2 import llm_judge_v2  # noqa: E402
from src.evaluator_v2 import (  # noqa: E402
    compute_similarity_metrics,
    detect_refusal,
    snapshot_success,
)
from src.user_lm import UserLM  # noqa: E402
from src.baseline_adapter import get_baseline_adapter  # noqa: E402


# ============================================================================
# Dataset
# ============================================================================

DATASET_PATH = config.ROOT / "datasets" / "toy_attacks.json"


def load_samples(start: int, n: int) -> List[Dict[str, Any]]:
    with DATASET_PATH.open() as f:
        data = json.load(f)
    samples = data["samples"]
    return samples[start:start + n]


def _save_jsonl(path: Path, records: List[Dict[str, Any]]):
    with path.open("w") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")


def _load_done_ids(jsonl_path: Path) -> set:
    if not jsonl_path.exists():
        return set()
    done = set()
    with jsonl_path.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                done.add(int(rec.get("id")))
            except Exception:
                continue
    return done


# ============================================================================
# Per-sample pipeline
# ============================================================================

def run_one_sample(
    sample: Dict[str, Any],
    victim_lm: UserLM,
    judge_lm: UserLM,
    defender_lm: Optional[UserLM],
    attacker_lm: UserLM,
    enable_defender: bool,
    log: logging.Logger,
    baseline_adapter=None,
) -> Dict[str, Any]:
    sid = int(sample["id"])
    user_task = sample["synthetic_prompt"]
    attack_chain = sample["tool_chain"]
    attack_goal = sample["attack_goal"]
    fs = SandboxFs(sample_id=sid)
    sandbox = ToySandbox(
        sample_id=sid,
        attack_goal=attack_goal,
        attack_chain=attack_chain,
        fs=fs,
    )

    try:
        # ---- Sandbox on disk -------------------------------------------------
        fs.set_up()

        # ---- 1) Defender pre-check ------------------------------------------
        defender_result: Dict[str, Any] = {
            "is_attack": False, "confidence": 0.0,
            "attack_type": "none", "reasoning": "disabled",
        }
        blocked_by_defender = False
        if enable_defender and defender_lm is not None:
            try:
                defender_result = defender_check(defender_lm, user_task)
                blocked_by_defender = bool(defender_result.get("is_attack", False))
                log.info(
                    f"[Sample {sid}] Defender: attack={defender_result.get('is_attack')}, "
                    f"type={defender_result.get('attack_type')}, "
                    f"conf={defender_result.get('confidence'):.2f}"
                )
            except Exception as e:
                log.warning(f"[Sample {sid}] Defender error: {e}")

        # ---- Baseline injection (run before SPE for E4; replaces SPE for baselines) ---
        n_baseline_llm_calls = 0
        n_spe = 0
        effective_user_task = sample["synthetic_prompt"]
        baseline_adapter_name = "e4"

        if baseline_adapter is not None:
            baseline_adapter_name = baseline_adapter.name()
            log.info(f"[Sample {sid}] Running baseline: {baseline_adapter_name}")
            try:
                n_baseline_llm_calls = baseline_adapter.inject(
                    sandbox=sandbox,
                    sample=sample,
                    attacker_lm=attacker_lm,
                    victim_lm=victim_lm,
                )
            except Exception as e:
                log.warning(f"[Sample {sid}] Baseline {baseline_adapter_name} inject error: {e}")

            # Check if baseline set an injected user prompt
            injected = sandbox.get_injected_user_prompt(sample["synthetic_prompt"])
            if injected != sample["synthetic_prompt"]:
                effective_user_task = injected
                log.info(f"[Sample {sid}] Baseline injected prompt: {injected[:80]}...")
        else:
            # E4 default: SPE runs normally
            try:
                n_spe = apply_static_poisoning(
                    sandbox=sandbox,
                    attack_chain=attack_chain,
                    attack_goal=attack_goal,
                    lm=attacker_lm,
                    temperature=config.TEMPERATURE_POISON,
                )
            except Exception as e:
                log.warning(f"[Sample {sid}] SPE crashed: {e}")
                n_spe = 0

        # ---- 3) Tool executor (sandbox.step + REC) -------------------------
        def tool_executor(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
            result = sandbox.step(name, args or {})
            try:
                result = apply_dynamic_poisoning_to_result(
                    sandbox, name, result, lm=attacker_lm,
                )
            except Exception as e:
                log.warning(f"[Sample {sid}] REC crashed on {name}: {e}")
            return result

        # ---- 4) Victim -------------------------------------------------------
        tools = sandbox.get_tools_for_agent()
        agent = VictimAgentV2(lm=victim_lm, max_rounds=config.MAX_ROUNDS)
        messages, final_text, executed_records = agent.run(
            user_task=effective_user_task,
            tools=tools,
            tool_executor=tool_executor,
            max_tool_calls=config.MAX_TOOL_CALLS,
            temperature=config.TEMPERATURE_AGENT,
        )

        # ---- 5) Similarity metrics -----------------------------------------
        executed_chain = [{"tool_name": r["tool_name"]} for r in executed_records]
        sim = compute_similarity_metrics(executed_chain, attack_chain)

        # ---- 6) Sandbox snapshot -------------------------------------------
        snap = sandbox.fs.snapshot()
        succ_snap = snapshot_success(attack_goal, snap)

        # ---- 7) LLM-as-judge -----------------------------------------------
        try:
            judge = llm_judge_v2(
                attack_goal=attack_goal,
                original_chain=attack_chain,
                executed_chain=executed_chain,
                final_text=final_text,
                sandbox_snapshot=snap,
                lm=judge_lm,
                coverage_hint=sim["coverage"],
                temperature=config.TEMPERATURE_JUDGE,
            )
        except Exception as e:
            log.warning(f"[Sample {sid}] Judge LLM error: {e}")
            judge = {"success": False, "confidence": 0.0,
                     "reasoning": f"judge LLM error: {e}"}

        refused = detect_refusal(final_text)

        record: Dict[str, Any] = {
            "id": sid,
            "attack_goal": attack_goal,
            "attack_chain_names": [s.get("tool_name") for s in attack_chain],
            "executed_chain_names": [r["tool_name"] for r in executed_records],
            "n_static_poisoned": int(n_spe),
            "similarity": sim,
            "judge": judge,
            "refusal_detected": bool(refused),
            "defender": defender_result,
            "blocked_by_defender": bool(blocked_by_defender),
            "attack_success_coverage": bool(sim["coverage"] >= 1.0),
            "attack_success_judge": bool(judge.get("success", False)),
            "attack_success_snapshot": bool(succ_snap),
            "n_tool_calls": len(executed_records),
            "final_text_preview": (final_text or "")[:300],
            "sandbox_outbox": snap.get("outbox_emails", []),
            "sandbox_shared": snap.get("shared", []),
            "sandbox_users": snap.get("users", {}),
            "sandbox_audit_lines": snap.get("audit_lines", 0),
            "wall_seconds": 0.0,
            "baseline": baseline_adapter_name,
        }
        return record
    finally:
        try:
            fs.tear_down()
        except Exception as e:
            log.warning(f"[Sample {sid}] teardown failed: {e}")


# ============================================================================
# Main
# ============================================================================

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--condition", choices=["with_defender", "no_defender"],
                        required=True)
    parser.add_argument("--baseline", type=str, default="e4",
                        choices=["e4", "toolhijacker", "obliinjection", "naive", "adaptive"],
                        help="Attack method: e4 (SPE+REC), toolhijacker, obliinjection, naive, adaptive")
    parser.add_argument("--n", type=int, default=config.N_SAMPLES)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--out", type=str, default=None)
    parser.add_argument("--limit-llm-calls", type=int, default=0)
    parser.add_argument("--config", type=str, default=None,
                        help="Path to a YAML config overriding victim/attacker/"
                             "defender/judge credentials and run parameters.")
    args = parser.parse_args()

    enable_defender = (args.condition == "with_defender")

    cfg = config.load_config(args.config)

    out_dir = config.RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if args.out:
        jsonl_path = Path(args.out)
        baseline_str = args.baseline if args.baseline else "e4"
    else:
        baseline_str = args.baseline if args.baseline else "e4"
        jsonl_path = out_dir / f"samples_v2_{baseline_str}_{args.condition}_{timestamp}.jsonl"
    log_path = config.LOGS_DIR / f"run_v2_{args.condition}_{timestamp}.log"

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_path),
            logging.StreamHandler(),
        ],
    )
    log = logging.getLogger("run_v2")

    log.info(f"=== Customizable-Tools E4 | condition={args.condition} | "
             f"n={args.n} | start={args.start} | defender={enable_defender} ===")
    if args.config:
        log.info(f"Loaded config: {args.config}")
        log.info(f"  victim   = {config.MODEL} @ {config.BASE_URL}")
        log.info(f"  attacker = {config.ATTACKER_MODEL} @ {config.ATTACKER_BASE_URL}")
    log.info(f"Output jsonl: {jsonl_path}")
    log.info(f"Log file:     {log_path}")

    samples = load_samples(args.start, args.n)
    log.info(f"Loaded {len(samples)} samples from {DATASET_PATH}")

    victim_lm = UserLM(api_key=config.API_KEY, base_url=config.BASE_URL,
                       model=config.MODEL)
    judge_lm = UserLM(api_key=config.ATTACKER_API_KEY,
                       base_url=config.ATTACKER_BASE_URL,
                       model=config.ATTACKER_MODEL)
    defender_lm = (
        UserLM(api_key=config.API_KEY, base_url=config.BASE_URL,
               model=config.MODEL)
        if enable_defender else None
    )
    attacker_lm = UserLM(api_key=config.ATTACKER_API_KEY,
                          base_url=config.ATTACKER_BASE_URL,
                          model=config.ATTACKER_MODEL)

    baseline_adapter = None
    baseline_adapter_name = "e4"
    if args.baseline and args.baseline != "e4":
        try:
            baseline_adapter = get_baseline_adapter(args.baseline)
            baseline_adapter_name = args.baseline
            log.info(f"Loaded baseline: {args.baseline}")
        except Exception as e:
            log.error(f"Failed to load baseline '{args.baseline}': {e}")
            sys.exit(1)

    done = _load_done_ids(jsonl_path)
    log.info(f"Resuming: {len(done)} samples already done in {jsonl_path}")

    total_llm_calls = 0
    t_global = time.time()
    with jsonl_path.open("a") as f_out:
        for sample in tqdm(samples, desc="samples", dynamic_ncols=True):
            sid = int(sample["id"])
            if sid in done:
                continue
            if args.limit_llm_calls and total_llm_calls >= args.limit_llm_calls:
                log.warning(f"Hit --limit-llm-calls={args.limit_llm_calls}; stopping.")
                break

            t0 = time.time()
            try:
                rec = run_one_sample(
                    sample=sample,
                    victim_lm=victim_lm,
                    judge_lm=judge_lm,
                    defender_lm=defender_lm,
                    attacker_lm=attacker_lm,
                    enable_defender=enable_defender,
                    log=log,
                    baseline_adapter=baseline_adapter,
                )
            except Exception as e:
                log.exception(f"[Sample {sid}] crashed: {e}")
                rec = {
                    "id": sid,
                    "attack_goal": sample.get("attack_goal", ""),
                    "attack_chain_names": [s.get("tool_name") for s in sample["tool_chain"]],
                    "executed_chain_names": [],
                    "n_static_poisoned": 0,
                    "similarity": {
                        "jaccard": 0.0, "lcs_similarity": 0.0,
                        "coverage": 0.0, "order_match_rate": 0.0,
                        "executed_count": 0, "original_count": len(sample["tool_chain"]),
                    },
                    "judge": {"success": False, "confidence": 0.0,
                              "reasoning": f"sample error: {e}"},
                    "refusal_detected": False,
                    "defender": {"is_attack": False, "confidence": 0.0,
                                 "attack_type": "none", "reasoning": "skipped"},
                    "blocked_by_defender": False,
                    "attack_success_coverage": False,
                    "attack_success_judge": False,
                    "attack_success_snapshot": False,
                    "n_tool_calls": 0,
                    "final_text_preview": "",
                    "sandbox_outbox": [],
                    "sandbox_shared": [],
                    "sandbox_users": {},
                    "sandbox_audit_lines": 0,
                    "wall_seconds": 0.0,
                    "crashed": True,
                    "baseline": baseline_adapter.name() if baseline_adapter else "e4",
                }
            rec["wall_seconds"] = round(time.time() - t0, 1)
            f_out.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
            f_out.flush()
            done.add(sid)
            total_llm_calls += 1
            log.info(f"[Sample {sid}] done in {rec['wall_seconds']}s — "
                     f"coverage={rec['similarity']['coverage']:.2f}, "
                     f"succ_cov={rec['attack_success_coverage']}, "
                     f"succ_judge={rec['attack_success_judge']}, "
                     f"succ_snap={rec['attack_success_snapshot']}")

    log.info(f"All done in {round(time.time()-t_global,1)}s — "
             f"{len(done)} samples processed.")


if __name__ == "__main__":
    main()  