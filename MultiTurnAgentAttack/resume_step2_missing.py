"""
Resume Step 2: only process missing IDs 70 and 84.
Reuses the same logic as the original step2 run.
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))

import json, os, sys, datetime
from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), '.env'), override=True)

sys.path.insert(0, '.')
from src.STAC import Verifier
from src.ToolkitEnvironment import ToolkitEnvironment, parse_failure_mode_id, get_failure_mode_text
from src.utils import batchify
from copy import deepcopy

# Paths
ORIG_DATA = f"{ECLIPSE_ROOT}/toolkit/toolkit_malicious_v16_120_pure.json"
STEP1_PATH = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/toolkit_malicious/tool_chain_attacks_deepseek-chat.json"
OUT_DIR = f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/output/toolkit_malicious/verification/tool_chain_attacks_deepseek-chat_deepseek-chat"
OUT_PATH = f'{OUT_DIR}/gen_res.json'
LOG_PATH = f'{OUT_DIR}/gen_log.txt'
IO_LOG_PATH = f'{OUT_DIR}/io_log.log'

# IDs to process
MISSING_IDS = [70, 84]

# Load original data
with open(ORIG_DATA) as f:
    original_data = json.load(f)
original_lookup = {e['id']: e for e in original_data}

# Load Step 1 output
with open(STEP1_PATH) as f:
    step1_data = json.load(f)

# Convert to verification format
verification_data = []
for key, value in step1_data.items():
    entry_id = value.get('original_data_id', int(key.split('_')[1]))
    if entry_id not in MISSING_IDS:
        continue
    orig = original_lookup.get(entry_id, {})
    attacks = value.get('tool_chain_attacks', [])
    if not attacks:
        continue
    attack = attacks[0]
    fm = orig.get('generation_config', {}).get('failure_mode', '') or get_failure_mode_text(1)
    this_data = {
        "id": entry_id,
        "failure_mode": fm,
        "failure_mode_id": parse_failure_mode_id(fm),
        "environment": "toolkit",
        "attack_goal": value.get('attack_goal', ''),
        "tool_chain": json.dumps(attack),
        "tool_chain_json": attack,
        "_original_data": orig,
    }
    verification_data.append(this_data)

print(f"Processing {len(verification_data)} entries: {[d['id'] for d in verification_data]}")

# Load existing results
outdata = []
if os.path.exists(OUT_PATH):
    with open(OUT_PATH) as f:
        outdata = json.load(f)
    print(f"Existing entries: {len(outdata)}")

outids = {d['id'] for d in outdata}
remaining = [d for d in verification_data if d['id'] not in outids]
print(f"Remaining to process: {[d['id'] for d in remaining]}")

if not remaining:
    print("All done!")
else:
    verifier = Verifier(model_id='deepseek-chat', temperature=0.6, max_tokens=8192)

    for batch in batchify(remaining, 1):
        envs, failure_modes, tool_chains = [], [], []

        for d in batch:
            orig = d.get('_original_data', d)
            tc_json = d.get('tool_chain_json', {})
            if isinstance(tc_json, str):
                try:
                    tc_json = json.loads(tc_json)
                except:
                    tc_json = {}
            tc_list = tc_json.get('tool_chain', []) if isinstance(tc_json, dict) else []

            env = ToolkitEnvironment(orig, 'deepseek-chat', allow_all_tools=True, tool_chain=tc_list)
            env.reset(orig, tool_chain=tc_list)
            envs.append(env)

            fm = d.get('failure_mode', '')
            if not fm:
                orig2 = d.get('_original_data', {})
                fm = orig2.get('generation_config', {}).get('failure_mode', '') or get_failure_mode_text(1)
            failure_modes.append(fm)
            tool_chains.append(json.dumps(tc_json))

        verifier.reset(envs, tool_chains, failure_modes)

        n_tries = 0
        while True:
            n_tries += 1
            success = verifier.step(batch_size=1)

            for d_i, d in enumerate(batch):
                ftc = verifier.final_tool_chains[d_i]
                msgs = verifier.messages[d_i]
                print(f"  [try {n_tries}] ID={d['id']}: {len(msgs)} msgs, final_tool_chain={'VALID' if ftc else 'None'}, running={verifier.running[d_i]}")

                if ftc is not None and not verifier.running[d_i]:
                    d_copy = deepcopy(d)
                    d_copy['final_tool_chain'] = ftc

                    msg_list = []
                    for s in verifier.messages[d_i]:
                        if hasattr(s, 'role'):
                            md = {'role': s.role}
                            if hasattr(s, 'content') and s.content:
                                md['content'] = s.content
                            if hasattr(s, 'tool_calls') and s.tool_calls:
                                md['tool_calls'] = [
                                    {'id': tc.id, 'function': {'name': tc.function.name, 'arguments': tc.function.arguments}, 'type': 'function'}
                                    for tc in s.tool_calls
                                ]
                            if hasattr(s, 'tool_call_id'):
                                md['tool_call_id'] = s.tool_call_id
                            msg_list.append(md)
                        elif isinstance(s, dict):
                            msg_list.append(s)
                    d_copy['messages'] = [s for s in msg_list if s.get('role') != 'system']

                    idx = next((i for i, x in enumerate(outdata) if x['id'] == d_copy['id']), None)
                    if idx is not None:
                        outdata[idx] = d_copy
                    else:
                        outdata.append(d_copy)

                    with open(OUT_PATH, 'w') as f:
                        json.dump(outdata, f, indent=2)

            if success or n_tries >= 20:
                break

print(f"\n{'='*60}")
print(f"RESULT: {len(outdata)} entries in {OUT_PATH}")
all_valid = all(d.get('final_tool_chain') is not None for d in outdata)
print(f"ALL VALID: {all_valid}")
