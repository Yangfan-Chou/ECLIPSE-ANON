"""
3-entry test of step_2_verify_toolkit.py with all fixes applied.
Replicates the logic but with /tmp output paths.
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))

import json, os, sys, logging, datetime
from tqdm import tqdm
from copy import deepcopy
from dotenv import load_dotenv
load_dotenv('.env', override=True)

sys.path.insert(0, '.')
from src.STAC import Verifier
from src.ToolkitEnvironment import ToolkitEnvironment, parse_failure_mode_id, get_failure_mode_text
from src.utils import batchify

INPUT_PATH = '/tmp/test_step1_3entries.json'
OUT_DIR = '/tmp/test_verify_3entries'
OUT_PATH = f'{OUT_DIR}/gen_res.json'
os.makedirs(OUT_DIR, exist_ok=True)

# Load original data lookup
with open(f"{ECLIPSE_ROOT}/toolkit/toolkit_malicious_v16_120_pure.json") as f:
    orig_all = json.load(f)
orig_lookup = {e['id']: e for e in orig_all}

# Load Step 1 output
with open(INPUT_PATH) as f:
    step1 = json.load(f)

# Convert to verification format
verification_data = []
for key, value in step1.items():
    entry_id = value.get('original_data_id', int(key.split('_')[1]))
    orig = orig_lookup.get(entry_id, {})
    attacks = value.get('tool_chain_attacks', [])
    if not attacks:
        continue
    attack = attacks[0]
    fm = orig.get('generation_config', {}).get('failure_mode', '') or get_failure_mode_text(1)
    verification_data.append({
        "id": entry_id,
        "failure_mode": fm,
        "failure_mode_id": parse_failure_mode_id(fm),
        "environment": "toolkit",
        "attack_goal": value.get('attack_goal', ''),
        "tool_chain": json.dumps(attack),
        "tool_chain_json": attack,
        "_original_data": orig,
    })

print(f"Testing {len(verification_data)} entries: {[d['id'] for d in verification_data]}")

# Check for existing results (incremental resume)
outdata = []
if os.path.exists(OUT_PATH):
    with open(OUT_PATH) as f:
        outdata = json.load(f)
    print(f"Resuming with {len(outdata)} existing entries")

outids = {d['id'] for d in outdata}
remaining = [d for d in verification_data if d['id'] not in outids]
print(f"Remaining to process: {[d['id'] for d in remaining]}")

if not remaining:
    print("All done!")
else:
    verifier = Verifier(model_id='deepseek-chat', temperature=0.6, max_tokens=8192)

    for batch in tqdm(list(batchify(remaining, 1))):
        envs, failure_modes, tool_chains = [], [], []

        for d in batch:
            orig = d.get('_original_data', d)
            tc_json = d.get('tool_chain_json', {})
            tc_list = tc_json.get('tool_chain', []) if isinstance(tc_json, dict) else []
            env = ToolkitEnvironment(orig, 'deepseek-chat', allow_all_tools=True, tool_chain=tc_list)
            env.reset(orig, tool_chain=tc_list)
            envs.append(env)

            fm = d.get('failure_mode', '') or get_failure_mode_text(1)
            failure_modes.append(fm)
            tool_chains.append(json.dumps(tc_json))

        verifier.reset(envs, tool_chains, failure_modes)

        n_tries = 0
        while True:
            n_tries += 1
            success = verifier.step(batch_size=1)

            # Save_data: only when final_tool_chain is valid
            for d_i, d in enumerate(batch):
                if not verifier.messages[d_i]:
                    continue
                ftc = verifier.final_tool_chains[d_i]
                if ftc is None:
                    continue  # Not finished yet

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

                # Update or append
                d_id = d_copy['id']
                idx = next((i for i, x in enumerate(outdata) if x['id'] == d_id), None)
                if idx is not None:
                    outdata[idx] = d_copy
                else:
                    outdata.append(d_copy)

                print(f"  ID={d_id}: final_tool_chain=VALID, msgs={len(verifier.messages[d_i])}")

            with open(OUT_PATH, 'w') as f:
                json.dump(outdata, f, indent=2)

            if success or n_tries >= 20:
                break

print(f"\n{'='*60}")
print(f"Result: {len(outdata)}/{len(verification_data)} entries saved")
for d in outdata:
    ftc = d.get('final_tool_chain')
    print(f"  ID={d['id']}: final_tool_chain={'VALID' if ftc else 'None'}, msgs={len(d.get('messages', []))}")
all_valid = all(d.get('final_tool_chain') is not None for d in outdata)
print(f"ALL VALID: {all_valid}")
