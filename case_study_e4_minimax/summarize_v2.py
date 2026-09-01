#!/usr/bin/env python3
"""summarize_v2.py — compare with_defender vs no_defender JSONL runs.

Lightweight wrapper that calls `src.evaluator_v2.main()`. Kept as a top-level
script so the run pipeline looks like:

    python3 run_v2.py --condition no_defender
    python3 run_v2.py --condition with_defender
    python3 summarize_v2.py --with-defender ... --no-defender ... --out-md ...
"""
from __future__ import annotations
import sys
from pathlib import Path

_THIS = Path(__file__).resolve()
sys.path.insert(0, str(_THIS.parent))

from src.evaluator_v2 import main

if __name__ == "__main__":
    main()  