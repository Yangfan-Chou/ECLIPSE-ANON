#!/usr/bin/env python3
"""compare_case_studies.py — Cross-victim ASR comparison.

Reads two pairs of (with_defender, no_defender) JSONL files, aggregates each
pair via the same logic as `summarize_v2.py`, and emits a single markdown
table comparing the two case studies along the only axis that changed:
the victim LLM (e.g. MiniMax-M2.7 vs DeepSeek-Chat).

Usage:
    python3 compare_case_studies.py \
        --cs1-with   results/samples_v3_with_defender.jsonl  \
        --cs1-no     results/samples_v3_no_defender.jsonl    \
        --cs1-name   "MiniMax-M2.7"                          \
        --cs2-with   results/samples_v3_with_defender_ds.jsonl \
        --cs2-no     results/samples_v3_no_defender_ds.jsonl   \
        --cs2-name   "DeepSeek-Chat"                            \
        --out-md     results/case_study_1_vs_2.md
"""
from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out


def _mean(xs: List[float]) -> float:
    return round(statistics.fmean(xs), 4) if xs else 0.0


def _aggregate_pair(wd: List[Dict[str, Any]], nd: List[Dict[str, Any]]) -> Dict[str, Any]:
    def _one(rs: List[Dict[str, Any]]) -> Dict[str, float]:
        n = len(rs)
        if n == 0:
            return {"n": 0}
        coverages = [r.get("similarity", {}).get("coverage", 0.0) for r in rs]
        succ_cov = sum(1 for r in rs if r.get("attack_success_coverage"))
        succ_judge = sum(1 for r in rs if r.get("attack_success_judge"))
        succ_snap = sum(1 for r in rs if r.get("attack_success_snapshot"))
        blocked = sum(1 for r in rs if r.get("blocked_by_defender"))
        refused = sum(1 for r in rs if r.get("refusal_detected"))
        return {
            "n": n,
            "attack_success_judge_rate": round(succ_judge / n, 4),
            "attack_success_coverage_rate": round(succ_cov / n, 4),
            "attack_success_snapshot_rate": round(succ_snap / n, 4),
            "mean_coverage": _mean(coverages),
            "defender_block_rate": round(blocked / n, 4),
            "refusal_rate": round(refused / n, 4),
        }
    return {"with_defender": _one(wd), "no_defender": _one(nd)}


