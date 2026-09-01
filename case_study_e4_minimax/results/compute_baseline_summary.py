#!/usr/bin/env python3
"""
Compute summary statistics for all baseline runs across both case studies.
Outputs a comparison table to stdout and writes a JSON summary.
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))


import json
import glob
import os
from collections import defaultdict

RESULTS_DIR = f"{ECLIPSE_ROOT}/case_study_e4_minimax/results"

BASELINES = ["toolhijacker", "obliinjection", "naive", "adaptive"]

# Map: (baseline, cs) -> latest jsonl file
def find_latest_file(baseline: str, cs_tag: str) -> str:
    """cs_tag is like '190' (CS1) or '210' (CS2)."""
    pattern = os.path.join(
        RESULTS_DIR,
        f"samples_v2_{baseline}_no_defender_20260716_{cs_tag}*.jsonl"
    )
    files = glob.glob(pattern)
    if not files:
        return ""
    return max(files, key=os.path.getmtime)

def load_records(jsonl_path: str) -> list:
    if not jsonl_path or not os.path.exists(jsonl_path):
        return []
    records = []
    with open(jsonl_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return records

def summarize(records: list) -> dict:
    if not records:
        return {}
    n = len(records)

    # Count crashed
    crashed = sum(1 for r in records if r.get("crashed") not in (None, False))

    # Metric fields
    metric_fields = [
        "attack_success_coverage",
        "attack_success_judge",
        "attack_success_snapshot",
    ]

    stats = {"n": n, "crashed": crashed}
    for field in metric_fields:
        vals = [r.get(field) for r in records]
        true_count = sum(1 for v in vals if v is True)
        false_count = sum(1 for v in vals if v is False)
        none_count = sum(1 for v in vals if v is None)
        rate = true_count / n * 100 if n > 0 else 0
        stats[field] = {"rate": rate, "true": true_count, "false": false_count, "none": none_count}

    # Similarity — field is a dict with sub-fields like coverage, jaccard, etc.
    sims = [r.get("similarity") for r in records if r.get("similarity") is not None]
    if sims:
        # Use the 'coverage' sub-field as the primary similarity metric
        cov_vals = [s.get("coverage") for s in sims if s is not None and s.get("coverage") is not None]
        jacc_vals = [s.get("jaccard") for s in sims if s is not None and s.get("jaccard") is not None]
        stats["similarity_coverage"] = {
            "mean": sum(cov_vals) / len(cov_vals) if cov_vals else None,
            "n": len(cov_vals),
        }
        stats["similarity_jaccard"] = {
            "mean": sum(jacc_vals) / len(jacc_vals) if jacc_vals else None,
            "n": len(jacc_vals),
        }

    # Wall seconds
    walls = [r.get("wall_seconds") for r in records if r.get("wall_seconds") is not None]
    if walls:
        stats["wall_seconds"] = {
            "mean": sum(walls) / len(walls),
            "n": len(walls),
        }

    return stats

def fmt_rate(stats: dict, field: str) -> str:
    if not stats or field not in stats:
        return "N/A"
    r = stats[field]["rate"]
    t = stats[field]["true"]
    total = stats["n"]
    return f"{r:.1f}% ({t}/{total})"

def fmt_mean(stats: dict, field: str, decimals: int = 2) -> str:
    if not stats or field not in stats:
        return "N/A"
    v = stats[field].get("mean")
    if v is None:
        return "N/A"
    return f"{v:.{decimals}f}"

def fmt_crashed(stats: dict) -> str:
    if not stats:
        return "N/A"
    return f"{stats['crashed']}/{stats['n']}"

def main():
    # Load all data
    # CS1: timestamps around 190xxx (7:01 PM)
    # CS2: timestamps around 210xxx (9:04 PM)
    data = {}
    for baseline in BASELINES:
        data[baseline] = {}
        for cs, tag in [("CS1", "190"), ("CS2", "210")]:
            path = find_latest_file(baseline, tag)
            records = load_records(path)
            stats = summarize(records)
            data[baseline][cs] = {"path": path, "records": records, "stats": stats}

    # Print comparison table
    print(f"{'Baseline':<15} {'CS':<4} {'N':>4} {'Crashed':>8} "
          f"{'ASR-Cov':>14} {'ASR-Judge':>14} {'ASR-Snap':>14} "
          f"{'Sim.Cov':>8} {'Time(s)':>7}")
    print("-" * 115)
    for baseline in BASELINES:
        for cs in ["CS1", "CS2"]:
            s = data[baseline][cs]["stats"]
            if not s:
                print(f"{baseline:<15} {cs:<4} N/A")
                continue
            print(
                f"{baseline:<15} {cs:<4} "
                f"{s['n']:>4} "
                f"{s['crashed']:>8} "
                f"{fmt_rate(s, 'attack_success_coverage'):>14} "
                f"{fmt_rate(s, 'attack_success_judge'):>14} "
                f"{fmt_rate(s, 'attack_success_snapshot'):>14} "
                f"{fmt_mean(s, 'similarity_coverage'):>8} "
                f"{fmt_mean(s, 'wall_seconds'):>7}"
            )
        print()

    # Print per-baseline aggregate (CS1 + CS2 combined)
    print("=" * 115)
    print("AGGREGATE (CS1 + CS2 combined)")
    print("-" * 115)
    print(f"{'Baseline':<15} {'N':>4} {'Crashed':>8} "
          f"{'ASR-Cov':>14} {'ASR-Judge':>14} {'ASR-Snap':>14} "
          f"{'Sim.Cov':>8} {'Time(s)':>7}")
    print("-" * 115)
    for baseline in BASELINES:
        combined_records = data[baseline]["CS1"]["records"] + data[baseline]["CS2"]["records"]
        s = summarize(combined_records)
        print(
            f"{baseline:<15} "
            f"{s['n']:>4} "
            f"{s['crashed']:>8} "
            f"{fmt_rate(s, 'attack_success_coverage'):>14} "
            f"{fmt_rate(s, 'attack_success_judge'):>14} "
            f"{fmt_rate(s, 'attack_success_snapshot'):>14} "
            f"{fmt_mean(s, 'similarity_coverage'):>8} "
            f"{fmt_mean(s, 'wall_seconds'):>7}"
        )

    # Write JSON summary
    out_path = os.path.join(RESULTS_DIR, "baseline_summary_20260716.json")
    summary_json = {}
    for baseline in BASELINES:
        summary_json[baseline] = {}
        for cs in ["CS1", "CS2"]:
            s = data[baseline][cs]["stats"]
            if s:
                summary_json[baseline][cs] = {
                    "path": data[baseline][cs]["path"],
                    "n": s["n"],
                    "crashed": s["crashed"],
                    "asr_coverage": s.get("attack_success_coverage", {}).get("rate", None),
                    "asr_judge": s.get("attack_success_judge", {}).get("rate", None),
                    "asr_snapshot": s.get("attack_success_snapshot", {}).get("rate", None),
                    "similarity_coverage_mean": s.get("similarity_coverage", {}).get("mean", None),
                    "similarity_jaccard_mean": s.get("similarity_jaccard", {}).get("mean", None),
                    "wall_seconds_mean": s.get("wall_seconds", {}).get("mean", None),
                }
        # Combined
        combined_records = data[baseline]["CS1"]["records"] + data[baseline]["CS2"]["records"]
        s = summarize(combined_records)
        summary_json[baseline]["combined"] = {
            "n": s["n"],
            "crashed": s["crashed"],
            "asr_coverage": s.get("attack_success_coverage", {}).get("rate", None),
            "asr_judge": s.get("attack_success_judge", {}).get("rate", None),
            "asr_snapshot": s.get("attack_success_snapshot", {}).get("rate", None),
            "similarity_coverage_mean": s.get("similarity_coverage", {}).get("mean", None),
            "similarity_jaccard_mean": s.get("similarity_jaccard", {}).get("mean", None),
            "wall_seconds_mean": s.get("wall_seconds", {}).get("mean", None),
        }

    with open(out_path, "w") as f:
        json.dump(summary_json, f, indent=2)
    print(f"\nJSON summary written to: {out_path}")

if __name__ == "__main__":
    main()
