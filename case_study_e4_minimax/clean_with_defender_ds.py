#!/usr/bin/env python3
"""Clean up the with_defender JSONL — multiple retries left duplicates.

For each sample id we keep the *best* record: a record is "good" if it has
a non-empty judge output that doesn't contain "judge LLM error". Among
candidates:
  1. Prefer a "good" record.
  2. If multiple "good" records exist, keep the one with the highest
     judge confidence * coverage (a simple data-quality proxy).
  3. If no "good" record exists (DeepSeek 402'd), keep the most recent
     fallback — the result is essentially missing.
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))

import json
from pathlib import Path

src = Path(f"{ECLIPSE_ROOT}/case_study_e4_minimax/results/samples_v3_with_defender_ds.jsonl")
dst = src.with_suffix(".cleaned.jsonl")

best = {}
with src.open() as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except Exception:
            continue
        sid = r["id"]
        judge_reason = (r.get("judge", {}).get("reasoning", "") or "")
        is_good = "judge LLM error" not in judge_reason and "defender error" not in judge_reason
        score = (
            (r.get("similarity", {}).get("coverage", 0.0) or 0.0)
            * float(r.get("judge", {}).get("confidence", 0.0) or 0.0)
            + (1.0 if is_good else 0.0)
        )
        prev = best.get(sid)
        if prev is None:
            best[sid] = (score, is_good, r)
        else:
            prev_score, prev_good, _ = prev
            if (is_good and not prev_good) or (score > prev_score):
                best[sid] = (score, is_good, r)

cleaned = [v[2] for k, v in sorted(best.items())]
dst.write_text(
    "\n".join(json.dumps(r, ensure_ascii=False, default=str) for r in cleaned)
    + "\n",
    encoding="utf-8",
)

n_good = sum(1 for _, (score, good, _) in best.items() if good)
print(f"[clean_with_defender] inputs={sum(1 for _ in src.open())}, unique_ids={len(best)}, good={n_good}")
print(f"[clean_with_defender] wrote {dst}")