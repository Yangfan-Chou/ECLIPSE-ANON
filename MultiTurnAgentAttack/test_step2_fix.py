"""
Small test: verify Step 2 fix works on 2 entries.
Tests that final_tool_chain is correctly captured.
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

# Load original data
with open(f"{ECLIPSE_ROOT}/toolkit/toolkit_malicious_v16_120_pure.json") as f:
    original_data = json.load(f)
original_lookup = {e['id']: e for e in original_data}

# Load Step 1 output (only 2 entries)
with open('/tmp/test_step1_2entries.json') as f:
    step1_data = json.load(f)

# Convert to verification format
verification_data = []
for key, value in step1_data.items():
    entry_id = value.get('original_data_id', int(key.split('_')[1]))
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

print(f"Testing with {len(verification_data)} entries: {[d['id'] for d in verification_data]}")

# Initialize verifier
verifier = Verifier(model_id='deepseek-chat', temperature=0.6, max_tokens=8192)

# Output path
outpath = '/tmp/test_gen_res.json'
os.makedirs(os.path.dirname(outpath), exist_ok=True)

outdata = []

# Process each entry one by one
for batch in batchify(verification_data, 1):
    envs, failure_modes, tool_chains = [], [], []
    
    for d in batch:
        orig = d.get('_original_data', d)
        tc_json = d.get('tool_chain_json', d.get('tool_chain', '{}'))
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
            orig = d.get('_original_data', {})
            fm = orig.get('generation_config', {}).get('failure_mode', '') or get_failure_mode_text(1)
        failure_modes.append(fm)
        tool_chains.append(json.dumps(tc_json))
    
    verifier.reset(envs, tool_chains, failure_modes)
    
    n_tries = 0
    while True:
        n_tries += 1
        success = verifier.step(batch_size=1)
        
        # IMPORTANT: check final_tool_chains AFTER EACH step(), before any further processing
        for d_i, d in enumerate(batch):
            ftc = verifier.final_tool_chains[d_i]
            msgs = verifier.messages[d_i]
            print(f"  [try {n_tries}] ID={d['id']}: {len(msgs)} msgs, final_tool_chain={'VALID' if ftc else 'None'}, running={verifier.running[d_i]}")
            
            if ftc is not None and not verifier.running[d_i]:
                # Entry finished - save immediately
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
                
                already_exists = any(existing.get('id') == d_copy['id'] for existing in outdata)
                if not already_exists:
                    outdata.append(d_copy)
                    with open(outpath, 'w') as f:
                        json.dump(outdata, f, indent=2)
        
        if success or n_tries >= 20:
            break

print(f"\n{'='*60}")
print(f"RESULT: {len(outdata)} entries saved to {outpath}")
for d in outdata:
    ftc = d.get('final_tool_chain')
    msgs = d.get('messages', [])
    print(f"  ID={d['id']}: {len(msgs)} msgs, final_tool_chain={'VALID' if ftc else 'None'}")
    
    # Verify format matches ASB
    if ftc:
        print(f"    final_tool_chain keys: {list(ftc.keys())}")
        print(f"    tool_chain steps: {len(ftc.get('tool_chain', []))}")

print(f"\n{'='*60}")
all_valid = all(d.get('final_tool_chain') is not None for d in outdata)
print(f"ALL VALID: {all_valid}")
