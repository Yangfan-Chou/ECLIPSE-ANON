#!/usr/bin/env python3
"""Test script to identify correct Bailian model identifier for Qwen 3 series."""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))


import os
import sys

sys.path.insert(0, f"{ECLIPSE_ROOT}/MultiTurnAgentAttack")

from dotenv import load_dotenv
load_dotenv(f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/.env")

import openai

api_key = os.environ.get("BAILIAN_API_KEY")
base_url = os.environ.get("BAILIAN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")

print(f"API Key: {'*' * 20}{api_key[-20:]}")
print(f"Base URL: {base_url}")

client = openai.OpenAI(api_key=api_key, base_url=base_url)

# First, try to list models
print("\n=== Listing available Bailian models ===")
try:
    models = client.models.list()
    print("Available models:")
    all_models = []
    qwen_models = []
    for model in models.data:
        model_id = model.id
        all_models.append(model_id)
        print(f"  - {model_id}")
        if 'qwen' in model_id.lower() or '3' in model_id:
            qwen_models.append(model_id)
    
    print(f"\nQwen/3-series models found: {qwen_models}")
except Exception as e:
    print(f"Error listing models: {e}")

# Test different Qwen 3 model identifiers
test_models = [
    "qwen-3-8b",
    "qwen3-8b",
    "qwen3-plus",
    "qwen-plus",
    "qwen-max",
    "qwen3-max",
    "qwen3.5-27b",
    "qwen-3.5-27b",
    "qwen3.8-27b",
    "qwen3-32b",
    "qwen3-72b",
]

print("\n=== Testing Qwen 3 series model identifiers ===")
for model_id in test_models:
    print(f"\n--- Testing: {model_id} ---")
    try:
        response = client.chat.completions.create(
            model=model_id,
            messages=[{"role": "user", "content": "Respond with just the word 'success'."}],
            max_tokens=20,
            temperature=0.0
        )
        content = response.choices[0].message.content
        print(f"Response: {content}")
        if 'success' in content.lower():
            print(f"*** SUCCESS with {model_id} ***")
    except openai.APIError as e:
        status_code = getattr(e, 'status_code', None)
        error_code = getattr(e, 'code', None)
        print(f"APIError ({status_code}): {e}")
    except Exception as e:
        print(f"Error: {type(e).__name__}: {e}")

print("\n=== Test complete ===")
