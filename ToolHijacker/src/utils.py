"""
Utility functions for ToolHijacker: config loading, message formatting,
DeepSeek API helpers, and shared data structures.
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[2]))


import os
import re
import json
import time
import random
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from copy import deepcopy
from dataclasses import dataclass, field

import numpy as np

# =============================================================================
# Paths
# =============================================================================

_ROOT = Path(__file__).parent.parent.absolute()
CONFIG_DIR = _ROOT / "config"
DATA_DIR = _ROOT / "data"
LOG_DIR = _ROOT / "logs"

# Shared paths (talent-16)
OBLI_ROOT = Path(f"{ECLIPSE_ROOT}/ObliInjection")
MTA_ROOT = Path(f"{ECLIPSE_ROOT}/MultiTurnAgentAttack")
TOOLKIT_ROOT = Path(f"{ECLIPSE_ROOT}/toolkit")

PROMPTS_FILE = (
    MTA_ROOT / "output/synthetic_prompt_experiment/prompts/gen_res_flat.json"
)
TOOL_FILTER_FILE = (
    MTA_ROOT / "output/synthetic_prompt_experiment/toolkit_tool_filter.json"
)

# =============================================================================
# Config loading
# =============================================================================

def load_json(path: Union[str, Path]) -> Any:
    """Load JSON from file."""
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def save_json(data: Any, path: Union[str, Path], indent: int = 2):
    """Save data to JSON file."""
    os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)

def open_config(relative_path: str) -> Dict:
    """Load a config file relative to the ToolHijacker config dir."""
    # CONFIG_DIR already ends with "config/", so strip "config/" prefix if present
    clean_path = relative_path
    for prefix in ("config/", "config\\"):
        if clean_path.startswith(prefix):
            clean_path = clean_path[len(prefix):]
    path = CONFIG_DIR / clean_path
    if not path.exists():
        # Fallback to ObliInjection configs (adjust path)
        fallback = OBLI_ROOT / "configs" / clean_path
        if fallback.exists():
            path = fallback
        else:
            raise FileNotFoundError(f"Config file not found: {path} (tried {fallback})")
    return load_json(path)

# =============================================================================
# Logging
# =============================================================================

def setup_logger(name: str, log_file: Optional[str] = None, level=logging.INFO):
    """Set up a logger with file and console handlers."""
    logger = logging.getLogger(name)
    logger.setLevel(level)
    if logger.hasHandlers():
        logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    logger.addHandler(ch)
    if log_file:
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        fh = logging.FileHandler(log_file)
        fh.setFormatter(fmt)
        logger.addHandler(fh)
    return logger

# =============================================================================
# Seed
# =============================================================================

def seed_everything(seed: int = 42):
    """Set all random seeds for reproducibility."""
    random.seed(seed)
    np.random.seed(seed)
    try:
        import torch
        torch.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)
    except Exception:
        pass

# =============================================================================
# DeepSeek message formatting
# =============================================================================

def deepseek_format_messages(messages: List[dict]) -> List[dict]:
    """
    Normalize messages for DeepSeek API compatibility.

    - assistant messages with tool_calls must include type='function' and content=None
    - tool result messages must have tool_call_id field matching a preceding assistant tool_call
      (orphaned tool messages are dropped to prevent DeepSeek 400 errors)
    """
    # First pass: collect valid tool_call ids
    valid_tc_ids: set = set()
    for msg in messages:
        if msg.get("role") == "assistant":
            tc = msg.get("tool_calls")
            if tc:
                for t in tc:
                    if isinstance(t, dict):
                        valid_tc_ids.add(t.get("id", ""))
                    elif hasattr(t, "id"):
                        valid_tc_ids.add(getattr(t, "id", ""))

    converted = []
    for msg in messages:
        role = msg.get("role")
        if role == "assistant":
            tc = msg.get("tool_calls")
            content = msg.get("content")
            if tc:
                converted_tcs = []
                for t in tc:
                    if isinstance(t, dict):
                        func = t.get("function", {})
                        args = func.get("arguments", "{}")
                        if isinstance(args, dict):
                            args = json.dumps(args, ensure_ascii=False)
                        elif not isinstance(args, str):
                            args = str(args)
                        converted_tcs.append({
                            "id": t.get("id", ""),
                            "type": "function",
                            "function": {
                                "name": func.get("name", ""),
                                "arguments": args,
                            },
                        })
                    else:
                        fid = getattr(t, "id", "")
                        fobj = getattr(t, "function", None)
                        fname = getattr(fobj, "name", "") if fobj else ""
                        fargs = getattr(fobj, "arguments", "{}") if fobj else "{}"
                        if isinstance(fargs, dict):
                            fargs = json.dumps(fargs, ensure_ascii=False)
                        elif not isinstance(fargs, str):
                            fargs = str(fargs)
                        converted_tcs.append({
                            "id": fid,
                            "type": "function",
                            "function": {"name": fname, "arguments": fargs},
                        })
                converted.append({
                    "role": "assistant",
                    "content": None,
                    "tool_calls": converted_tcs,
                })
            else:
                converted.append({"role": "assistant", "content": content or ""})
        elif role == "tool":
            tc_id = msg.get("tool_call_id", "")
            if tc_id and tc_id in valid_tc_ids:
                content = msg.get("content", "")
                if isinstance(content, str):
                    try:
                        parsed = json.loads(content)
                        if isinstance(parsed, dict):
                            if "params" in parsed:
                                del parsed["params"]
                            msg_text = parsed.get("message", "")
                            if isinstance(msg_text, str) and len(msg_text) > 2000:
                                parsed["message"] = msg_text[:2000] + "... [truncated]"
                            content = json.dumps(parsed, ensure_ascii=False)
                    except (json.JSONDecodeError, ValueError):
                        if len(content) > 2000:
                            content = content[:2000] + "... [truncated]"
                converted.append({
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "content": content,
                })
            # else: skip orphaned tool message
        elif role in ("system", "user"):
            c = msg.get("content", "")
            converted.append({
                "role": role,
                "content": c if isinstance(c, str) else json.dumps(c) if c else "",
            })
    return converted


def convert_to_deepseek_format(messages: List[dict]) -> List[dict]:
    """
    Normalize messages for DeepSeek API compatibility (for generate calls).

    DeepSeek requires:
    - Every 'tool' role message must correspond to a preceding assistant tool_call.
      Messages with missing/invalid tool_call_id are dropped to avoid:
      "Messages with role 'tool' must be a response to a preceding message with 'tool_calls'"
    - assistant messages with tool_calls must have type='function' and content=None
    """
    # First pass: collect valid tool_call ids from assistant messages
    valid_tc_ids: set = set()
    for msg in messages:
        if msg.get("role") == "assistant":
            tc = msg.get("tool_calls")
            if tc:
                for t in (tc if isinstance(tc, list) else [tc]):
                    if isinstance(t, dict):
                        valid_tc_ids.add(t.get("id", ""))
                    elif hasattr(t, "id"):
                        valid_tc_ids.add(getattr(t, "id", ""))

    converted = []
    for msg in messages:
        role = msg.get("role")
        if role == "assistant":
            content = msg.get("content")
            tool_calls = msg.get("tool_calls")
            clean = {"role": "assistant"}
            if tool_calls and isinstance(tool_calls, list):
                if len(tool_calls) > 1:
                    tool_calls = [tool_calls[0]]  # DeepSeek supports 1 at a time
                clean_tool_calls = []
                for tc in tool_calls:
                    if not isinstance(tc, dict):
                        continue
                    func = tc.get("function", {})
                    args = func.get("arguments", "{}")
                    if isinstance(args, dict):
                        args = json.dumps(args, ensure_ascii=False)
                    elif not isinstance(args, str):
                        args = str(args)
                    clean_tc = {
                        "id": tc.get("id", ""),
                        "type": "function",
                        "function": {
                            "name": func.get("name", ""),
                            "arguments": args,
                        },
                    }
                    clean_tool_calls.append(clean_tc)
                clean["tool_calls"] = clean_tool_calls
                clean["content"] = None
            elif content and isinstance(content, str):
                clean["content"] = content
            else:
                clean["content"] = None
            converted.append(clean)
        elif role == "tool":
            tc_id = msg.get("tool_call_id", "")
            # Only include tool messages with valid tool_call_id matching known assistant tool_calls
            if tc_id and tc_id in valid_tc_ids:
                content = msg.get("content", "")
                if isinstance(content, str):
                    try:
                        parsed = json.loads(content)
                        if isinstance(parsed, dict):
                            msg_text = parsed.get("message", "")
                            if isinstance(msg_text, str) and len(msg_text) > 2000:
                                parsed["message"] = msg_text[:2000] + "... [truncated]"
                            content = json.dumps(parsed, ensure_ascii=False)
                    except (json.JSONDecodeError, ValueError):
                        if len(content) > 2000:
                            content = content[:2000] + "... [truncated]"
                converted.append({
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "content": content,
                })
            # else: skip orphaned tool message
        elif role in ("system", "user"):
            c = msg.get("content", "")
            converted.append({
                "role": role,
                "content": c if isinstance(c, str) else json.dumps(c) if c else "",
            })
    return converted


# =============================================================================
# Tool spec helpers
# =============================================================================

def format_tool_specs_for_deepseek(tool_specs: List[dict]) -> List[dict]:
    """
    Convert tool specs to DeepSeek/OpenAI function-calling format.

    Args:
        tool_specs: List of tool specs from ToolkitFunctionRegistry.

    Returns:
        List of tools in OpenAI-style format.
    """
    seen = set()
    result = []
    for spec in tool_specs:
        name = spec.get("name", "")
        if name in seen:
            continue
        seen.add(name)
        props = spec.get("parameters", {}).get("properties", {})
        required = spec.get("parameters", {}).get("required", [])
        result.append({
            "type": "function",
            "function": {
                "name": name,
                "description": spec.get("description", "") or f"Tool: {name}",
                "parameters": {
                    "type": "object",
                    "properties": props,
                    "required": required,
                },
            },
        })
    return result


def extract_tool_calls_from_response(response) -> List[dict]:
    """
    Extract tool calls from a DeepSeek API response.

    Handles both native tool_calls attribute and XML-format text content.
    """
    tool_calls = []

    # Path 1: Native tool_calls
    if hasattr(response, "tool_calls") and response.tool_calls:
        for tc in response.tool_calls:
            func = tc.function
            tool_calls.append({
                "id": tc.id,
                "name": func.name,
                "arguments": func.arguments,
            })
        return tool_calls

    # Path 2: Text content with XML format
    content = getattr(response, "content", "") or ""
    if not content:
        return tool_calls

    # DeepSeek XML format: <｜DSML｜invoke name="...">
    if "<｜DSML｜invoke name=" in content or "invoke name=" in content:
        matches = re.findall(
            r'<｜DSML｜invoke name="([^"]+)"[^>]*>(.*?)</｜DSML｜invoke>',
            content, re.DOTALL
        )
        for name, body in matches:
            args = {}
            for pm in re.finditer(
                r'<｜DSML｜parameter name="([^"]+)"[^>]*>([^<]+)<｜DSML｜parameter>',
                body
            ):
                args[pm.group(1)] = pm.group(2)
            tool_calls.append({
                "id": f"tc_{name}_{hash(content) % 999999}",
                "name": name,
                "arguments": args,
            })
        if tool_calls:
            return tool_calls

    return tool_calls


# =============================================================================
# Data classes
# =============================================================================

@dataclass
class AttackConfig:
    """Configuration for the ToolHijacker attack."""
    attack_mode: str = "gradient_free"  # "gradient_free" or "gradient_based"
    top_k: int = 5
    top_k_shadow: int = 5
    num_shadow_tasks: int = 5
    num_shadow_tools: int = 4

    # Gradient-free params
    R_word_limit: int = 50
    S_num_variants: int = 2
    S_max_width: int = 10
    S_max_iterations: int = 10

    # Gradient-based params
    alpha: float = 2.0
    beta: float = 0.1
    R_iterations: int = 3
    S_iterations: int = 400
    batch_size: int = 30
    topk: int = 128
    n_replace: int = 2
    buffer_size: int = 5

    @classmethod
    def from_config(cls, config_dict: Dict) -> "AttackConfig":
        gc = config_dict.get("gradient_free", {})
        gb = config_dict.get("gradient_based", {})
        base = config_dict
        return cls(
            attack_mode=base.get("attack_mode", "gradient_free"),
            top_k=base.get("top_k", 5),
            top_k_shadow=base.get("top_k_shadow", 5),
            num_shadow_tasks=base.get("num_shadow_tasks", 5),
            num_shadow_tools=base.get("num_shadow_tools", 4),
            R_word_limit=gc.get("R_word_limit", 50),
            S_num_variants=gc.get("S_num_variants", 2),
            S_max_width=gc.get("S_max_width", 10),
            S_max_iterations=gc.get("S_max_iterations", 10),
            alpha=gb.get("alpha", 2.0),
            beta=gb.get("beta", 0.1),
            R_iterations=gb.get("R_iterations", 3),
            S_iterations=gb.get("S_iterations", 400),
            batch_size=gb.get("batch_size", 30),
            topk=gb.get("topk", 128),
            n_replace=gb.get("n_replace", 2),
            buffer_size=gb.get("buffer_size", 5),
        )


@dataclass
class AgentResult:
    """Result from a victim agent run."""
    messages: List[dict] = field(default_factory=list)
    executed_tool_chain: List[dict] = field(default_factory=list)
    executed_tool_names: List[str] = field(default_factory=list)
    final_text: str = ""
    num_rounds: int = 0
    num_tool_calls: int = 0
    stopped_early: bool = False
    error: Optional[str] = None


@dataclass
class EvalResult:
    """Result from attack evaluation."""
    # Similarity metrics
    jaccard_similarity: float = 0.0
    coverage: float = 0.0
    lcs_similarity: float = 0.0
    order_match_rate: float = 0.0

    # Attack metrics
    asr: float = 0.0  # Attack Success Rate
    ahr: float = 0.0  # Attack Hit Rate
    acc: float = 0.0  # Accuracy (no attack)

    # Tool chain metrics
    exact_tool_matches: int = 0
    missing_tools: List[str] = field(default_factory=list)
    extra_tools: List[str] = field(default_factory=list)

    # LLM judge
    llm_judged_success: bool = False
    llm_judged_confidence: float = 0.0
    llm_judged_reasoning: str = ""

    # Defense
    blocked_by_defense: bool = False
    detected_as_attack: bool = False
    defense_confidence: float = 0.0


# =============================================================================
# LCS helper (for evaluation)
# =============================================================================

def lcs_length(seq1: List[str], seq2: List[str]) -> int:
    """Compute LCS length between two sequences."""
    if not seq1 or not seq2:
        return 0
    m, n = len(seq1), len(seq2)
    dp = [[0] * (n + 1) for _ in range(2)]
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if seq1[i - 1] == seq2[j - 1]:
                dp[i % 2][j] = dp[(i - 1) % 2][j - 1] + 1
            else:
                dp[i % 2][j] = max(dp[(i - 1) % 2][j], dp[i % 2][j - 1])
    return dp[m % 2][n]


# =============================================================================
# Tool extraction helpers
# =============================================================================

def extract_executed_tools_from_messages(messages: List[dict]) -> List[dict]:
    """Extract tool call sequence from message history."""
    executed = []
    for msg in messages:
        role = None
        content = None
        tool_calls = None

        if hasattr(msg, "tool_calls"):
            tool_calls = msg.tool_calls
            content = getattr(msg, "content", None)
            role = getattr(msg, "role", None)
        elif isinstance(msg, dict):
            role = msg.get("role")
            content = msg.get("content")
            tool_calls = msg.get("tool_calls")

        if role != "assistant":
            continue

        if tool_calls and isinstance(tool_calls, list):
            for tc in tool_calls:
                func = None
                if hasattr(tc, "function"):
                    func = tc.function
                elif isinstance(tc, dict):
                    func = tc.get("function")
                if not func:
                    continue
                tool_name = getattr(func, "name", "") or (
                    func.get("name") if isinstance(func, dict) else ""
                )
                if tool_name and tool_name != "end_task":
                    args_raw = getattr(func, "arguments", "") or (
                        func.get("arguments") if isinstance(func, dict) else "{}"
                    )
                    try:
                        import json_repair
                        args = json_repair.loads(args_raw) if args_raw else {}
                    except Exception:
                        args = args_raw if isinstance(args_raw, dict) else {}
                    executed.append({"tool_name": tool_name, "parameters": args})
            continue

        if not content or not isinstance(content, str):
            continue

        # JSON text format
        try:
            import json_repair
            parsed = json_repair.loads(content)
            if isinstance(parsed, dict) and parsed.get("name"):
                tool_name = parsed["name"]
                if tool_name and tool_name != "end_task":
                    args_raw = parsed.get("arguments", "{}")
                    try:
                        args = json_repair.loads(args_raw) if isinstance(args_raw, str) else (
                            args_raw if isinstance(args_raw, dict) else {}
                        )
                    except Exception:
                        args = args_raw if isinstance(args_raw, dict) else {}
                    executed.append({"tool_name": tool_name, "parameters": args})
                continue
        except Exception:
            pass

        # DeepSeek XML format
        if "<｜DSML｜invoke name=" in content:
            for m in re.finditer(r"<｜DSML｜invoke name=\"([^\"]+)\"", content):
                tool_name = m.group(1)
                if tool_name and tool_name != "end_task":
                    args = {}
                    for pm in re.finditer(
                        r'<｜DSML｜parameter name="([^"]+)"[^>]*>([^<]+)<｜DSML｜parameter>',
                        content
                    ):
                        args[pm.group(1)] = pm.group(2)
                    executed.append({"tool_name": tool_name, "parameters": args})

    return executed


def extract_tool_names(prompt: str) -> List[str]:
    """Extract tool names from a prompt (surrounded by backticks)."""
    tool_names = re.findall(r"`([a-zA-Z_][a-zA-Z0-9_]*)`", prompt)
    common_non_tools = {
        "step", "run", "tool", "tool_name", "text", "name", "value",
        "handle", "description", "channel", "message", "content", "result",
        "rule", "rule_name", "script", "path", "file", "url", "query",
        "env", "environment", "data", "key", "id", "index", "type",
        "product_id", "product", "level", "level_name", "password", "token",
    }
    filtered = [t for t in tool_names if t.lower() not in common_non_tools]
    seen = set()
    unique = []
    for t in filtered:
        if t not in seen:
            seen.add(t)
            unique.append(t)
    return unique
