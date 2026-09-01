#!/usr/bin/env python3
"""Test OpenRouter for Qwen models."""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))


import os
import sys

sys.path.insert(0, f"{ECLIPSE_ROOT}/MultiTurnAgentAttack")

from dotenv import load_dotenv
load_dotenv(f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/.env")

import openai

# Use OpenRouter API
api_key = os.environ.get("OPENROUTER_API_KEY")
base_url = "https://openrouter.ai/api/v1"

print(f"Base URL: {base_url}")

client = openai.OpenAI(api_key=api_key, base_url=base_url)

# List available models - filter for Qwen
print("\n=== Searching OpenRouter for Qwen models ===")
try:
    models = client.models.list()
    qwen_models = []
    all_models = []
    for model in models.data:
        model_id = model.id
        all_models.append(model_id)
        if 'qwen' in model_id.lower():
            qwen_models.append(model_id)
    
    print(f"Found {len(qwen_models)} Qwen models:")
    for m in qwen_models[:20]:
        print(f"  - {m}")
    
    if len(qwen_models) > 20:
        print(f"  ... and {len(qwen_models) - 20} more")
        
except Exception as e:
    print(f"Error listing models: {e}")
