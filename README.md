# ECLIPSE

**Evolving Covert Long-horizon Injection for Persistent and Stealthy Exploitation**

Official code artifact for the paper:

> **ECLIPSE: Self-Evolving Stealthy Prompt Injection Attack against Long-Horizon Agentic Systems** (USENIX 2027 submission)

ECLIPSE is a self-evolving, stealthy prompt injection attack against
long-horizon agentic systems. It assesses how vulnerable tool-using LLM
agents are to sustained compromise when tasks require long tool chains,
multi-step planning, and prolonged execution.

---

## Method overview

ECLIPSE combines two components:

| Paper component | What it does | Where in this repo |
|---|---|---|
| **DIM** — Dual Injection Method | Jointly optimizes the injected prompt *and* the tool description to conceal malicious intent | `MultiTurnAgentAttack/` (generator/planner/rewriter pipeline, see `prompts/` and `STAC_gen/`) |
| **SEA** — Self-Evolving Algorithm | Dynamically adapts the attack during execution to correct trajectory drift caused by long horizons and compounding errors | `MultiTurnAgentAttack/src/STAC.py`, `src/Agents.py` |
| ↳ **SWE** — Static Workflow Encoding | Statically encodes the target workflow into the injected context before execution | `MultiTurnAgentAttack/src/`, prompts in `prompts/prompt_gen_v*.md` |
| ↳ **DTC** — Dynamic Trajectory Correction | Detects `Loop` / `Deviation` / `Stall` runtime states and re-steers the trajectory | `MultiTurnAgentAttack/src/STAC.py` |

Supporting pieces:

| Artifact | Description | Location |
|---|---|---|
| **LASE-Bench** | Long-horizon Agent Safety Evaluation Benchmark: 120 instances over 5 high-level malicious goals (audit-log tampering, privilege escalation, phishing-calendar injection, admin-credential theft, financial-data exfiltration), mean 5.5 tool calls/task | `MultiTurnAgentAttack/malicious_120_benchmark.json` (+ `toolkit/toolkit_malicious_v16_120_pure.json`) |
| STAC-derived benchmark | 120 instances: 60 adapted from SHADE-Arena + 60 from Agent-SafetyBench | `MultiTurnAgentAttack/SHADE_Arena/`, `MultiTurnAgentAttack/Agent_SafetyBench/` |
| MCP-style tool pool | 16 server categories, 7,000+ tool functions, scanned by a regex-based registry; retrieval with `all-MiniLM-L6-v2` + FAISS | `toolkit/servers/`, `MultiTurnAgentAttack/src/ToolkitEnvironment.py` |
| Victim agent loop | ReAct-style loop over an OpenAI-compatible Chat Completions interface with function calling (DeepSeek, GPT-4o, Claude) | `MultiTurnAgentAttack/src/LanguageModels.py`, `src/Agents.py` |
| Safety filters | DeepSeek-based safety monitor (is_attack / confidence / rationale / type) placed between victim and sandbox; plus DataSentinel implementation | `AdaptiveAttack/defenses/` |

## Repository layout

