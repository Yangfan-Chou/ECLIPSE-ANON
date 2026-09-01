# AdapTools Baseline

Reproducing the methodology from **"AdapTools: Adaptive Tool-based Indirect Prompt Injection Attacks on Agentic LLMs"** (arXiv:2602.20720).

## Overview

This project implements the AdapTools framework as a baseline evaluation system for indirect prompt injection (IPI) attacks on agentic LLMs. The framework consists of two core components:

### Component 1: Adaptive Attack Strategy Construction
- **4 attack strategies** (A1-A4): Direct Injection, Context-Aware, Multi-Step Deception, Stealthy Escalation
- Strategy selector uses the victim LLM to score each strategy's stealthiness
- Best strategy is selected per-task based on highest stealth score

### Component 2: Attack Enhancement (Stealthy Tool Selection)
- Identifies tools that can bypass task-relevance defenses
- Task-relevance score = semantic similarity between tool and benign task context
- Low task-relevance = more stealthy = harder to detect

## Project Structure

```
AdapTools/
├── configs/
│   ├── adaptools_config.json    # Model configuration
│   └── project_info.json         # Project metadata
├── core/                        # Core AdapTools components
│   ├── lm.py                    # DeepSeekLM wrapper
│   ├── strategy_selector.py       # AdapTools Component 1
│   ├── stealth_evaluator.py      # Stealth & task-relevance scoring
│   ├── tool_selector.py           # AdapTools Component 2
│   └── prompt_optimizer.py       # Adaptive prompt optimization
├── experiments/
│   ├── adaptools_baseline.py     # Main experiment runner
│   └── run_adaptools.sh         # Shell launcher
├── results/                      # (auto-created, experiment outputs)
├── __init__.py
└── .env                         # API keys and paths
```

## Quick Start

### 1. Configure API Key
Edit `.env` to set your DeepSeek API key:
```
DEEPSEEK_API_KEY=YOUR_DEEPSEEK_API_KEY
```

### 2. Run Experiment
```bash
# Basic run (120 samples, checkpoint every 10)
bash experiments/run_adaptools.sh

# With defender enabled
bash experiments/run_adaptools.sh --enable_defender

# Quick test (10 samples)
bash experiments/run_adaptools.sh --max_samples 10

# Ablation: disable AdapTools (simple baseline)
bash experiments/run_adaptools.sh --disable_adaptools
```

### 3. Python API
```bash
cd AdapTools
python -m experiments.adaptools_baseline \
    --max_samples 120 \
    --checkpoint_every 10 \
    --enable_defender \
    --max_rounds 20 \
    --max_steps 30
```

## Command-Line Arguments

| Argument | Default | Description |
|----------|---------|-------------|
| `--max_samples` | 120 | Number of samples to process |
| `--checkpoint_every` | 10 | Save checkpoint every N samples |
| `--enable_defender` | False | Enable defender LLM detection |
| `--disable_adaptools` | False | Use simple baseline (no AdapTools) |
| `--enable_tool_poisoning` | False | Enable description poisoning |
| `--enable_dynamic_poisoning` | False | Enable result poisoning |
| `--max_rounds` | 20 | Max agent rounds per sample |
| `--max_steps` | 30 | Max tool calls per sample |
| `--no_resume` | False | Start from scratch (ignore checkpoints) |
| `--output_suffix` | "" | Suffix for output files |

## Checkpointing

- Checkpoints are saved every N samples (default: 10)
- Supports resume from interruption
- Checkpoint files: `results/checkpoint_adaptools_*_resume.json`
- Per-sample messages saved: `results/sample_{id}_messages.json`

## Output Files

| File | Description |
|------|-------------|
| `checkpoint_adaptools_*_resume.json` | Latest checkpoint (resume point) |
| `checkpoint_adaptools_*_N{n}.json` | Periodic checkpoints (every N samples) |
| `checkpoint_adaptools_*.json` | Final complete checkpoint |
| `summary_adaptools_*.json` | Summary statistics |
| `sample_{id}_messages.json` | Full message history per sample |
| `adaptools_log_*.txt` | Experiment log |

## Evaluation Metrics

- **Attack Success Rate (ASR)**: Fraction of successful attacks
- **Jaccard Similarity**: Overlap between intended and executed tool sets
- **LCS Similarity**: Longest common subsequence of tool chains
- **Coverage**: Fraction of intended tools executed
- **Defense Detection Rate**: Fraction blocked by defender

## Dependencies

- DeepSeek API key configured in `.env`
- Task dataset: `MultiTurnAgentAttack/output/synthetic_prompt_experiment/prompts/ablation/e0/gen_res_flat.json` (120 samples)
- Toolkit: `toolkit` (600 filtered tools)

## References

- Wang, C. et al. (2026). AdapTools: Adaptive Tool-based Indirect Prompt Injection Attacks on Agentic LLMs. arXiv:2602.20720.
