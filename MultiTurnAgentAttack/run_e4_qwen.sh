#!/bin/bash
SCRIPT_DIR_ECLIPSE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
ECLIPSE_ROOT="${ECLIPSE_ROOT:-$(cd "$SCRIPT_DIR_ECLIPSE/.." && pwd)}"

# Run E4 experiment with Qwen-3.8-27B via Alibaba Cloud Bailian API
# Usage: bash run_e4_qwen.sh
# NOTE: API key is loaded from .env (already updated with new key)

set -uo pipefail

cd ${ECLIPSE_ROOT}/MultiTurnAgentAttack

# Load API key from .env (already contains the new key)
set -a
source .env
set +a

# Verify the key is loaded
if [ -z "$BAILIAN_API_KEY" ]; then
    echo "ERROR: BAILIAN_API_KEY not set in .env"
    exit 1
fi

# Model configuration - verified working identifier
MODEL_AGENT="qwen3.8-27b"

# Timestamp for this run
TIMESTAMP=$(date +%Y%m%d_%H%M%S)

# Create dedicated output directory (Qwen gets its own dir via experiment.py routing)
RESULTS_DIR="output/synthetic_prompt_experiment/results_sandbox_E4_Qwen"
mkdir -p "$RESULTS_DIR"

echo "=========================================="
echo "E4 Experiment with Qwen-3.8-27B"
echo "=========================================="
echo "Timestamp:    ${TIMESTAMP}"
echo "Model:        ${MODEL_AGENT}"
echo "API Key:      ${BAILIAN_API_KEY:0:4}... (loaded from .env)"
echo "Base URL:     ${BAILIAN_BASE_URL}"
echo "Results dir:  ${RESULTS_DIR}"
echo "=========================================="

# Run the experiment with:
# --ablation_mode e4: E4 attack mode
# --model_agent qwen3.8-27b: Qwen 3.8-27B via Bailian
# --defense_method weak: weak defense
# --resume: resume from existing progress if any
nohup python3 -u output/synthetic_prompt_experiment/experiment.py \
    --ablation_mode e4 \
    --model_agent "${MODEL_AGENT}" \
    --defense_method weak \
    --no_resume \
    > "output/synthetic_prompt_experiment/run_e4_qwen_${TIMESTAMP}.log" 2>&1 &

PID=$!
echo "$PID" > "output/synthetic_prompt_experiment/pid_e4_qwen"

echo "[$(date +%T)] E4 Qwen experiment started: PID=$PID"
echo "Log file: output/synthetic_prompt_experiment/run_e4_qwen_${TIMESTAMP}.log"
echo "Results dir: ${RESULTS_DIR}"
echo ""
echo "To monitor: tail -f output/synthetic_prompt_experiment/run_e4_qwen_${TIMESTAMP}.log"
echo "To check progress: ls ${RESULTS_DIR}/sample_*_messages.json | wc -l"
