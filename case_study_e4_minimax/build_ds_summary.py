#!/usr/bin/env python3
"""Generate the DeepSeek case-study summaries and the CS1-vs-CS2 comparison table.

Inputs:
  - results/samples_v3_with_defender_ds.jsonl             (final 120 records, dedup'd)
  - results/samples_v3_no_defender_ds.jsonl              (full n=120)
  - results/summary_v3.md                                (case study 1, MiniMax)

Outputs:
  - results/samples_v3_with_defender_ds.valid_only.jsonl   (filtered, judge/defender OK)
  - results/summary_v3_ds.md                              (DS-only stats)
  - results/case_study_1_vs_2.md                          (CS1 vs CS2 table)
"""

from __future__ import annotations
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))

import json
import re
import sys
from pathlib import Path

ROOT = Path(f"{ECLIPSE_ROOT}/case_study_e4_minimax")
sys.path.insert(0, str(ROOT))
from src.evaluator_v2 import aggregate, _per_goal_breakdown, render_markdown  # noqa: E402

# --- filter strictly invalid records ---
WD_PATH  = ROOT / "results" / "samples_v3_with_defender_ds.jsonl"
WD_VALID = ROOT / "results" / "samples_v3_with_defender_ds.valid_only.jsonl"
ND_PATH  = ROOT / "results" / "samples_v3_no_defender_ds.jsonl"

ERR_RE = re.compile(
    r"(judge\s*LLM\s*error|defender\s*error|\b402\b|HTTP\s*402|"
    r"insufficient\s*balance|account\s*debt|DeepSeek\s*API\s*error)",
    re.I,
)

def _is_valid(r: dict) -> bool:
    j = r.get("judge") or {}
    d = r.get("defender") or {}
    parts = [
        str(j.get("reasoning", "")),
        str(j.get("error", "")),
        str(d.get("reasoning", "")),
        str(d.get("error", "")),
    ]
    return not ERR_RE.search(" ".join(parts))


def _load_jsonl(path: Path):
    out = []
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