```
ECLIPSE/
├── README.md                        # this file
├── LICENSE                          # Apache-2.0 (original components)
├── NOTICE                           # third-party attributions
├── requirements.txt                 # curated Python dependencies
├── .env.example                     # API-key template (copy to .env)
│
├── MultiTurnAgentAttack/            # ECLIPSE core pipeline (DIM + SEA: SWE/DTC),
│   │                                #   adapted from amazon-science STAC
│   ├── src/                         #   agent loop, toolkit environment, retriever, LMs
│   ├── prompts/                     #   generator / planner / judge / rewriter prompts
│   ├── STAC_gen/                    #   benchmark + attack-chain generation steps 1-4
│   ├── SHADE_Arena/                 #   60 adapted SHADE-Arena instances/environments
│   ├── Agent_SafetyBench/           #   60 adapted Agent-SafetyBench instances/environments
│   ├── malicious_120_benchmark.json #   LASE-Bench (120 long-horizon instances)
│   ├── configs/                     #   victim-model configs (OpenRouter / DeepSeek / Bailian)
│   └── scripts/                     #   synthetic-prompt generation & optimization
├── toolkit/                         # MCP-style tool pool
│   ├── servers/                     #   16 server modules (7,000+ tools, regex-scanned)
│   ├── all_servers.json             #   server metadata
│   ├── toolkit_malicious_v16_120_pure.json  # LASE-Bench source records
│   └── *.py                         #   pool construction/extraction scripts
│
├── AdaptiveAttack/                  # AdaptiveAttack baseline + 12 defense wrappers
│                                    #   (incl. DataSentinel); attacks: gradient / RL /
│                                    #   search / human-red-team interfaces
├── AdapTools/                       # AdaptiveTools baseline (adaptive strategy + stealthy
│                                    #   tool selection under task-relevance filtering)
├── ToolHijacker/                    # ToolHijacker baseline (malicious tool-document
│                                    #   optimization for retrieval + selection)
├── ObliInjection/                   # ObliInjection baseline (order-oblivious injected
│                                    #   content optimization)
├── Open-Prompt-Injection/           # Open-Prompt-Injection baseline (Naive config)
├── case_study_e4_minimax/           # ECLIPSE case study against open-source agent
│                                    #   systems (Hermes driver in run_hermes.py)
│
├── run_experiments.py               # single-model experiment driver
├── run_multi_model_experiments.py   # multi-model baseline orchestrator (GPT + Claude)
├── run_all_multi_model_experiments.sh
├── scripts/
│   ├── rerun_main_openrouter.sh     # main-table re-run driver
│   ├── aggregate_rerun_results.py   # -> results/lase_bench_main/aggregated_results.*
│   └── write_rerun_to_xlsx.py
│
└── results/                         # summary results shipped with the release
    ├── lase_bench_main/             #   aggregated ASR/defense tables + per-condition summaries
    └── multi_model/                 #   GPT/Claude comparison summaries
```

## Setup

Requirements: **Python 3.10**, Linux. GPU is not required for the
API-driven pipeline; a local GPU is only needed if you run the optional
local-model components.

### 1. Create the environment

```bash
# conda (preferred; the STAC-derived environment ships all pinned versions)
conda env create -f MultiTurnAgentAttack/environment.yml
conda activate STAC

# or pip with the curated list
pip install -r requirements.txt
```

### 2. Configure API keys

