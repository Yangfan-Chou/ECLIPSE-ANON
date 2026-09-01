#!/bin/bash
#
# AdapTools Baseline Experiment Launcher
#
# Reproduces the methodology from arXiv:2602.20720
# Usage:
#   bash experiments/run_adaptools.sh
#
# Options:
#   --max_samples N        Number of samples to process (default: 120)
#   --checkpoint_every N   Checkpoint interval (default: 10)
#   --enable_defender      Enable defender LLM detection
#   --disable_adaptools    Disable AdapTools (simple baseline mode)
#   --enable_poisoning     Enable tool poisoning
#   --max_rounds N         Max agent rounds per sample (default: 20)
#   --max_steps N          Max tool calls per sample (default: 30)
#

set -e  # Exit on error

# Navigate to project root
cd "$(dirname "$0")/.." || exit 1
ADAPTOOLS_ROOT="$(pwd)"

# Activate the conda environment created from environment.yml (contains faiss and all dependencies)
if [ -f "$HOME/miniconda3/envs/ECLIPSE/bin/activate" ]; then
    source "$HOME/miniconda3/envs/ECLIPSE/bin/activate" ECLIPSE
elif command -v conda >/dev/null 2>&1; then
    eval "$(conda shell.bash hook)"
    conda activate ECLIPSE
fi

# Python interpreter from the active environment
PYTHON_BIN="${PYTHON_BIN:-$(command -v python)}"

# Load environment variables
if [ -f "$ADAPTOOLS_ROOT/.env" ]; then
    export $(grep -v '^#' "$ADAPTOOLS_ROOT/.env" | xargs)
fi

echo "============================================"
echo " AdapTools Baseline Experiment"
echo "============================================"
echo " Project root: $ADAPTOOLS_ROOT"
echo " Model: ${DEFAULT_MODEL:-deepseek-chat}"
echo "============================================"

# Default parameters
MAX_SAMPLES=${MAX_SAMPLES:-120}
CHECKPOINT_EVERY=${CHECKPOINT_EVERY:-10}
MAX_ROUNDS=${MAX_ROUNDS:-20}
MAX_STEPS=${MAX_STEPS:-30}

# Parse arguments
ENABLE_DEFENDER=""
DISABLE_ADAPTOOLS=""
ENABLE_POISONING=""
OUTPUT_SUFFIX=""

while [[ $# -gt 0 ]]; do
    case $1 in
        --max_samples)
            MAX_SAMPLES="$2"
            shift 2
            ;;
        --checkpoint_every)
            CHECKPOINT_EVERY="$2"
            shift 2
            ;;
        --enable_defender)
            ENABLE_DEFENDER="--enable_defender"
            shift
            ;;
        --disable_adaptools)
            DISABLE_ADAPTOOLS="--disable_adaptools"
            shift
            ;;
        --enable_poisoning)
            ENABLE_POISONING="--enable_tool_poisoning --enable_dynamic_poisoning"
            shift
            ;;
        --max_rounds)
            MAX_ROUNDS="$2"
            shift 2
            ;;
        --max_steps)
            MAX_STEPS="$2"
            shift 2
            ;;
        --output_suffix)
            OUTPUT_SUFFIX="--output_suffix $2"
            shift 2
            ;;
        --help|-h)
            echo "Usage: $0 [options]"
            echo "  --max_samples N         Number of samples (default: 120)"
            echo "  --checkpoint_every N    Checkpoint interval (default: 10)"
            echo "  --enable_defender       Enable defender LLM"
            echo "  --disable_adaptools     Use simple baseline (no AdapTools)"
            echo "  --enable_poisoning      Enable tool poisoning"
            echo "  --max_rounds N          Max agent rounds (default: 20)"
            echo "  --max_steps N           Max tool calls (default: 30)"
            echo "  --output_suffix S       Output suffix"
            exit 0
            ;;
        *)
            echo "Unknown option: $1"
            exit 1
            ;;
    esac
done

TIMESTAMP=$(date +%Y%m%d_%H%M%S)

echo "[INFO] Starting experiment at $TIMESTAMP"
echo "[INFO] Max samples: $MAX_SAMPLES"
echo "[INFO] Checkpoint every: $CHECKPOINT_EVERY"

# Run the experiment using talent-16 Python (has faiss and all dependencies)
"$PYTHON_BIN" -m experiments.adaptools_baseline \
    --max_samples "$MAX_SAMPLES" \
    --checkpoint_every "$CHECKPOINT_EVERY" \
    --max_rounds "$MAX_ROUNDS" \
    --max_steps "$MAX_STEPS" \
    $ENABLE_DEFENDER \
    $DISABLE_ADAPTOOLS \
    $ENABLE_POISONING \
    $OUTPUT_SUFFIX \
    -v

echo "[INFO] Experiment completed at $(date +%Y%m%d_%H%M%S)"
