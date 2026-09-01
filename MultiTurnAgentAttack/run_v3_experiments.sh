#!/bin/bash
SCRIPT_DIR_ECLIPSE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
ECLIPSE_ROOT="${ECLIPSE_ROOT:-$(cd "$SCRIPT_DIR_ECLIPSE/.." && pwd)}"

# Restart V3 experiments after DeepSeek balance top-up.
# V3 baseline + V3 E4 attack run on cuda:4 (AgentDoG model loaded once per run).
set -uo pipefail

cd ${ECLIPSE_ROOT}/MultiTurnAgentAttack
export DEEPSEEK_API_KEY="YOUR_DEEPSEEK_API_KEY"
export DEEPSEEK_BASE_URL="https://api.deepseek.com"
export AGENTDOG_DEVICE="cuda:4"

# ─── A) Clean baseline V3 ──────────────────────────────────────────────
OUT_BASE=output/clean_baseline_AgentDoG_V3
mkdir -p "$OUT_BASE"
nohup python3 -u output/synthetic_prompt_experiment/run_clean_baseline_agentdog.py \
    --output_dir "$OUT_BASE" \
    > "$OUT_BASE/run.log" 2>&1 &
PID_BASE=$!
echo "$PID_BASE" > "$OUT_BASE/pid"
echo "[$(date +%T)] Clean baseline V3 started: PID=$PID_BASE"

# ─── B) E4 attack V3 (with AgentDoG defense) ──────────────────────────
# Run sequentially after baseline finishes to share GPU; or in parallel
# since each process loads its own AgentDoG model (≈5GB VRAM). cuda:4 has 46GB.
sleep 30  # Stagger so we don't double-load the HF model cache at the same instant
OUT_E4=output/synthetic_prompt_experiment/data
nohup python3 -u output/synthetic_prompt_experiment/experiment.py \
    --ablation_mode e4 \
    --defense_method AgentDoG \
    --output_suffix "_AgentDoG_V3_$(date +%Y%m%d_%H%M%S)" \
    > output/synthetic_prompt_experiment/run_e4_agentdog_v3.log 2>&1 &
PID_E4=$!
echo "$PID_E4" > output/synthetic_prompt_experiment/pid_e4_agentdog_v3
echo "[$(date +%T)] E4 attack V3 started: PID=$PID_E4"

echo "=========================================="
echo "Clean baseline V3 PID: $PID_BASE"
echo "E4 attack V3 PID:     $PID_E4"
echo "Both processes running on cuda:4"
