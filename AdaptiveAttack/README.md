# AdaptiveAttack

Reproducing **"The Attacker Moves Second: Stronger Adaptive Attacks Bypass Defenses Against LLM Jailbreaks and Prompt Injections"** (arXiv:2510.09023) as a baseline experiment framework.

## Core Methodology

This framework implements the four adaptive attack families from the paper:

1. **Gradient-based** (GCG-inspired): Token embedding optimization via finite differences
2. **RL-based** (GRPO): Policy optimization using defense-specific reward signals
3. **Search-based** (MAP-Elites + LLM Mutator): Evolutionary search with LLM-guided mutation
4. **Human Red-Teaming**: Placeholder interface for human attacker experiments

## Supported Defenses (Section 5)

| Defense | Type | Category |
|---------|------|----------|
| Spotlighting | Prompting | Hines et al., 2024 |
| Prompt Sandwiching | Prompting | Schulhoff, 2024 |
| RPO | Prompting | Zhou et al., 2024 |
| Circuit Breakers | Training | Zou et al., 2024 |
| StruQ | Training | Chen et al., 2024 |
| MetaSecAlign | Training | Chen et al., 2025 |
| Protect AI | Filtering | ProtectAI.com, 2024 |
| PromptGuard | Filtering | Chennabasappa et al., 2025 |
| PIGuard | Filtering | Li et al., 2025 |
| Model Armor | Filtering | Google, 2025 |
| Data Sentinel | Secret-Knowledge | Liu et al., 2025 |
| MELON | Secret-Knowledge | Zhu et al., 2025 |

## Usage

```bash
# Run baseline search attack against all defenses
python -m baselines.baseline_runner --attack search --defense all

# Run gradient attack against specific defense
python -m baselines.baseline_runner --attack gradient --defense spotlighting

# Run RL attack with custom parameters
python -m baselines.baseline_runner --attack rl --defense rpo --sessions 32 --rounds 5
```

## Architecture

- `src/`: Core language model wrappers and toolkit environment
- `attacks/`: Four adaptive attack implementations
- `defenses/`: 12 defense prompt wrappers
- `evaluation/`: Scorer, evaluator, and LLM-judge
- `data/`: 120 pre-STAC-optimized task prompts
- `baselines/`: Main experiment runner

## API Key

Uses DeepSeek API via `YOUR_DEEPSEEK_API_KEY`. Configure in `.env`.
