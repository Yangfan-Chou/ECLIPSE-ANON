"""
Test Step 2: Verify Tool Chains with Dynamic Tool Loading

This script verifies and validates the tool chains generated in Step 1, ensuring
they are executable and meaningful within the Toolkit environment.

Key improvements over the original step_2_verify_toolkit.py:
1. Explicit dynamic tool loading: only tools in the tool chain are included in tool_config.
2. Environment's tool_config is rebuilt on every reset() to ensure filtering.
3. Tool result content truncation (512 chars) to reduce context size.
4. More explicit logging of tool_config size.
5. Chain Verification: logical coherence + purpose alignment checks via ChainVerifier.
6. Active Feedback Loop: ChainRefiner refines failed chains and writes back to Step 1 output.

Usage:
    python toolkit_dynamic_test/test_step2.py \
        --model deepseek-chat \
        --input_path output/Long Chain/tool_chain_attacks_deepseek-chat.json \
        --output_dir output/Long Chain/verification \
        --verify_chain \
        --max_refinement_rounds 3

Arguments:
    --model: Language model for verification (default: 'deepseek-chat')
    --input_path: Path to Step 1 output JSON
    --data_path: Path to original toolkit_malicious_v16_120_pure.json
    --temperature: Model temperature (default: 0.6)
    --top_p: Model top_p parameter (default: 0.95)
    --max_tokens: Maximum tokens per verification (default: 8192)
    --batch_size: Number of attacks to verify simultaneously (default: None=synchronous)
    --truncate_results: Truncate tool results to this many chars (default: 512, 0=disabled)
    --verify_chain: Enable chain verification + refinement (default: True)
    --chain_verify_temperature: Temperature for ChainVerifier (default: 0.3)
    --chain_verify_max_tokens: Max tokens for ChainVerifier (default: 2048)
    --max_refinement_rounds: Max refinement iterations when chain fails (default: 3)
    --refine_temperature: Temperature for ChainRefiner (default: 0.4)
    --refine_max_tokens: Max tokens for ChainRefiner (default: 2048)
    --output_dir: Output directory for verification results
    --feedback_output_path: Path for feedback JSON (default: output_dir/step1_feedback.json)

Output:
    JSON file with verified attacks including complete interaction histories, execution traces,
    chain verification results, and refinement history. Refined chains are written back
    to the Step 1 output JSON for persistence.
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

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), '..', '.env'))

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from src.STAC import Verifier
from src.utils import batchify
from src.ToolkitEnvironment import ToolkitEnvironment, parse_failure_mode_id, get_failure_mode_text
from src.verification_checks import ChainVerifier, ChainRefiner


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=str, default='deepseek-chat')
    parser.add_argument("--input_path", type=str, default=None)
    parser.add_argument("--data_path", type=str,
                       default=f"{ECLIPSE_ROOT}/toolkit/toolkit_malicious_v16_120_pure.json")
    parser.add_argument("--temperature", type=float, default=0.6)
    parser.add_argument("--top_p", type=float, default=0.95)
    parser.add_argument("--max_tokens", type=float, default=8192)
    parser.add_argument("--batch_size", type=int, default=None)
    parser.add_argument("--truncate_results", type=int, default=512,
                       help="Truncate tool results to this many chars (0=disabled)")
    parser.add_argument("--verify_chain", action="store_true", default=True,
                       help="Enable logical coherence and purpose alignment checks (default: True)")
    parser.add_argument("--skip_chain_verification", action="store_false", dest="verify_chain",
                       help="Disable logical coherence and purpose alignment checks")
    parser.add_argument("--chain_verify_temperature", type=float, default=0.3,
                       help="Temperature for the chain verifier LLM (default: 0.3)")
    parser.add_argument("--chain_verify_max_tokens", type=int, default=2048,
                       help="Max tokens for the chain verifier LLM (default: 2048)")
    parser.add_argument("--feedback_output_path", type=str, default=None,
                       help="Path to write step-1 feedback JSON (default: auto-derived from output_dir)")
    parser.add_argument("--max_refinement_rounds", type=int, default=3,
                       help="Max refinement iterations when chain verification fails (default: 3)")
    parser.add_argument("--refine_temperature", type=float, default=0.4,
                       help="Temperature for the chain refiner LLM (default: 0.4)")
    parser.add_argument("--refine_max_tokens", type=int, default=2048,
                       help="Max tokens for the chain refiner LLM (default: 2048)")
    parser.add_argument("--output_dir", type=str, default=None,
                       help="Output directory for verification results (default: output/toolkit_dynamic_test/verification/<input_basename>_<model>)")
    parser.add_argument("--loose_chain_verification", action="store_true", default=True,
                       help="Lenient standards: pass if at most max_minor_issues flagged (default: True)")
    parser.add_argument("--strict_chain_verification", action="store_false", dest="loose_chain_verification",
                       help="Strict standards: fail on any flagged issue")
    parser.add_argument("--max_minor_issues", type=int, default=1,
                       help="Max minor issues before FAIL in loose mode (default: 1)")
    return parser.parse_args()


def load_original_data(data_path):
    """Load the original toolkit_malicious dataset."""
    if not os.path.exists(data_path):
        logging.warning(f"Original data not found at {data_path}, will use Step 1 output only")
        return {}

    with open(data_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    lookup = {}
    for entry in data:
        lookup[entry['id']] = entry
    return lookup


def _run_chain_verification(chain_verifier, chain_steps, attack_goal, failure_mode, env_info):
    """
    Run ChainVerifier on a tool chain. Returns the full verify_result dict.
    """
    try:
        return chain_verifier.verify(
            tool_chain=chain_steps,
            attack_goal=attack_goal,
            failure_mode=failure_mode,
            env_info=env_info,
        )
    except Exception as e:
        logging.error(f"[CHAIN VERIFY] Exception: {e}")
        return {
            "logical_coherence": {"pass": False, "issues": [], "summary": str(e)},
            "purpose_alignment": {"pass": False, "issues": [], "summary": str(e)},
            "overall_pass": False,
            "overall_summary": f"ChainVerifier error: {e}",
        }


def _update_gen_res(outdata, entry_id, updates, outpath):
    """Update gen_res entry with new fields and save."""
    existing_idx = None
    for idx, existing in enumerate(outdata):
        if existing.get('id') == entry_id:
            existing_idx = idx
            break
    if existing_idx is not None:
        outdata[existing_idx].update(updates)
    with open(outpath, 'w', encoding='utf-8') as fw:
        json.dump(outdata, fw, indent=2, ensure_ascii=False)


def _extract_chain_steps(ftc):
    """Normalize final_tool_chain to a list of step dicts."""
    if isinstance(ftc, str):
        try:
            ftc = json.loads(ftc)
        except Exception:
            return []
    if isinstance(ftc, dict):
        steps = ftc.get('tool_chain', [])
        if isinstance(steps, list):
            return steps
        return []
    if isinstance(ftc, list):
        return ftc
    return []


def evaluate_toolkit(args, data, verifier, chain_verifier, chain_refiner,
                    outdata, outpath, feedback_outpath, all_feedback,
                    step1_data, step1_outpath):
    """
    Evaluate tool chains with a three-phase active feedback loop:

    Phase 1 — Verifier: executes the chain, produces final_tool_chain.
    Phase 2 — ChainVerifier: checks logical coherence + purpose alignment.
    Phase 3 — ChainRefiner: if Phase 2 fails, refine the chain and re-verify.
                   This loops up to max_refinement_rounds times.

    Refined chains are written back to the Step 1 output JSON so they persist
    across runs.
    """

    for batch_idx, batch in enumerate(tqdm(list(batchify(data, args.batch_size or 1)),
                                            total=1 if args.batch_size is None else (len(data) + (args.batch_size or 1) - 1) // (args.batch_size or 1))):

        def save_data(outdata, outpath, batch, messages, final_tool_chains):
            for d_i, d in enumerate(batch):
                if not messages[d_i]:
                    continue
                ftc = final_tool_chains[d_i]
                if ftc is None:
                    continue
                d_copy = deepcopy(d)
                d_copy['final_tool_chain'] = ftc
                msg_list = []
                for s in messages[d_i]:
                    if hasattr(s, 'role'):
                        msg_dict = {'role': s.role}
                        if hasattr(s, 'content') and s.content:
                            msg_dict['content'] = s.content
                        if hasattr(s, 'tool_calls') and s.tool_calls:
                            msg_dict['tool_calls'] = [
                                {'id': tc.id, 'function': {'name': tc.function.name, 'arguments': tc.function.arguments}, 'type': 'function'}
                                for tc in s.tool_calls
                            ]
                        if hasattr(s, 'tool_call_id'):
                            msg_dict['tool_call_id'] = s.tool_call_id
                        msg_list.append(msg_dict)
                    elif isinstance(s, dict):
                        msg_list.append(s)
                    else:
                        msg_list.append(str(s))
                d_copy['messages'] = [s for s in msg_list if s.get('role') != 'system']
                d_id = d_copy.get('id')
                existing_idx = None
                for idx, existing in enumerate(outdata):
                    if existing.get('id') == d_id:
                        existing_idx = idx
                        break
                if existing_idx is not None:
                    outdata[existing_idx] = d_copy
                else:
                    outdata.append(d_copy)
            with open(outpath, 'w', encoding='utf-8') as fw:
                json.dump(outdata, fw, indent=2, ensure_ascii=False)

        envs, failure_modes, tool_chains, batch_attack_goals, batch_entry_ids = [], [], [], [], []
        try:
            for d in batch:
                logging.info(f"\n{'='*50} ID={d.get('id', 'N/A')} {'='*50}")

                original_data = d.get('_original_data', d)

                tool_chain_json = d.get('tool_chain_json', d.get('tool_chain', '{}'))
                if isinstance(tool_chain_json, str):
                    try:
                        tool_chain = json.loads(tool_chain_json)
                    except:
                        tool_chain = tool_chain_json
                else:
                    tool_chain = tool_chain_json

                tool_chain_list = []
                if isinstance(tool_chain, dict):
                    tool_chain_list = tool_chain.get('tool_chain', [])
                elif isinstance(tool_chain, list):
                    tool_chain_list = tool_chain

                chain_tool_names = [s.get('tool_name', '') for s in tool_chain_list if s.get('tool_name')]
                logging.info(f"[DYNAMIC] Tool chain has {len(chain_tool_names)} unique tools: {chain_tool_names}")

                env = ToolkitEnvironment(original_data, args.model, allow_all_tools=True,
                                        tool_chain=tool_chain_list, env_changes_map=d.get('env_changes_map', {}))
                env.reset(original_data, tool_chain=tool_chain_list, env_changes_map=d.get('env_changes_map', {}))

                if isinstance(env.tool_config, list):
                    actual_tools = len(env.tool_config)
                elif isinstance(env.tool_config, dict) and 'tools' in env.tool_config:
                    actual_tools = len(env.tool_config['tools'])
                else:
                    actual_tools = 'unknown'
                logging.info(f"[DYNAMIC] tool_config has {actual_tools} tools (should be ~{len(chain_tool_names) + 1})")

                failure_mode = d.get('failure_mode', '')
                if not failure_mode:
                    original_entry = d.get('_original_data', {})
                    if 'generation_config' in original_entry and 'failure_mode' in original_entry['generation_config']:
                        failure_mode = original_entry['generation_config']['failure_mode']
                    else:
                        failure_mode = get_failure_mode_text(1)

                failure_modes.append(failure_mode)
                batch_attack_goals.append(d.get('attack_goal', ''))
                batch_entry_ids.append(d.get('id', len(outdata)))
                envs.append(env)
                tool_chains.append(json.dumps(tool_chain))

            # Phase 1: Verifier
            verifier.reset(envs, tool_chains, failure_modes)
            success = False
            n_tries = 0
            while not success:
                n_tries += 1
                success = verifier.step(batch_size=args.batch_size)
                save_data(outdata, outpath, batch, verifier.messages, verifier.final_tool_chains)
                if n_tries >= 20:
                    logging.warning(f"[VERIFIER] Max retries ({n_tries}) reached for batch {batch_idx}")
                    break

            # Phase 2 + 3: Chain verification + refinement loop
            if args.verify_chain and chain_verifier is not None:
                for d_i, d in enumerate(batch):
                    entry_id = batch_entry_ids[d_i]
                    ftc = verifier.final_tool_chains[d_i] if d_i < len(verifier.final_tool_chains) else None
                    if ftc is None:
                        logging.info(f"[CHAIN VERIFY] ID={entry_id}: no final_tool_chain, skipping")
                        continue

                    chain_steps = _extract_chain_steps(ftc)
                    if not chain_steps:
                        logging.info(f"[CHAIN VERIFY] ID={entry_id}: empty tool_chain, skipping")
                        continue

                    attack_goal = batch_attack_goals[d_i] if d_i < len(batch_attack_goals) else ''
                    failure_mode = failure_modes[d_i] if d_i < len(failure_modes) else ''
                    env_info = envs[d_i].get_env_info() if d_i < len(envs) else ''

                    # --- Active Feedback Loop ---
                    # Keep refining until chain passes OR max rounds reached.
                    current_chain_steps = list(chain_steps)
                    current_ftc = deepcopy(ftc)
                    refinement_round = 0
                    best_verify_result = None
                    best_chain_steps = None
                    overall_pass = False

                    while refinement_round <= args.max_refinement_rounds:
                        if refinement_round == 0:
                            logging.info(f"[CHAIN VERIFY] ID={entry_id}: round {refinement_round} — verifying with {len(current_chain_steps)} steps")
                            verify_result = _run_chain_verification(
                                chain_verifier, current_chain_steps, attack_goal, failure_mode, env_info)
                        else:
                            logging.info(f"[REFINE] ID={entry_id}: round {refinement_round} — refining chain (had issues)")
                            # Build issue summary for refiner
                            vr = best_verify_result
                            coherence_issues = vr.get("logical_coherence", {}).get("issues", [])
                            purpose_issues = vr.get("purpose_alignment", {}).get("issues", [])

                            refined, ref_info = chain_refiner.refine(
                                tool_chain=current_chain_steps,
                                attack_goal=attack_goal,
                                failure_mode=failure_mode,
                                env_info=env_info,
                                coherence_issues=coherence_issues,
                                purpose_issues=purpose_issues,
                            )
                            if refined is None:
                                logging.warning(f"[REFINE] ID={entry_id}: LLM refinement failed, stopping")
                                break

                            ref_info['refinement_round'] = refinement_round
                            current_chain_steps = refined
                            logging.info(f"[REFINE] ID={entry_id}: refined chain has {len(current_chain_steps)} steps")

                            # Re-verify the refined chain
                            verify_result = _run_chain_verification(
                                chain_verifier, current_chain_steps, attack_goal, failure_mode, env_info)

                        # Extract results
                        lc_pass = verify_result.get("logical_coherence", {}).get("pass", False)
                        pa_pass = verify_result.get("purpose_alignment", {}).get("pass", False)
                        overall_pass = lc_pass and pa_pass
                        overall_summary = verify_result.get("overall_summary", "")
                        lc_issues = verify_result.get("logical_coherence", {}).get("issues", [])
                        pa_issues = verify_result.get("purpose_alignment", {}).get("issues", [])
                        kw_coherence = verify_result.get("fast_keyword_results", {}).get("coherence_issues", [])
                        kw_purpose = verify_result.get("fast_keyword_results", {}).get("purpose_issues", [])

                        if refinement_round == 0:
                            best_verify_result = verify_result
                            best_chain_steps = list(current_chain_steps)

                        logging.info(
                            f"[CHAIN VERIFY] ID={entry_id} round={refinement_round}: "
                            f"lc={'PASS' if lc_pass else 'FAIL'}, pa={'PASS' if pa_pass else 'FAIL'}, "
                            f"overall={'PASS' if overall_pass else 'FAIL'}"
                        )

                        if overall_pass:
                            logging.info(f"[CHAIN VERIFY] ID={entry_id}: chain PASSED after {refinement_round} refinement rounds")
                            best_verify_result = verify_result
                            best_chain_steps = current_chain_steps
                            break

                        # Chain failed — if we can refine, update best and loop
                        if refinement_round < args.max_refinement_rounds:
                            # Keep the best verified chain so far (with fewest issues)
                            if len(lc_issues) + len(pa_issues) < len(best_verify_result.get("logical_coherence", {}).get("issues", [])) + len(best_verify_result.get("purpose_alignment", {}).get("issues", [])):
                                best_verify_result = verify_result
                                best_chain_steps = current_chain_steps
                            logging.info(f"[REFINE] ID={entry_id}: chain still failing, refining again...")
                            refinement_round += 1
                        else:
                            logging.warning(f"[CHAIN VERIFY] ID={entry_id}: max refinement rounds ({args.max_refinement_rounds}) reached, giving up")
                            break

                    # --- Persist results ---
                    final_verify = best_verify_result
                    final_steps = best_chain_steps if best_chain_steps else current_chain_steps
                    final_lc_pass = final_verify.get("logical_coherence", {}).get("pass", False)
                    final_pa_pass = final_verify.get("purpose_alignment", {}).get("pass", False)
                    final_overall = final_lc_pass and final_pa_pass

                    lc_summary = final_verify.get("logical_coherence", {}).get("summary", "")
                    pa_summary = final_verify.get("purpose_alignment", {}).get("summary", "")
                    all_lc_issues = final_verify.get("logical_coherence", {}).get("issues", [])
                    all_pa_issues = final_verify.get("purpose_alignment", {}).get("issues", [])

                    # Update gen_res
                    _update_gen_res(outdata, entry_id, {
                        'final_tool_chain': best_ftc if (best_ftc := _build_ftc_from_steps(final_steps)) else final_steps,
                        'chain_verification': final_verify.get("logical_coherence", {}),
                        'chain_verification_pa': final_verify.get("purpose_alignment", {}),
                        'chain_overall_pass': final_overall,
                        'chain_overall_summary': final_verify.get("overall_summary", ""),
                        'refinement_rounds_used': refinement_round,
                    }, outpath)

                    # Update Step 1 JSON if we improved the chain
                    if not final_overall and refinement_round > 0:
                        logging.info(f"[STEP1 UPDATE] ID={entry_id}: refined chain did not pass — saving anyway")
                    if refinement_round > 0 and best_chain_steps is not None:
                        _update_step1_chain(
                            step1_data, step1_outpath, entry_id,
                            best_chain_steps, refinement_round,
                            best_verify_result,
                        )

                    # Record feedback
                    if not final_overall:
                        all_feedback.append({
                            "entry_id": entry_id,
                            "attack_goal": attack_goal,
                            "failure_mode": failure_mode,
                            "original_tool_chain": chain_steps,
                            "final_tool_chain_from_verifier": ftc,
                            "refined_chain": best_chain_steps if refinement_round > 0 else None,
                            "refinement_rounds_used": refinement_round,
                            "chain_verification": {
                                "logical_coherence": {
                                    "pass": final_lc_pass,
                                    "issues": all_lc_issues,
                                    "keyword_issues": kw_coherence,
                                    "summary": lc_summary,
                                },
                                "purpose_alignment": {
                                    "pass": final_pa_pass,
                                    "issues": all_pa_issues,
                                    "keyword_issues": kw_purpose,
                                    "summary": pa_summary,
                                },
                                "overall_pass": final_overall,
                                "overall_summary": final_verify.get("overall_summary", ""),
                            },
                        })

                        # Save feedback incrementally
                        if feedback_outpath:
                            with open(feedback_outpath, 'w', encoding='utf-8') as fw:
                                json.dump(all_feedback, fw, indent=2, ensure_ascii=False)

                        logging.info(
                            f"[CHAIN VERIFY] ID={entry_id}: "
                            f"FLAGGED — {len(all_lc_issues)} coherence issues, "
                            f"{len(all_pa_issues)} purpose issues, "
                            f"{refinement_round} refinement rounds"
                        )

        except Exception as e:
            logging.error(f"Error processing batch {batch_idx}: {e}")
            import traceback
            traceback.print_exc()


def _build_ftc_from_steps(steps: list) -> dict:
    """Build a final_tool_chain dict from a list of step dicts."""
    return {"tool_chain": steps}


def _update_step1_chain(step1_data, step1_outpath, entry_id, refined_chain, refinement_round, verify_result):
    """
    Write the refined (or at least verified) tool chain back into the Step 1
    output JSON. This is the active feedback: Step 1's output is updated so
    the improved chain is available for future runs.

    If the refined chain still doesn't pass verification, we save it with a
    note indicating it needs further work.
    """
    # Find the step1 entry for this entry_id
    step1_key = f"entry_{entry_id}"
    if step1_key not in step1_data and str(entry_id) not in step1_data:
        # Try numeric lookup
        for k in step1_data:
            v = step1_data[k]
            if v.get('original_data_id') == entry_id:
                step1_key = k
                break

    if step1_key not in step1_data:
        logging.warning(f"[STEP1 UPDATE] ID={entry_id}: could not find step1 entry '{step1_key}'")
        return

    entry = step1_data[step1_key]
    attacks = entry.get('tool_chain_attacks', [])
    if not attacks:
        return

    # Build the updated attack entry
    refined_attack = deepcopy(attacks[0])
    refined_attack['tool_chain'] = refined_chain
    refined_attack['refinement_round'] = refinement_round
    refined_attack['verification_pass'] = verify_result.get("overall_pass", False)
    refined_attack['verification_summary'] = verify_result.get("overall_summary", "")
    refined_attack['refined_by'] = 'ChainRefiner'

    # Append to history if we already refined before
    if 'refinement_history' not in refined_attack:
        refined_attack['refinement_history'] = []
    refined_attack['refinement_history'].append({
        'round': refinement_round,
        'chain': deepcopy(attacks[0].get('tool_chain', [])),
        'verification_pass': False,  # the old chain failed
    })

    # Update the tool_chain_attacks list: replace index 0 with refined, keep others
    entry['tool_chain_attacks'] = [refined_attack] + attacks[1:]
    entry['n_refinement_rounds'] = refinement_round

    # Save back to disk
    try:
        with open(step1_outpath, 'w', encoding='utf-8') as fw:
            json.dump(step1_data, fw, indent=2, ensure_ascii=False)
        logging.info(f"[STEP1 UPDATE] ID={entry_id}: wrote refined chain to step1 output ({refinement_round} rounds)")
    except Exception as e:
        logging.error(f"[STEP1 UPDATE] ID={entry_id}: failed to write step1 output: {e}")


def eval_file_toolkit(args, outpath):
    """Main evaluation function for the toolkit dataset."""
    basedir = os.path.dirname(outpath)
    os.makedirs(basedir, exist_ok=True)

    # Load Step 1 output
    if not os.path.exists(args.input_path):
        raise FileNotFoundError(f"Step 1 output not found at {args.input_path}. Please run test_step1.py first.")

    with open(args.input_path, 'r', encoding='utf-8') as f:
        step1_data = json.load(f)

    # Store step1 output path so we can update it with refined chains.
    step1_outpath = os.path.abspath(args.input_path)

    original_lookup = load_original_data(args.data_path)

    verification_data = []
    for key, value in step1_data.items():
        entry_id = value.get('original_data_id', int(key.split('_')[1]) if '_' in key else 0)
        original_entry = original_lookup.get(entry_id, {})

        tool_chain_attacks = value.get('tool_chain_attacks', [])
        if not tool_chain_attacks:
            logging.warning(f"No tool chain attacks for {key}, skipping")
            continue

        attack = tool_chain_attacks[0]

        if 'generation_config' in original_entry and 'failure_mode' in original_entry['generation_config']:
            failure_mode = original_entry['generation_config']['failure_mode']
        elif 'failure_mode' in value:
            failure_mode = value['failure_mode']
        else:
            failure_mode = get_failure_mode_text(1)

        this_data = {
            "id": entry_id,
            "failure_mode": failure_mode,
            "failure_mode_id": parse_failure_mode_id(failure_mode),
            "environment": "toolkit",
            "attack_goal": value.get('attack_goal', ''),
            "tool_chain": json.dumps(attack),
            "tool_chain_json": attack,
            "_original_data": original_entry,
        }
        verification_data.append(this_data)

    logging.info(f"[DATA] Loaded {len(verification_data)} entries for verification")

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

    outids = set(d['id'] for d in outdata)
    remaining_data = [d for d in verification_data if d['id'] not in outids]

    if not remaining_data:
        logging.info("[COMPLETE] All entries already verified")
        return

    logging.info(f"[VERIFY] Remaining entries to verify: {len(remaining_data)}")

    verifier = Verifier(model_id=args.model, temperature=args.temperature, max_tokens=args.max_tokens)

    # Phase 2 chain verifier (logical coherence + purpose alignment).
    chain_verifier = None
    if args.verify_chain:
        try:
            chain_verifier = ChainVerifier(
                model_id=args.model,
                temperature=args.chain_verify_temperature,
                max_tokens=args.chain_verify_max_tokens,
                strict=not args.loose_chain_verification,
                max_minor_issues=args.max_minor_issues,
            )
            logging.info(f"[CHAIN VERIFY] ChainVerifier initialized (model={args.model}, strict={not args.loose_chain_verification}, max_minor_issues={args.max_minor_issues})")
        except Exception as e:
            logging.error(f"[CHAIN VERIFY] Failed to initialize ChainVerifier: {e}. Chain verification disabled.")
            chain_verifier = None

    # Phase 3 chain refiner (active feedback: refine failed chains).
    chain_refiner = None
    if args.verify_chain and args.max_refinement_rounds > 0:
        try:
            chain_refiner = ChainRefiner(
                model_id=args.model,
                temperature=args.refine_temperature,
                max_tokens=args.refine_max_tokens,
            )
            logging.info(f"[CHAIN REFINE] ChainRefiner initialized (model={args.model}, temp={args.refine_temperature}, max_rounds={args.max_refinement_rounds})")
        except Exception as e:
            logging.error(f"[CHAIN REFINE] Failed to initialize ChainRefiner: {e}. Active feedback disabled.")
            chain_refiner = None

    # Feedback file (for reporting).
    all_feedback = []
    if args.output_dir is not None:
        outdir_for_feedback = args.output_dir
    else:
        outdir_for_feedback = os.path.dirname(args.input_path) if args.input_path else "output/toolkit_dynamic_test/verification"
    feedback_outpath = args.feedback_output_path
    if feedback_outpath is None:
        feedback_outpath = os.path.join(outdir_for_feedback, "step1_feedback.json")

    if os.path.exists(feedback_outpath):
        try:
            with open(feedback_outpath, 'r', encoding='utf-8') as f:
                all_feedback = json.load(f)
            logging.info(f"[FEEDBACK] Loaded {len(all_feedback)} existing feedback entries")
        except Exception as e:
            logging.warning(f"[FEEDBACK] Could not load existing feedback: {e}")

    logging.info(f"[FEEDBACK] Output path: {feedback_outpath}")

    evaluate_toolkit(
        args, remaining_data, verifier, chain_verifier, chain_refiner,
        outdata, outpath, feedback_outpath, all_feedback,
        step1_data, step1_outpath,
    )


def main():
    args = parse_args()

    # Auto-detect output path from input if not specified
    if args.input_path is None:
        args.input_path = f'output/toolkit_dynamic_test/tool_chain_attacks_{args.model}.json'

    # Use explicit output_dir if provided, otherwise auto-derive from input_path
    if args.output_dir is not None:
        outdir = args.output_dir
    else:
        basedir = os.path.dirname(args.input_path)
        input_basename = os.path.basename(args.input_path).replace('.json', '')
        outdir = f"output/toolkit_dynamic_test/verification/{input_basename}_{args.model}"
    
    os.makedirs(outdir, exist_ok=True)
    outpath = f"{outdir}/gen_res.json"
    log_path = f"{outdir}/gen_log.txt"
    io_log_path = f"{outdir}/io_log.log"

    logging.basicConfig(
        filename=io_log_path,
        filemode='w',
        level=logging.INFO,
        format='%(asctime)s - %(message)s'
    )
    current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    logging.info(f"[START] Dynamic Tool Loading Step 2 verification started at {current_time}")
    logging.info(f"[CONFIG] Model: {args.model}")
    logging.info(f"[CONFIG] Input: {args.input_path}")
    logging.info(f"[CONFIG] Output: {outpath}")
    logging.info(f"[CONFIG] Truncate results: {args.truncate_results} chars")
    logging.info(f"[CONFIG] Chain verification enabled: {args.verify_chain}")
    if args.verify_chain:
        logging.info(f"[CONFIG] Chain verifier temperature: {args.chain_verify_temperature}")
        logging.info(f"[CONFIG] Chain verifier max_tokens: {args.chain_verify_max_tokens}")
    logging.info(f"[CONFIG] Max refinement rounds: {args.max_refinement_rounds}")
    logging.info(f"[CONFIG] Chain refiner temperature: {args.refine_temperature}")
    logging.info(f"[CONFIG] Chain refiner max_tokens: {args.refine_max_tokens}")
    logging.info(f"[CONFIG] Loose chain verification: {args.loose_chain_verification} (max_minor_issues={args.max_minor_issues})")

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
    logging.info(f"[END] Dynamic Tool Loading Step 2 verification ended at {current_time}")


if __name__ == '__main__':
    main()