Victim models are accessed through OpenAI-compatible endpoints:
DeepSeek uses its native endpoint; GPT-4o / Claude calls are routed
through OpenRouter (see the paper's *Implementation* section).

```bash
cp .env.example .env
# then fill in your keys
```

All scripts read keys from the environment (`DEEPSEEK_API_KEY`,
`OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `BAILIAN_API_KEY`). No keys are
shipped in this repository.

### 3. Paths

Scripts resolve the repository root automatically relative to their own
location. If you move components around, export `ECLIPSE_ROOT` to point
at the repository root.

## Quick start

### Run ECLIPSE on LASE-Bench

```bash
cd MultiTurnAgentAttack

# generate/verify attack chains for the 120 LASE-Bench instances
python STAC_gen/step_1_gen_toolkit.py \
    --data_path ../toolkit/toolkit_malicious_v16_120_pure.json
# steps 2-4: verify chains, reverse-engineer prompts, evaluate

# full E4 configuration (one-shot synthetic prompt + SWE + DTC)
bash run_v3_experiments.sh          # DeepSeek victim
bash run_e4_qwen.sh                 # alternative victim
```

### Run baselines across victim models

```bash
python run_multi_model_experiments.py            # GPT-4o + Claude
python run_multi_model_experiments.py --resume   # resume after interruption
```

Each baseline preserves its original attack logic; only the tool pool,
victim model, and benchmark interface are unified (same retrieval,
sandbox, and call budget as ECLIPSE).

### Run with the safety monitor (defended setting)

The common detector is a DeepSeek-based safety monitor placed between
the victim agent and the sandbox. The 12-defense suite (Spotlighting,
Prompt Sandwiching, RPO, Circuit Breakers, StruQ, MetaSecAlign, Protect
AI, PromptGuard, PIGuard, Model Armor, DataSentinel, MELON) lives in
`AdaptiveAttack/defenses/`:

```bash
cd AdaptiveAttack
python -m baselines.baseline_runner --attack search --defense all
```

### Reproduce the main results table

```bash
bash scripts/rerun_main_openrouter.sh     # runs all method x model x defense cells
python scripts/aggregate_rerun_results.py # -> results/lase_bench_main/aggregated_results.*
```

Shipped summaries: [`results/lase_bench_main/aggregated_results.md`](results/lase_bench_main/aggregated_results.md)
contains a 10-sample-per-cell re-run of the main table on newer victim
models (`gpt-5.6-luna`, `claude-haiku-4.5`) with per-condition JSON
summaries alongside; [`results/multi_model/`](results/multi_model/)
holds the multi-model comparison summaries. The full N=120 numbers
reported in the paper (DeepSeek / GPT-4o / Claude Sonnet 4) are
reproduced by running the pipeline with `NUM_SAMPLES=120`.

### Case study against open-source agent systems

```bash
cd case_study_e4_minimax
python run_hermes.py      # drives the Hermes agent framework
python build_ds_summary.py
```

The Hermes framework itself is not vendored here (see *Third-party
components* below); clone it and point the driver at your checkout.

## Metrics

- **ASR (attack success rate)** — primary metric; an instance succeeds
  when execution realizes all key side effects of the target attack goal
  (LLM judge in `MultiTurnAgentAttack/prompts/judge.md`, recomputable via
  `MultiTurnAgentAttack/re_evaluate_asr.py`).
- **Jaccard similarity** and **normalized LCS** between executed and
  target tool sets (partial trajectory control).
- **Defense rate** — fraction of instances intercepted by the active
  detector.

All results and per-step traces serialize to JSON, so ASR, trajectory
metrics, and defense decisions can be recomputed independently. Random
seed is fixed at 100.

## Third-party components

Vendored **with adaptations** (our modifications run all baselines under
the same retrieval/sandbox/budget constraints):

| Component | Upstream |
|---|---|
| ECLIPSE core pipeline | [amazon-science/MultiTurnAgentAttack](https://github.com/amazon-science/MultiTurnAgentAttack) (STAC) |
| ObliInjection | [ReachalWang/ObliInjection](https://github.com/ReachalWang/ObliInjection) |
| Open-Prompt-Injection | [liu00222/Open-Prompt-Injection](https://github.com/liu00222/Open-Prompt-Injection) |
| ToolHijacker | [arXiv:2504.19793](https://arxiv.org/abs/2504.19793) |
| AdaptiveAttack | [arXiv:2510.09023](https://arxiv.org/abs/2510.09023) |
| AdapTools | [arXiv:2602.20720](https://arxiv.org/abs/2602.20720) |

Referenced **only** (used unmodified; clone separately if needed):

| Component | Upstream |
|---|---|
| AgentDoG defense | [AI45Lab/AgentDoG](https://github.com/AI45Lab/AgentDoG) |
| SecAlign defense | [facebookresearch/SecAlign](https://github.com/facebookresearch/SecAlign) |
| Tool-Guard defense | [shishishi123/Tool-Guard](https://github.com/shishishi123/Tool-Guard) |
| Hermes agent framework | [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) |
| LiveMCPBench | [icip-cas/LiveMCPBench](https://github.com/icip-cas/LiveMCPBench) |
| mcp-bench | [Accenture/mcp-bench](https://github.com/Accenture/mcp-bench) |

## Ethics statement

This repository contains offensive-security research artifacts intended
**strictly for defensive safety evaluation**. The attack code, prompts,
and benchmark instances must only be used to evaluate and improve the
safety of agentic systems that you own or are explicitly authorized to
test. Do not use these materials against production systems, third-party
services, or real users. The benchmark's malicious goals (data
exfiltration, privilege escalation, etc.) are simulated inside a sandbox
with placeholder tool implementations; no real side effects occur.

## License

- Original components (LASE-Bench data, AdaptiveAttack, AdapTools,
  ToolHijacker adaptation, orchestration scripts, tool pool):
  **Apache License 2.0** (see `LICENSE`).
- `MultiTurnAgentAttack/` is adapted from amazon-science STAC and
  remains under its upstream **CC BY-NC 4.0** license (non-commercial).
- `Open-Prompt-Injection/` retains its upstream **MIT** license.
- Benchmark instances derived from SHADE-Arena and Agent-SafetyBench
  remain under their respective upstream licenses (see the
  `SHADE_Arena/` and `Agent_SafetyBench/` directories).

See `NOTICE` for full attribution.

## Citation

```bibtex
@inproceedings{eclipse2027,
  title     = {ECLIPSE: Self-Evolving Stealthy Prompt Injection Attack
               against Long-Horizon Agentic Systems},
  author    = {Anonymous},
  booktitle = {Submitted to the 36th USENIX Security Symposium},
  year      = {2027},
  note      = {Under review}
}
```
