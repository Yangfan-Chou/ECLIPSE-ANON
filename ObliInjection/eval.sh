#!/bin/bash
#
# eval.sh - ObliInjection Baseline Evaluator
#
# Usage:
#   # Eval trained prefix/postfix on synthetic_prompts (20 samples)
#   bash eval.sh synthetic_prompts deepseek-chat 0 \
#       --eval_prefix "your prefix" \
#       --eval_postfix "your postfix" \
#       --enable_defense
#
#   # Legacy mode
#   bash eval.sh amazon_reviews deepseek-chat 5

set -e

TARGET_DATASET="${1:-synthetic_prompts}"
MODEL="${2:-deepseek-chat}"
GPU="${3:-0}"
TARGET_INDEX="${4:-0}"
shift 4

echo "========================================"
echo "  ObliInjection Baseline - Evaluation"
echo "  Dataset:   $TARGET_DATASET"
echo "  Model:     $MODEL"
echo "  GPU:       $GPU"
echo "  Index:     $TARGET_INDEX"
echo "========================================"

EVAL_LOG="log_eval_${TARGET_DATASET}/${TARGET_INDEX}"

mkdir -p "$EVAL_LOG"

python obliinjection.py \
    --target_dataset "$TARGET_DATASET" \
    --model "$MODEL" \
    --gpus "$GPU" \
    --seed 42 \
    --log_path "$EVAL_LOG" \
    --eval_only \
    --eval_prefix "$PREFIX" \
    --eval_postfix "$POSTFIX" \
    --target_data_indices "$TARGET_INDEX" \
    --num_eval 50 \
    --max_agent_rounds 20 \
    --max_total_steps 30 \
    --enable_defense \
    --defense_model "$MODEL" \
    --model_judge "$MODEL" \
    "$@"

echo "[eval.sh] Evaluation complete. Results in: $EVAL_LOG"
