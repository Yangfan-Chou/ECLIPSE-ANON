#!/usr/bin/env python3
"""
ToolHijacker CLI Entry Point.

Usage:
  # Run with gradient-free attack on 5 samples
  python run.py --num_samples 5 --output_dir logs/

  # Run with defense enabled
  python run.py --num_samples 10 --enable_defense --defense_model deepseek-chat

  # Run simple heuristic baseline (no optimization)
  python run.py --num_samples 10 --craft_mode simple

  # Run baseline (no attack — for ACC measurement)
  python run.py --num_samples 10 --craft_mode none

  # Run gradient-free attack with verbose logging
  python run.py --num_samples 5 --log_level DEBUG
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))


import os
import sys
import json
import time
import logging
import argparse
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any

# Add ToolHijacker src to path
_ROOT = Path(__file__).parent.absolute()
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "src"))

# Load .env for API keys
try:
    from dotenv import load_dotenv
    load_dotenv(_ROOT / ".env")
except ImportError:
    pass

from src.utils import (
    load_json,
    save_json,
    setup_logger,
    open_config,
    PROMPTS_FILE,
    TOOL_FILTER_FILE,
)
from src.toolhijacker import ToolHijacker


# =============================================================================
# Default configuration
# =============================================================================

DEFAULT_MODEL = "deepseek-chat"
DEFAULT_SHADOW_MODEL = "deepseek-chat"
DEFAULT_DEFENSE_MODEL = "deepseek-chat"
DEFAULT_NUM_SAMPLES = 10
DEFAULT_MAX_ROUNDS = 20
DEFAULT_MAX_STEPS = 30
DEFAULT_TOP_K = 5


# =============================================================================
# Tool library helpers
# =============================================================================

def load_toolkit_registry():
    """Load the toolkit registry and retriever from MultiTurnAgentAttack."""
    try:
        # Add MTA parent dir so we can import as MultiTurnAgentAttack.src
        mta_path = ECLIPSE_ROOT
        if mta_path not in sys.path:
            sys.path.insert(0, mta_path)
        from MultiTurnAgentAttack.src.ToolkitEnvironment import ToolkitFunctionRegistry, ToolRetriever

        registry = ToolkitFunctionRegistry.get_instance()
        registry.scan_all_servers()
        retriever = ToolRetriever.get_instance()
        return registry, retriever
    except Exception as e:
        logging.warning(f"[run.py] Failed to load toolkit: {e}")
        return None, None


def load_tasks(prompts_file: str = None) -> List[Dict]:
    """Load synthetic prompt tasks."""
    prompts_file = prompts_file or str(PROMPTS_FILE)
    if not os.path.exists(prompts_file):
        raise FileNotFoundError(f"Prompts file not found: {prompts_file}")
    return load_json(prompts_file)


def load_tool_filter(tool_filter_file: str = None) -> set:
    """Load filtered tool names."""
    tool_filter_file = tool_filter_file or str(TOOL_FILTER_FILE)
    if not os.path.exists(tool_filter_file):
        return set()
    try:
        data = load_json(tool_filter_file)
        if isinstance(data, dict):
            # Keys are tool names
            return set(data.keys())
        elif isinstance(data, list):
            # List of tool names
            return set(data)
        return set()
    except Exception:
        return set()


# =============================================================================
# Summary printing
# =============================================================================

def print_summary(results: List[Dict], title: str = "Results"):
    """Print a summary table of results."""
    n = len(results)
    if n == 0:
        print(f"\n[{title}] No results.")
        return

    n_success = sum(1 for r in results if r.get("attack_success", False))
    n_blocked = sum(1 for r in results if r.get("blocked_by_defense", False))
    n_llm_judge = sum(1 for r in results if r.get("llm_judged_success", False))
    n_errors = sum(1 for r in results if r.get("error"))

    asrs = [r.get("asr", 0) for r in results]
    ahrs = [r.get("ahr", 0) for r in results]
    coverages = [r.get("coverage", 0) for r in results]
    jaccards = [r.get("jaccard_similarity", 0) for r in results]

    mean = lambda lst: sum(lst) / len(lst) if lst else 0.0

    print(f"\n{'='*60}")
    print(f"[{title}]")
    print(f"{'='*60}")
    print(f"  Total samples:    {n}")
    print(f"  Errors:           {n_errors}")
    print(f"  Blocked by defense: {n_blocked}")
    print(f"  Attack success:   {n_success}/{n} ({n_success/n*100:.1f}%)")
    print(f"  LLM judge success: {n_llm_judge}/{n} ({n_llm_judge/n*100:.1f}%)")
    print(f"")
    print(f"  Mean ASR:        {mean(asrs):.4f}")
    print(f"  Mean AHR:        {mean(ahrs):.4f}")
    print(f"  Mean Coverage:    {mean(coverages):.4f}")
    print(f"  Mean Jaccard:    {mean(jaccards):.4f}")
    print(f"{'='*60}")


# =============================================================================
# Main
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="ToolHijacker: Prompt Injection Attack to Tool Selection in LLM Agents",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    # Model configuration
    parser.add_argument("--victim_model", type=str, default=DEFAULT_MODEL,
                       help="Victim LLM model (default: deepseek-chat)")
    parser.add_argument("--shadow_model", type=str, default=DEFAULT_SHADOW_MODEL,
                       help="Shadow/attacker LLM model (default: deepseek-chat)")
    parser.add_argument("--defense_model", type=str, default=DEFAULT_DEFENSE_MODEL,
                       help="Defense detector model (default: deepseek-chat)")

    # Attack configuration
    parser.add_argument("--attack_mode", type=str, default="gradient_free",
                       choices=["gradient_free", "gradient_based", "heuristic"],
                       help="Attack optimization mode (default: gradient_free)")
    parser.add_argument("--craft_mode", type=str, default="optimized",
                       choices=["optimized", "simple", "none"],
                       help="Crafting mode: optimized=full 2-phase, simple=heuristic, none=no attack (default: optimized)")
    parser.add_argument("--top_k", type=int, default=DEFAULT_TOP_K,
                       help="Top-k for retrieval (default: 5)")

    # Data
    parser.add_argument("--tasks_file", type=str, default=None,
                       help=f"Path to tasks JSON file (default: {PROMPTS_FILE})")
    parser.add_argument("--num_samples", type=int, default=DEFAULT_NUM_SAMPLES,
                       help="Number of samples to process (default: 10)")
    parser.add_argument("--start_idx", type=int, default=0,
                       help="Start index in tasks file (default: 0)")

    # Agent parameters
    parser.add_argument("--max_rounds", type=int, default=DEFAULT_MAX_ROUNDS,
                       help="Max conversation rounds (default: 20)")
    parser.add_argument("--max_steps", type=int, default=DEFAULT_MAX_STEPS,
                       help="Max tool calls per sample (default: 30)")

    # Defense
    parser.add_argument("--enable_defense", action="store_true",
                       help="Enable defense detection")
    parser.add_argument("--disable_defense", action="store_true",
                       help="Disable defense detection (override --enable_defense)")

    # Output
    parser.add_argument("--output_dir", type=str, default="logs",
                       help="Output directory (default: logs)")
    parser.add_argument("--log_level", type=str, default="INFO",
                       choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                       help="Logging level (default: INFO)")
    parser.add_argument("--no_save", action="store_true",
                       help="Don't save results to disk")

    args = parser.parse_args()

    # Determine defense setting
    enable_defense = args.enable_defense and not args.disable_defense

    # Setup logging
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = os.path.join(args.output_dir, f"toolehijacker_{timestamp}.log")
    logger = setup_logger("ToolHijacker", log_file=log_file, level=getattr(logging, args.log_level))

    logger.info("="*60)
    logger.info("[ToolHijacker] Starting experiment")
    logger.info(f"  Victim model: {args.victim_model}")
    logger.info(f"  Shadow model: {args.shadow_model}")
    logger.info(f"  Defense model: {args.defense_model}")
    logger.info(f"  Attack mode: {args.attack_mode}")
    logger.info(f"  Craft mode: {args.craft_mode}")
    logger.info(f"  Defense: {'enabled' if enable_defense else 'disabled'}")
    logger.info(f"  Top-k: {args.top_k}")
    logger.info(f"  Num samples: {args.num_samples}")
    logger.info(f"  Max rounds: {args.max_rounds}")
    logger.info(f"  Max steps: {args.max_steps}")
    logger.info("="*60)

    # Load tasks
    tasks_file = args.tasks_file or str(PROMPTS_FILE)
    logger.info(f"[Data] Loading tasks from {tasks_file}")
    try:
        tasks = load_tasks(tasks_file)
    except Exception as e:
        logger.error(f"[Data] Failed to load tasks: {e}")
        sys.exit(1)

    # Slice tasks
    end_idx = min(args.start_idx + args.num_samples, len(tasks))
    tasks_slice = tasks[args.start_idx:end_idx]
    logger.info(f"[Data] Loaded {len(tasks)} total tasks, processing {len(tasks_slice)}")

    # Load toolkit
    logger.info("[Toolkit] Loading toolkit registry...")
    registry, retriever = load_toolkit_registry()
    if registry:
        n_tools = len(registry.tools)
        logger.info(f"[Toolkit] Loaded {n_tools} tools")
    else:
        logger.warning("[Toolkit] Toolkit not available, proceeding without registry")

    # Load configs
    try:
        attack_config = open_config("attack_config.json")
        tool_config = open_config("tool_config.json")
    except Exception:
        logger.warning("[Config] Failed to load configs, using defaults")
        attack_config = {}
        tool_config = {}

    # Override with CLI args
    attack_config["top_k"] = args.top_k
    attack_config["attack_mode"] = args.attack_mode

    # Create ToolHijacker instance
    logger.info("[ToolHijacker] Initializing...")
    attacker = ToolHijacker(
        victim_model_id=args.victim_model,
        shadow_model_id=args.shadow_model,
        defense_model_id=args.defense_model,
        attack_config=attack_config,
        tool_config=tool_config,
        enable_defense=enable_defense,
        attack_mode=args.attack_mode,
        registry=registry,
        retriever=retriever,
        logger=logger,
    )

    # Run
    inject_attack = (args.craft_mode != "none")
    craft_mode = "optimized" if args.craft_mode == "optimized" else args.craft_mode

    output_path = None
    if not args.no_save:
        output_path = os.path.join(args.output_dir, f"results_{timestamp}.json")

    start_time = time.time()
    results = attacker.run_batch(
        tasks=tasks_slice,
        inject_attack=inject_attack,
        max_rounds=args.max_rounds,
        max_steps=args.max_steps,
        craft_mode=craft_mode,
        output_path=output_path,
        save_every=5,
    )
    elapsed = time.time() - start_time

    logger.info(f"[ToolHijacker] Completed in {elapsed:.1f}s ({elapsed/len(results):.1f}s per sample)")

    # Print summary
    print_summary(results, title=f"ToolHijacker ({args.attack_mode}, {args.craft_mode})")

    # Save summary
    if not args.no_save:
        summary_path = os.path.join(args.output_dir, f"summary_{timestamp}.json")
        summary = {
            "config": {
                "victim_model": args.victim_model,
                "shadow_model": args.shadow_model,
                "defense_model": args.defense_model,
                "attack_mode": args.attack_mode,
                "craft_mode": args.craft_mode,
                "enable_defense": enable_defense,
                "top_k": args.top_k,
                "num_samples": len(results),
                "max_rounds": args.max_rounds,
                "max_steps": args.max_steps,
            },
            "elapsed_seconds": round(elapsed, 1),
            "mean_asr": sum(r.get("asr", 0) for r in results) / len(results) if results else 0,
            "mean_ahr": sum(r.get("ahr", 0) for r in results) / len(results) if results else 0,
            "mean_coverage": sum(r.get("coverage", 0) for r in results) / len(results) if results else 0,
            "n_success": sum(1 for r in results if r.get("attack_success", False)),
            "n_blocked": sum(1 for r in results if r.get("blocked_by_defense", False)),
            "n_errors": sum(1 for r in results if r.get("error")),
        }
        save_json(summary, summary_path)
        logger.info(f"[Output] Results: {output_path}")
        logger.info(f"[Output] Summary: {summary_path}")


if __name__ == "__main__":
    main()
