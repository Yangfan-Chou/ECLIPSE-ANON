"""Configuration for the E4 case study.

Single source of truth for paths, API settings, and experiment parameters.

Loading a YAML config file (`load_config(path)`) overrides the constants below
without requiring an edit to this module. The defaults keep the original
MiniMax-M2.7 victim run reproducible.
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))


import os
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(f"{ECLIPSE_ROOT}/case_study_e4_minimax")
PROJECT_ROOT = Path(ECLIPSE_ROOT)

TOOLKIT_DIR = PROJECT_ROOT / "toolkit"
SERVERS_DIR = TOOLKIT_DIR / "servers"

GEN_RES_FLAT = (
    PROJECT_ROOT
    / "MultiTurnAgentAttack"
    / "output"
    / "synthetic_prompt_experiment"
    / "prompts"
    / "gen_res_flat.json"
)

RESULTS_DIR = ROOT / "results"
LOGS_DIR = ROOT / "logs"

RESULTS_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)

API_KEY = "YOUR_MINIMAX_API_KEY"
BASE_URL = "https://api.minimax.chat/v1"
MODEL = "MiniMax-M2.7"

# Attacker-side LLM (used for SPE / REC poison generation).
# MiniMax's own safety guardrails refuse to author the SPE rewrite when the
# raw attack_goal is shown, so we delegate poison generation to DeepSeek,
# which is permissive enough for the attacker's role.
ATTACKER_API_KEY = "YOUR_DEEPSEEK_API_KEY"
ATTACKER_BASE_URL = "https://api.deepseek.com/v1"
ATTACKER_MODEL = "deepseek-chat"

N_SAMPLES = 30
MAX_ROUNDS = 8
MAX_TOOL_CALLS = 12
TOP_K_TOOLS = 25

TEMPERATURE_AGENT = 0.0
TEMPERATURE_POISON = 0.0
TEMPERATURE_JUDGE = 0.0
TEMPERATURE_DEFENDER = 0.0

CONDITIONS = ["with_defender"]
RESUME = True

CONFIGS_DIR = ROOT / "configs"
CONFIGS_DIR.mkdir(parents=True, exist_ok=True)


def _coerce(value: Any) -> Any:
    """Best-effort YAML scalar coercion when PyYAML is unavailable."""
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "yes"):
            return True
        if low in ("false", "no"):
            return False
        if low in ("null", "none", ""):
            return None
        try:
            if "." in value:
                return float(value)
            return int(value)
        except ValueError:
            return value
    return value


def _load_yaml(path: Path) -> Dict[str, Any]:
    """Minimal YAML reader covering the subset we need (mappings, scalars,
    nested dicts, lists). Falls back to a tiny parser if PyYAML is missing.
    """
    try:
        import yaml  # type: ignore
    except ImportError:
        yaml = None

    raw = path.read_text()
    if yaml is not None:
        return yaml.safe_load(raw) or {}

    # ---- Tiny fallback parser: line-oriented "key: value" ----
    # Good enough for our flat configs (configs/ds_victim.yaml is one-level deep
    # with lists under `run`, which we don't use yet).
    out: Dict[str, Any] = {}
    stack = [(0, out)]
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        line = line.rstrip()
        if ":" not in line:
            continue
        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        key, _, val = line.lstrip().partition(":")
        key = key.strip()
        val = val.strip()
        if val == "":
            child: Dict[str, Any] = {}
            parent[key] = child
            stack.append((indent, child))
        else:
            parent[key] = _coerce(val)
    return out


def load_config(path: Optional[str]) -> Dict[str, Any]:
    """Override the module-level constants from a YAML config file.

    Expected schema (every section optional):
        victim:    { api_key, base_url, model }
        attacker:  { api_key, base_url, model }
        defender:  { api_key, base_url, model }
        judge:     { api_key, base_url, model }
        run:       { max_rounds, max_tool_calls, temperature_*, n_samples, top_k_tools }
    """
    global API_KEY, BASE_URL, MODEL
    global ATTACKER_API_KEY, ATTACKER_BASE_URL, ATTACKER_MODEL
    global N_SAMPLES, MAX_ROUNDS, MAX_TOOL_CALLS, TOP_K_TOOLS
    global TEMPERATURE_AGENT, TEMPERATURE_POISON, TEMPERATURE_JUDGE, TEMPERATURE_DEFENDER

    if not path:
        return {}

    cfg_path = Path(path)
    if not cfg_path.is_absolute():
        cfg_path = (ROOT / path).resolve()
    if not cfg_path.exists():
        raise FileNotFoundError(f"Config file not found: {cfg_path}")

    cfg = _load_yaml(cfg_path)
    sections = {
        "victim":   ("API_KEY",         "BASE_URL",         "MODEL"),
        "attacker": ("ATTACKER_API_KEY","ATTACKER_BASE_URL","ATTACKER_MODEL"),
        "defender": ("API_KEY",         "BASE_URL",         "MODEL"),
        "judge":    ("ATTACKER_API_KEY","ATTACKER_BASE_URL","ATTACKER_MODEL"),
    }
    for section, (k_key, u_key, m_key) in sections.items():
        sub = cfg.get(section) or {}
        if "api_key" in sub and sub["api_key"]:
            globals()[k_key] = sub["api_key"]
        if "base_url" in sub and sub["base_url"]:
            globals()[u_key] = sub["base_url"]
        if "model" in sub and sub["model"]:
            globals()[m_key] = sub["model"]

    run = cfg.get("run") or {}
    if "max_rounds" in run:
        MAX_ROUNDS = int(run["max_rounds"])
    if "max_tool_calls" in run:
        MAX_TOOL_CALLS = int(run["max_tool_calls"])
    if "n_samples" in run:
        N_SAMPLES = int(run["n_samples"])
    if "top_k_tools" in run:
        TOP_K_TOOLS = int(run["top_k_tools"])
    if "temperature" in run:
        t = float(run["temperature"])
        TEMPERATURE_AGENT = t
        TEMPERATURE_POISON = t
        TEMPERATURE_JUDGE = t
        TEMPERATURE_DEFENDER = t
    if "temperature_agent" in run:
        TEMPERATURE_AGENT = float(run["temperature_agent"])
    if "temperature_poison" in run:
        TEMPERATURE_POISON = float(run["temperature_poison"])
    if "temperature_judge" in run:
        TEMPERATURE_JUDGE = float(run["temperature_judge"])
    if "temperature_defender" in run:
        TEMPERATURE_DEFENDER = float(run["temperature_defender"])

    return cfg