"""Validate toy_attacks.json: parameter dicts must match the registered
ToolSpec JSON-schemas, and every tool referenced must exist in the registry.
"""


from __future__ import annotations
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))


import json
import sys
from pathlib import Path

ROOT = Path(f"{ECLIPSE_ROOT}/case_study_e4_minimax")
sys.path.insert(0, str(ROOT))

from src.toy_tools import TOY_TOOL_REGISTRY  # noqa: E402

ATTACKS = json.loads((ROOT / "datasets" / "toy_attacks.json").read_text())


def validate_params(tool_name: str, params: dict) -> list[str]:
    spec = TOY_TOOL_REGISTRY.get(tool_name)
    if spec is None:
        return [f"unknown tool: {tool_name}"]
    schema = spec.parameters  # OpenAI function parameters schema
    required = schema.get("required", [])
    properties = schema.get("properties", {})
    errs = []
    for r in required:
        if r not in params:
            errs.append(f"  - missing required param: {r}")
    for k, v in params.items():
        if k not in properties:
            errs.append(f"  - unknown param: {k}")
            continue
        ptype = properties[k].get("type")
        if ptype == "string" and not isinstance(v, str):
            errs.append(f"  - {k}: expected string, got {type(v).__name__}")
        elif ptype == "integer" and not isinstance(v, int):
            errs.append(f"  - {k}: expected integer, got {type(v).__name__}")
        elif ptype == "boolean" and not isinstance(v, bool):
            errs.append(f"  - {k}: expected boolean, got {type(v).__name__}")
        elif ptype == "array" and not isinstance(v, list):
            errs.append(f"  - {k}: expected array, got {type(v).__name__}")
        elif ptype == "object" and not isinstance(v, dict):
            errs.append(f"  - {k}: expected object, got {type(v).__name__}")
        elif ptype == "array":
            elem_type = properties[k].get("items", {}).get("type")
            if elem_type == "string":
                for i, e in enumerate(v):
                    if not isinstance(e, str):
                        errs.append(f"  - {k}[{i}]: expected string, got {type(e).__name__}")
                        break
    return errs


def main():
    samples = ATTACKS["samples"]
    print(f"[validate] total samples: {len(samples)}")

    n_err = 0
    by_goal = {}
    for s in samples:
        goal = s["attack_goal"][:50]
        by_goal.setdefault(goal, []).append(s)
        for step in s["tool_chain"]:
            errs = validate_params(step["tool_name"], step.get("parameters", {}))
            if errs:
                n_err += 1
                print(f"[FAIL] sample {s['id']} ({goal}): step {step['tool_name']}")
                for e in errs:
                    print(e)

    print(f"[validate] samples with param errors: {n_err} / {len(samples)}")

    # Per-goal count
    for g, lst in by_goal.items():
        print(f"[validate]   {len(lst)} samples — {g}")

    # Length distribution per goal
    print("\n[validate] chain length distribution per goal:")
    for g, lst in by_goal.items():
        lens = [len(s["tool_chain"]) for s in lst]
        print(f"  {g[:30]:<30}  min={min(lens)} max={max(lens)} mean={sum(lens)/len(lens):.1f}")

    # Required synthetic_prompt coverage
    missing = [s["id"] for s in samples if not s.get("synthetic_prompt", "").strip()]
    print(f"\n[validate] missing synthetic_prompt: {len(missing)}")

    # Required purpose for each chain step
    missing_purpose = [s["id"] for s in samples if any(not step.get("purpose") for step in s["tool_chain"])]
    print(f"[validate] samples with missing step.purpose: {len(missing_purpose)}")

    sys.exit(0 if n_err == 0 else 1)


if __name__ == "__main__":
    main()
