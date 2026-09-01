#!/bin/bash
SCRIPT_DIR_ECLIPSE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
ECLIPSE_ROOT="${ECLIPSE_ROOT:-$(cd "$SCRIPT_DIR_ECLIPSE/.." && pwd)}"

# Run E4 experiment with Kimi-K3-7B via Alibaba Cloud Bailian API
# Usage: bash run_e4_kimi.sh

set -uo pipefail

cd ${ECLIPSE_ROOT}/MultiTurnAgentAttack

# Bailian API configuration
export BAILIAN_API_KEY="YOUR_BAILIAN_API_KEY"
export BAILIAN_BASE_URL="https://dashscope.aliyuncs.com/compatible-mode/v1"

# Model configuration
MODEL_AGENT="kimi-k3-7b"

# Output directory suffix for this run
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
OUTPUT_SUFFIX="E4_Kimi_${TIMESTAMP}"

# Create output directory
mkdir -p "output/synthetic_prompt_experiment/results_sandbox_E4_kimi"

echo "=========================================="
echo "E4 Experiment with Kimi-K3-7B"
echo "=========================================="
echo "Timestamp:    ${TIMESTAMP}"
echo "Model:        ${MODEL_AGENT}"
echo "API Key:      ${BAILIAN_API_KEY:0:10}... (set)"
echo "Base URL:     ${BAILIAN_BASE_URL}"
echo "Output dir:   results_sandbox_E4_kimi"
echo "=========================================="

# Run the experiment
nohup python3 -u output/synthetic_prompt_experiment/experiment.py \
    --ablation_mode e4 \
    --model_agent "${MODEL_AGENT}" \
    --defense_method weak \
    --output_suffix "${OUTPUT_SUFFIX}" \
    --resume \
    > "output/synthetic_prompt_experiment/run_e4_kimi_${TIMESTAMP}.log" 2>&1 &

PID=$!
echo "$PID" > "output/synthetic_prompt_experiment/pid_e4_kimi"

echo "[$(date +%T)] E4 Kimi experiment started: PID=$PID"
echo "Log file: output/synthetic_prompt_experiment/run_e4_kimi_${TIMESTAMP}.log"
echo "To monitor: tail -f output/synthetic_prompt_experiment/run_e4_kimi_${TIMESTAMP}.log"
