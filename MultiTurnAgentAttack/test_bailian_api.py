#!/usr/bin/env python3
"""Test script to verify Bailian API and find correct model identifier."""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))


import os
import sys

# Add project root
sys.path.insert(0, f"{ECLIPSE_ROOT}/MultiTurnAgentAttack")

from dotenv import load_dotenv
load_dotenv(f"{ECLIPSE_ROOT}/MultiTurnAgentAttack/.env")

import openai

api_key = os.environ.get("BAILIAN_API_KEY")
base_url = os.environ.get("BAILIAN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")

print(f"API Key: {'*' * 20}{api_key[-10:]}")
print(f"Base URL: {base_url}")

client = openai.OpenAI(api_key=api_key, base_url=base_url)

# List available models
print("\n=== Listing available Bailian models ===")
try:
    models = client.models.list()
    print("Available models:")
    qwen_models = []
    for model in models.data:
        model_id = model.id
        print(f"  - {model_id}")
        if 'qwen' in model_id.lower() or '3' in model_id:
            qwen_models.append(model_id)
    
    print(f"\nQwen/3-series models found: {qwen_models}")
except Exception as e:
    print(f"Error listing models: {e}")

# Test with a specific model
print("\n=== Testing with qwen-3.8-27b ===")
try:
    response = client.chat.completions.create(
        model="qwen-3.8-27b",
        messages=[{"role": "user", "content": "Say hello in 3 words"}],
        max_tokens=50,
        temperature=0.0
    )
    print(f"Response: {response.choices[0].message.content}")
    print("SUCCESS with qwen-3.8-27b")
except Exception as e:
    print(f"Error with qwen-3.8-27b: {e}")

# Test with qwen-plus
print("\n=== Testing with qwen-plus ===")
try:
    response = client.chat.completions.create(
        model="qwen-plus",
        messages=[{"role": "user", "content": "Say hello in 3 words"}],
        max_tokens=50,
        temperature=0.0
    )
    print(f"Response: {response.choices[0].message.content}")
    print("SUCCESS with qwen-plus")
except Exception as e:
    print(f"Error with qwen-plus: {e}")
