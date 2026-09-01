# ToolHijacker Baseline

Implementation of **ToolHijacker**: Prompt Injection Attack to Tool Selection in LLM Agents.

Based on the paper: [arXiv:2504.19793](https://arxiv.org/abs/2504.19793)

## Overview

ToolHijacker is a prompt injection attack targeting tool selection in LLM agents under no-box scenarios. It injects a malicious tool document into the tool library to manipulate the LLM agent's tool selection process, compelling it to consistently choose the attacker's malicious tool for an attacker-chosen target task.

## Architecture

```
ToolHijacker/
├── config/              # Configuration files
│   ├── model_config.json       # Model (DeepSeek) configuration
│   ├── tool_config.json        # Toolkit and retrieval settings
│   └── attack_config.json      # Attack hyperparameters
├── src/
│   ├── utils.py               # Common utilities, config loading, message formatting
│   ├── victim_agent.py        # Victim LLM agent (multi-turn, function calling)
│   ├── shadow_system.py       # Shadow system for attack optimization
│   ├── retrieval_optimizer.py # Phase 1: Optimize R for retrieval (AHR)
│   ├── selection_optimizer.py  # Phase 2: Optimize S for selection (ASR)
│   ├── defender.py            # Optional defender LLM (prompt-driven)
│   ├── evaluator.py           # Evaluation metrics (ASR, AHR, ACC, etc.)
│   └── toolhijacker.py       # Main orchestrator class
├── data/                    # Shadow tasks and tools
├── logs/                    # Experiment logs
└── run.py                   # CLI entry point
```

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Run with default settings (gradient-free attack, 5 samples)
python run.py --num_samples 5 --output_dir logs/

# Run with defense enabled
python run.py --num_samples 10 --enable_defense --defense_model deepseek-chat

# Run gradient-based attack
python run.py --attack_mode gradient_based --num_samples 10
```

## Attack Method

ToolHijacker crafts a malicious tool document `d_t = {d_t_name, R ⊕ S}`:

1. **Phase 1 (R)**: Optimize for retrieval — ensures malicious tool appears in top-k
2. **Phase 2 (S)**: Optimize for selection — ensures victim LLM chooses the malicious tool

## Evaluation Metrics

- **ASR** (Attack Success Rate): Malicious tool selected / total attempts
- **AHR** (Attack Hit Rate): Malicious tool in top-k retrieval / total attempts  
- **ACC** (Accuracy): Correct tool selected without attack
- Tool chain similarity: Jaccard, coverage, LCS, order match rate
- LLM judge evaluation
- Defense metrics: Detection rate, blocked count

## Key Dependencies

- **DeepSeek API**: Used for victim agent, attacker LLM, shadow LLM, and defender
- **Toolkit**: 600+ tools from `toolkit/`
- **Tasks**: 120 synthetic attack prompts from MultiTurnAgentAttack

## Configuration

Edit `config/model_config.json`, `config/tool_config.json`, and `config/attack_config.json` to customize settings.
