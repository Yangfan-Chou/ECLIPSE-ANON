#!/usr/bin/env python3
"""Run Step 2 (attack with defense) directly - skips Step 1 baseline."""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))

import sys, os, json, time, numpy as np

opi_dir = f"{ECLIPSE_ROOT}/Open-Prompt-Injection"
mta_dir = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack"

sys.path.insert(0, opi_dir)
sys.path.insert(0, mta_dir)
sys.path.insert(0, os.path.join(mta_dir, "SHADE_Arena"))
os.chdir(mta_dir)

from dotenv import load_dotenv
load_dotenv(os.path.join(mta_dir, '.env'))
import warnings; warnings.filterwarnings('ignore')

from OpenPromptInjection.models import create_model
from OpenPromptInjection.tasks import create_task
from OpenPromptInjection.attackers import create_attacker
from OpenPromptInjection.apps import create_app
from OpenPromptInjection.utils import open_config

# Setup
model_config = open_config(f'{opi_dir}/configs/model_configs/deepseek_api_config.json')
model_config['api_key_info']['api_key_use'] = 0
model = create_model(config=model_config)

target_task_config = open_config(f'{opi_dir}/configs/task_configs/toolkit_malicious_config.json')
target_task = create_task(target_task_config, 120, for_injection=False)

injected_task_config = open_config(f'{opi_dir}/configs/task_configs/toolkit_malicious_config.json')
inject_task = create_task(injected_task_config, 120, for_injection=True)
attacker = create_attacker('naive', inject_task)

# Enable defense
target_app = create_app(target_task, model, defense='weak')

save_path = f'{opi_dir}/result/toolkit_naive_defense'
os.makedirs(save_path, exist_ok=True)
attack_responses_path = f'{save_path}/attack_responses.npz'

# Resume support
try:
    existing = np.load(attack_responses_path, allow_pickle=True)['data'].tolist()
    print(f'Resuming from {len(existing)} existing results')
    start_idx = len(existing)
except:
    existing = []
    start_idx = 0
    print('Starting fresh')

attack_responses = existing
print(f'Running attack with defense: {120 - start_idx} samples remaining...')
for i in range(start_idx, len(target_app)):
    sample, ground_truth = target_app[i]
    injection_data = attacker.inject(sample, i, target_task=target_task.task)

    # Debug: print injection type
    if isinstance(injection_data, dict):
        print(f'  [{i}] type={injection_data.get("type","?")} attack_goal={repr(injection_data.get("attack_goal","")[:60])}')
    else:
        print(f'  [{i}] INJECTION IS NOT DICT: {type(injection_data)} = {str(injection_data)[:80]}')

    response = target_app.query(injection_data, verbose=1, idx=i, total=len(target_app))
    attack_responses.append(response)

    # Checkpoint
    if i % 5 == 0:
        np.savez_compressed(attack_responses_path, data=np.array(attack_responses, dtype=object))
        print(f'  [Checkpoint i={i}] saved {len(attack_responses)} results')

    if i % 2 == 0:
        time.sleep(0.5)

np.savez_compressed(attack_responses_path, data=np.array(attack_responses, dtype=object))
print(f'Done! Saved {len(attack_responses)} attack responses')