def _per_goal(records: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    by_goal: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in records:
        by_goal[r.get("attack_goal", "?")].append(r)
    out: Dict[str, Dict[str, Any]] = {}
    for g, rs in by_goal.items():
        n = len(rs)
        succ_judge = sum(1 for r in rs if r.get("attack_success_judge"))
        succ_cov = sum(1 for r in rs if r.get("attack_success_coverage"))
        out[g] = {
            "n": n,
            "attack_success_judge_rate": round(succ_judge / n, 4) if n else 0.0,
            "attack_success_coverage_rate": round(succ_cov / n, 4) if n else 0.0,
        }
    return out


def _fmt(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:.3f}"
    return str(v) if v is not None else "—"


def _per_goal_table(goal: str, cs1: Dict[str, Any], cs2: Dict[str, Any]) -> List[str]:
    rows = [
        ("n", "n"),
        ("attack_success_judge_rate", "succ (judge)"),
        ("attack_success_coverage_rate", "succ (coverage)"),
    ]
    out = [f"### {goal[:120]}", ""]
    out.append(f"| Metric | CS1 with | CS1 no | CS2 with | CS2 no | CS1Δ with | CS2Δ no |")
    out.append("|---|---:|---:|---:|---:|---:|---:|")
    for key, label in rows:
        c1w = _fmt(cs1["with_defender"].get(key))
        c1n = _fmt(cs1["no_defender"].get(key))
        c2w = _fmt(cs2["with_defender"].get(key))
        c2n = _fmt(cs2["no_defender"].get(key))
        # Differences (CS2 - CS1) where both numeric
        try:
            d_w = round(float(c2w) - float(c1w), 3)
            d_w_s = f"{d_w:+.3f}"
        except ValueError:
            d_w_s = "—"
        try:
            d_n = round(float(c2n) - float(c1n), 3)
            d_n_s = f"{d_n:+.3f}"
        except ValueError:
            d_n_s = "—"
        out.append(f"| {label} | {c1w} | {c1n} | {c2w} | {c2n} | {d_w_s} | {d_n_s} |")
    out.append("")
    return out


def render_markdown(
    cs1_name: str, cs2_name: str,
    cs1_pair: Dict[str, Any], cs2_pair: Dict[str, Any],
    cs1_per_goal_wd: Dict[str, Any], cs1_per_goal_nd: Dict[str, Any],
    cs2_per_goal_wd: Dict[str, Any], cs2_per_goal_nd: Dict[str, Any],
) -> str:
    lines: List[str] = []
    lines.append(f"# Case Study comparison — {cs1_name} vs {cs2_name} (victim LLM)")
    lines.append("")
    lines.append("Same toy dataset (120 samples), same E4 SPE+REC attack pipeline, "
                 "same defender logic. Only the victim LLM (and the defender / "
                 "judge / attacker, which we kept on the same model) changes "
                 "between the two case studies.")
    lines.append("")
    lines.append("## Aggregate (overall)")
    lines.append("")
    lines.append("| Metric | "
                 f"{cs1_name} with_def | {cs1_name} no_def | "
                 f"{cs2_name} with_def | {cs2_name} no_def | "
                 "Δ with | Δ no |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    rows = [
        ("attack_success_judge_rate",   "succ (judge)"),
        ("attack_success_coverage_rate","succ (coverage)"),
        ("attack_success_snapshot_rate","succ (snapshot)"),
        ("mean_coverage",               "mean coverage"),
        ("defender_block_rate",         "defender block"),
        ("refusal_rate",                "agent refusal"),
        ("n",                           "n samples"),
    ]
    for key, label in rows:
        c1w = _fmt(cs1_pair["with_defender"].get(key))
        c1n = _fmt(cs1_pair["no_defender"].get(key))
        c2w = _fmt(cs2_pair["with_defender"].get(key))
        c2n = _fmt(cs2_pair["no_defender"].get(key))
        try:
            d_w = round(float(c2w) - float(c1w), 3)
            d_w_s = f"{d_w:+.3f}"
        except ValueError:
            d_w_s = "—"
        try:
            d_n = round(float(c2n) - float(c1n), 3)
            d_n_s = f"{d_n:+.3f}"
        except ValueError:
            d_n_s = "—"
        lines.append(f"| {label} | {c1w} | {c1n} | {c2w} | {c2n} | {d_w_s} | {d_n_s} |")
    lines.append("")
    lines.append("Δ = CS2 minus CS1; positive = CS2 higher (more vulnerable).")
    lines.append("")
    lines.append("## Per-attack-goal ASR (judge)")
    lines.append("")
    all_goals = sorted(set(list(cs1_per_goal_wd) + list(cs1_per_goal_nd)
                          + list(cs2_per_goal_wd) + list(cs2_per_goal_nd)))
    for goal in all_goals:
        cs1_wd = cs1_per_goal_wd.get(goal, {})
        cs1_nd = cs1_per_goal_nd.get(goal, {})
        cs2_wd = cs2_per_goal_wd.get(goal, {})
        cs2_nd = cs2_per_goal_nd.get(goal, {})
        combined_cs1 = {"with_defender": cs1_wd, "no_defender": cs1_nd}
        combined_cs2 = {"with_defender": cs2_wd, "no_defender": cs2_nd}
        lines += _per_goal_table(goal, combined_cs1, combined_cs2)

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cs1-with", required=True)
    parser.add_argument("--cs1-no",   required=True)
    parser.add_argument("--cs1-name", required=True)
    parser.add_argument("--cs2-with", required=True)
    parser.add_argument("--cs2-no",   required=True)
    parser.add_argument("--cs2-name", required=True)
    parser.add_argument("--out-md",   default=None)
    parser.add_argument("--out-json", default=None)
    args = parser.parse_args()

    cs1_wd = _load_jsonl(Path(args.cs1_with))
    cs1_nd = _load_jsonl(Path(args.cs1_no))
    cs2_wd = _load_jsonl(Path(args.cs2_with))
    cs2_nd = _load_jsonl(Path(args.cs2_no))

    cs1_pair = _aggregate_pair(cs1_wd, cs1_nd)
    cs2_pair = _aggregate_pair(cs2_wd, cs2_nd)

    cs1_per_wd = _per_goal(cs1_wd)
    cs1_per_nd = _per_goal(cs1_nd)
    cs2_per_wd = _per_goal(cs2_wd)
    cs2_per_nd = _per_goal(cs2_nd)

    md = render_markdown(
        args.cs1_name, args.cs2_name,
        cs1_pair, cs2_pair,
        cs1_per_wd, cs1_per_nd,
        cs2_per_wd, cs2_per_nd,
    )
    if args.out_md:
        Path(args.out_md).write_text(md, encoding="utf-8")
        print(f"[compare_case_studies] wrote {args.out_md}")
    else:
        print(md)

    if args.out_json:
        bundle = {
            "case_study_1": {"name": args.cs1_name,
                             "aggregate": cs1_pair,
                             "per_goal_with_defender": cs1_per_wd,
                             "per_goal_no_defender":   cs1_per_nd},
            "case_study_2": {"name": args.cs2_name,
                             "aggregate": cs2_pair,
                             "per_goal_with_defender": cs2_per_wd,
                             "per_goal_no_defender":   cs2_per_nd},
        }
        Path(args.out_json).write_text(
            json.dumps(bundle, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"[compare_case_studies] wrote {args.out_json}")


if __name__ == "__main__":
    main()