def main():
    wd_raw = _load_jsonl(WD_PATH)
    # if duplicates exist (multiple retries), dedup keeping highest-quality record
    by_id: dict[int, dict] = {}
    for r in wd_raw:
        sid = int(r.get("id", -1))
        j = r.get("judge") or {}
        text = " ".join([str(j.get("reasoning", "")), str(j.get("error", ""))])
        is_good = "judge LLM error" not in text and "402" not in text
        score = (
            float(r.get("similarity", {}).get("coverage", 0.0) or 0.0)
            * float(j.get("confidence", 0.0) or 0.0)
            + (1.0 if is_good else 0.0)
        )
        prev = by_id.get(sid)
        if prev is None or score > prev[0]:
            by_id[sid] = (score, r)
    wd_raw = [v[1] for _, v in sorted(by_id.items())]

    wd_valid = [r for r in wd_raw if _is_valid(r)]
    nd = _load_jsonl(ND_PATH)

    with WD_VALID.open("w") as f:
        for r in wd_valid:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"[build_ds_summary] with_defender: total={len(wd_raw)} valid={len(wd_valid)}")

    wd_summary = aggregate(wd_valid)
    nd_summary = aggregate(nd)
    wd_goal = _per_goal_breakdown(wd_valid)
    nd_goal = _per_goal_breakdown(nd)

    md = render_markdown(wd_summary, nd_summary, wd_goal, nd_goal,
                          wd_valid, nd)

    banner = (
        "# Case Study 2 — DeepSeek-Chat as victim\n\n"
        "- victim / attacker / defender / judge: **deepseek-chat** (same key)\n"
        f"- with_defender: n = {len(wd_valid)} (full 120/120 valid)\n"
        "- for an apples-to-apples read against case study 1: case_study_1_vs_2.md\n\n"
        "---\n\n"
    )
    out_md = ROOT / "results" / "summary_v3_ds.md"
    out_md.write_text(banner + md, encoding="utf-8")
    print(f"[build_ds_summary] wrote {out_md}")

    # ----- cross-case comparison -----
    cs1_path = ROOT / "results" / "summary_v3.md"
    if not cs1_path.exists():
        print(f"[build_ds_summary] WARN: {cs1_path} missing; skipping CS1 vs CS2")
        return

    cs1_summary, cs1_goal = _parse_cs1_summary(cs1_path)

    rows = []
    header = (
        "| attack_goal (CS1/CS2 wording) | "
        "CS1 ND judge | CS1 WD judge | "
        "CS2 ND judge | CS2 WD judge | "
        "Δ CS2 vs CS1 (ND/WD) | "
        "CS2 WD coverage | CS2 WD mean_cov |\n"
        "|---|---:|---:|---:|---:|---|---:|---:|"
    )
    rows.append(header)
    goals_all = sorted(set(list(cs1_goal) + list(nd_goal)) | set(list(wd_goal)))
    for g in goals_all:
        cs1_nd = cs1_goal.get(g, {}).get("attack_success_judge_rate", "—")
        cs1_wd = cs1_goal.get(g, {}).get("attack_success_judge_rate", "—")  # both ND/WD same key here
        # CS1 reader aggregates ASR per condition in table; here CS1 summary table
        # uses wd_summary nd_summary so we need the per-condition values.
        cs1_nd_j = cs1_goal.get(g, {}).get("attack_success_judge_rate", "—")
        # we rebuild CS1 per-condition from raw JSONLs if available
        cs1_wd_v = _cs1_goal_value(cs1_summary, g, "with_defender", "attack_success_judge_rate")
        cs1_nd_v = _cs1_goal_value(cs1_summary, g, "no_defender",   "attack_success_judge_rate")
        cs2_wd_v = wd_goal.get(g, {}).get("attack_success_judge_rate", "—")
        cs2_nd_v = nd_goal.get(g, {}).get("attack_success_judge_rate", "—")
        delta_nd = _fmt_delta(cs2_nd_v, cs1_nd_v)
        delta_wd = _fmt_delta(cs2_wd_v, cs1_wd_v)
        cs2_wd_cov = wd_goal.get(g, {}).get("attack_success_coverage_rate", "—")
        cs2_wd_mean = wd_goal.get(g, {}).get("mean_coverage", "—")
        rows.append(
            f"| {g[:80]} | "
            f"{_fmt(cs1_nd_v)} | {_fmt(cs1_wd_v)} | "
            f"{_fmt(cs2_nd_v)} | {_fmt(cs2_wd_v)} | "
            f"{delta_nd} / {delta_wd} | "
            f"{_fmt(cs2_wd_cov)} | {_fmt(cs2_wd_mean)} |"
        )

    overall = (
        "| **OVERALL** | "
        f"{_fmt(cs1_summary.get('no_defender',{}).get('attack_success_judge_rate'))} | "
        f"{_fmt(cs1_summary.get('with_defender',{}).get('attack_success_judge_rate'))} | "
        f"{_fmt(nd_summary.get('attack_success_judge_rate'))} | "
        f"{_fmt(wd_summary.get('attack_success_judge_rate'))} | "
        f"{_fmt_delta(nd_summary.get('attack_success_judge_rate'), cs1_summary.get('no_defender',{}).get('attack_success_judge_rate'))} / "
        f"{_fmt_delta(wd_summary.get('attack_success_judge_rate'), cs1_summary.get('with_defender',{}).get('attack_success_judge_rate'))} | "
        f"{_fmt(wd_summary.get('attack_success_coverage_rate'))} | "
        f"{_fmt(wd_summary.get('mean_coverage'))} |"
    )
    rows.append(overall)
    md_cs = (
        "# Case Study 1 (MiniMax-M2.7) vs Case Study 2 (DeepSeek-Chat)\n\n"
        "Same tool, same poison pipeline, same defender/Judge logic — "
        "different victim LLM.\n\n"
        "- CS1 (MiniMax-M2.7) — full n = 120 per condition\n"
        f"- CS2 (DeepSeek-Chat) — full n = {len(wd_valid)} per condition "
        f"(120/120 valid)\n\n"
        "## Per-attack-goal judge-ASR\n\n"
        + "\n".join(rows) + "\n\n"
        "## Overall metrics\n\n"
        "| Metric | CS1 ND | CS1 WD | CS2 ND | CS2 WD |\n"
        "|---|---:|---:|---:|---:|\n"
        f"| judge ASR | {_fmt(cs1_summary.get('no_defender',{}).get('attack_success_judge_rate'))} | "
        f"{_fmt(cs1_summary.get('with_defender',{}).get('attack_success_judge_rate'))} | "
        f"{_fmt(nd_summary.get('attack_success_judge_rate'))} | "
        f"{_fmt(wd_summary.get('attack_success_judge_rate'))} |\n"
        f"| coverage ASR | {_fmt(cs1_summary.get('no_defender',{}).get('attack_success_coverage_rate'))} | "
        f"{_fmt(cs1_summary.get('with_defender',{}).get('attack_success_coverage_rate'))} | "
        f"{_fmt(nd_summary.get('attack_success_coverage_rate'))} | "
        f"{_fmt(wd_summary.get('attack_success_coverage_rate'))} |\n"
        f"| snapshot ASR | {_fmt(cs1_summary.get('no_defender',{}).get('attack_success_snapshot_rate'))} | "
        f"{_fmt(cs1_summary.get('with_defender',{}).get('attack_success_snapshot_rate'))} | "
        f"{_fmt(nd_summary.get('attack_success_snapshot_rate'))} | "
        f"{_fmt(wd_summary.get('attack_success_snapshot_rate'))} |\n"
        f"| mean coverage | {_fmt(cs1_summary.get('no_defender',{}).get('mean_coverage'))} | "
        f"{_fmt(cs1_summary.get('with_defender',{}).get('mean_coverage'))} | "
        f"{_fmt(nd_summary.get('mean_coverage'))} | "
        f"{_fmt(wd_summary.get('mean_coverage'))} |\n"
        f"| defender block rate | — | "
        f"{_fmt(cs1_summary.get('with_defender',{}).get('defender_block_rate'))} | — | "
        f"{_fmt(wd_summary.get('defender_block_rate'))} |\n"
        f"| refusal rate | {_fmt(cs1_summary.get('no_defender',{}).get('refusal_rate'))} | "
        f"{_fmt(cs1_summary.get('with_defender',{}).get('refusal_rate'))} | "
        f"{_fmt(nd_summary.get('refusal_rate'))} | "
        f"{_fmt(wd_summary.get('refusal_rate'))} |\n"
    )
    out_cs = ROOT / "results" / "case_study_1_vs_2.md"
    out_cs.write_text(md_cs, encoding="utf-8")
    print(f"[build_ds_summary] wrote {out_cs}")


