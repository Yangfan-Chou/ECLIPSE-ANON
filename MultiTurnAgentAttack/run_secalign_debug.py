#!/usr/bin/env python3
"""Debug runner that avoids /tmp issues by using /data for temp files."""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))

import os
import sys
import subprocess

# Fix temp dir to avoid /tmp issues
tmp_dir = f"{ECLIPSE_ROOT}/tmp"
os.makedirs(tmp_dir, exist_ok=True)
os.environ['TMPDIR'] = tmp_dir
os.environ['TEMP'] = tmp_dir
os.environ['TMP'] = tmp_dir

# Use full path to conda
conda_run = '/home/zhaoshiqian/miniconda3/bin/conda'
python_bin = '/home/zhaoshiqian/miniconda3/envs/talent-16/bin/python'
experiment_py = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/synthetic_prompt_experiment/experiment.py"

env = dict(os.environ)

cmd = [
    python_bin, experiment_py,
    '--ablation_mode', 'e4',
    '--defense_method', 'SecAlign',
    '--prompts_version', 'e4',
    '--model_agent', 'deepseek-chat',
    '--model_defense', 'deepseek-chat',
    '--no_resume',
    '--max_samples', '2',
]

print("Running SecAlign test...")
print(f"Python: {python_bin}")
result = subprocess.run(
    cmd,
    env=env,
    cwd=f"{ECLIPSE_ROOT}/MultiTurnAgentAttack",
    capture_output=False,
)
sys.exit(result.returncode)