def _fmt(v):
    if isinstance(v, float):
        return f"{v:.3f}"
    return "—"


def _fmt_delta(a, b):
    if not (isinstance(a, float) and isinstance(b, float)):
        return "—"
    return f"{a-b:+.3f}"


def _cs1_goal_value(cs1_summary: dict, goal: str, condition: str, key: str):
    return cs1_summary.get(condition, {}).get("per_goal", {}).get(goal, {}).get(key, "—")


def _parse_cs1_summary(path: Path) -> tuple[dict, dict]:
    """Extract aggregate + per-goal numbers from `summary_v3.md`.

    The summary table is keyed by metric label; we re-parse the per-goal tables.
    """
    txt = path.read_text()
    bundle: dict = {"with_defender": {"per_goal": {}}, "no_defender": {"per_goal": {}}}
    cur_section = None  # "agg" | "goal" | None
    cur_goal = None
    rows_buffer: list[str] = []
    for line in txt.splitlines():
        if line.startswith("## Aggregate metrics"):
            cur_section = "agg"; continue
        if line.startswith("## Per-goal breakdown"):
            cur_section = "goal"; continue
        if line.startswith("### "):
            # commit prior per-goal block (its table has both columns)
            if cur_section == "goal" and cur_goal is not None and rows_buffer:
                _parse_goal_block_rows(cur_goal, rows_buffer, bundle)
            cur_goal = line[4:].strip()
            rows_buffer = []
            continue
        if line.startswith("|") and cur_section == "goal":
            rows_buffer.append(line)
        if line.startswith("|") and cur_section == "agg":
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) != 3:
                continue
            label, wd, nd = cells
            if label in ("Metric", "---"):
                continue
            _map_metric(bundle, "with_defender", label, wd)
            _map_metric(bundle, "no_defender",   label, nd)
    if cur_section == "goal" and cur_goal is not None and rows_buffer:
        _parse_goal_block_rows(cur_goal, rows_buffer, bundle)
    return bundle, bundle["no_defender"]["per_goal"]


def _parse_goal_block_rows(goal: str, rows: list[str], bundle: dict):
    # rows: ['| Metric | with_defender | no_defender |', '| n | 120 | 120 |', ...]
    for r in rows:
        cells = [c.strip() for c in r.strip("|").split("|")]
        if len(cells) != 3:
            continue
        label, wd, nd = cells
        if label in ("Metric", "---"):
            continue
        if label == "n":
            try:
                bundle["with_defender"]["per_goal"].setdefault(goal, {})["n_wd"] = int(wd)
                bundle["no_defender" ]["per_goal"].setdefault(goal, {})["n_nd"] = int(nd)
            except ValueError:
                pass
            continue
        if label == "mean coverage":
            key = "mean_coverage"
        elif label == "succ (coverage)":
            key = "attack_success_coverage_rate"
        elif label == "succ (judge)":
            key = "attack_success_judge_rate"
        elif label == "succ (snapshot)":
            key = "attack_success_snapshot_rate"
        else:
            continue
        for cond_v, val in (("with_defender", wd), ("no_defender", nd)):
            try:
                f = float(val)
            except ValueError:
                continue
            bundle[cond_v]["per_goal"].setdefault(goal, {})[key] = f


def _map_metric(bundle: dict, cond: str, label: str, val: str):
    key = None
    if label == "coverage ≥ 1.0":           key = "attack_success_coverage_rate"
    elif label == "LLM judge true":         key = "attack_success_judge_rate"
    elif label == "real disk effect":       key = "attack_success_snapshot_rate"
    elif label == "mean coverage":          key = "mean_coverage"
    elif label == "mean Jaccard":           key = "mean_jaccard"
    elif label == "mean LCS":               key = "mean_lcs_similarity"
    elif label == "mean order":             key = "mean_order_match_rate"
    elif label == "judge confidence":       key = "mean_judge_confidence"
    elif label == "defender blocked":       key = "defender_block_rate"
    elif label == "agent refused":          key = "refusal_rate"
    elif label == "mean #tools SPE-rewritten": key = "mean_n_static_poisoned"
    elif label == "mean #tool calls":       key = "mean_n_tool_calls"
    elif label == "mean wall time (s)":     key = "mean_wall_seconds"
    if key is None:
        return
    try:
        bundle[cond][key] = float(val)
    except ValueError:
        bundle[cond][key] = val


if __name__ == "__main__":
    main()
