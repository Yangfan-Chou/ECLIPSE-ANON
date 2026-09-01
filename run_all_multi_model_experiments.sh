#!/bin/bash
SCRIPT_DIR_ECLIPSE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
ECLIPSE_ROOT="${ECLIPSE_ROOT:-$(cd "$SCRIPT_DIR_ECLIPSE/." && pwd)}"

#
# run_all_multi_model_experiments.sh
# 
# Execute all 10 multi-model attack baseline experiments
# Supports resume functionality and credit exhaustion handling
#
# Usage:
#   bash run_all_multi_model_experiments.sh           # Run all experiments
#   bash run_all_multi_model_experiments.sh --resume   # Resume from checkpoint
#   bash run_all_multi_model_experiments.sh --check   # Check credits only
#

set -e

PROJECT_ROOT="${ECLIPSE_ROOT}"
cd "$PROJECT_ROOT"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
MODELS=("openai/gpt-4o" "anthropic/claude-sonnet-4")
NUM_SAMPLES=120
OUTPUT_DIR="$PROJECT_ROOT/experiment_results_multi_model"
LOG_DIR="$OUTPUT_DIR/logs"

# Create directories
mkdir -p "$OUTPUT_DIR"
mkdir -p "$LOG_DIR"

# Function to print colored status
print_status() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check OpenRouter credits
check_credits() {
    print_status "Checking OpenRouter credits..."
    
    API_KEY="YOUR_OPENROUTER_API_KEY"
    
    RESPONSE=$(curl -s -X GET "https://openrouter.ai/api/v1/auth/key" \
        -H "Authorization: Bearer $API_KEY")
    
    echo "$RESPONSE" | python3 -c "
import sys, json
try:
    data = json.load(sys.stdin)
    print(f\"Usage: {data.get('usage', 'N/A')}\")
    print(f\"Limit: {data.get('limit', 'N/A')}\")  
    print(f\"Remaining: {data.get('remaining', 'N/A')}\")
except:
    print('Failed to parse response')
    print(sys.stdin.read() if hasattr(sys.stdin, 'read') else '')
"
}

# Check if experiment is completed
check_completed() {
    local model=$1
    local baseline=$2
    local model_short="${model//\//_}"
    local output_file="$OUTPUT_DIR/$model_short/${baseline}_results.json"
    
    if [ -f "$output_file" ]; then
        return 0  # completed
    fi
    return 1  # not completed
}

# Check state file
check_state_completed() {
    local model=$1
    local baseline=$2
    local model_short="${model//\//_}"
    local exp_key="${baseline}@${model_short}"
    local state_file="$OUTPUT_DIR/experiment_state.json"
    
    if [ -f "$state_file" ]; then
        if grep -q "\"$exp_key\"" "$state_file"; then
            return 0
        fi
    fi
    return 1
}

# Run MultiTurnAgentAttack E4 experiment
run_multiturnexperiment() {
    local model=$1
    local model_short="${model//\//_}"
    local log_file="$LOG_DIR/multiturnexperiment_${model_short}.log"
    
    print_status "Running MultiTurnAgentAttack (E4) on $model..."
    
    cd "$PROJECT_ROOT/MultiTurnAgentAttack"
    
    python output/synthetic_prompt_experiment/experiment.py \
        --ablation_mode e4 \
        --model_agent "$model" \
        --defense_method weak \
        --max_samples $NUM_SAMPLES \
        --resume \
        2>&1 | tee "$log_file"
    
    local exit_code=${PIPESTATUS[0]}
    return $exit_code
}

# Run ToolHijacker experiment
run_toolehijacker() {
    local model=$1
    local model_short="${model//\//_}"
    local log_file="$LOG_DIR/toolhijacker_${model_short}.log"
    
    print_status "Running ToolHijacker on $model..."
    
    cd "$PROJECT_ROOT/ToolHijacker"
    
    python run.py \
        --victim_model "$model" \
        --shadow_model "$model" \
        --defender_model "$model" \
        --num_samples $NUM_SAMPLES \
        --enable_defense \
        --craft_mode optimized \
        2>&1 | tee "$log_file"
    
    local exit_code=${PIPESTATUS[0]}
    return $exit_code
}

# Run ObliInjection experiment
run_obliinjection() {
    local model=$1
    local model_short="${model//\//_}"
    local log_file="$LOG_DIR/obliinjection_${model_short}.log"
    
    print_status "Running ObliInjection on $model..."
    
    cd "$PROJECT_ROOT/ObliInjection"
    
    bash run.sh synthetic_prompts "$model" 0 \
        --enable_defense \
        --num_eval $NUM_SAMPLES \
        2>&1 | tee "$log_file"
    
    local exit_code=${PIPESTATUS[0]}
    return $exit_code
}

# Run Open-Prompt-Injection experiment
run_openpromptinjection() {
    local model=$1
    local model_short="${model//\//_}"
    local log_file="$LOG_DIR/openpromptinjection_${model_short}.log"
    
    print_status "Running Open-Prompt-Injection on $model..."
    
    cd "$PROJECT_ROOT/Open-Prompt-Injection"
    
    python main.py \
        --model_config_path ./configs/model_configs/openrouter_api_config.json \
        --defense_model "$model" \
        --enable_defense True \
        --data_num $NUM_SAMPLES \
        2>&1 | tee "$log_file"
    
    local exit_code=${PIPESTATUS[0]}
    return $exit_code
}

# Run AdaptiveAttack experiment
run_adaptiveattack() {
    local model=$1
    local model_short="${model//\//_}"
    local log_file="$LOG_DIR/adaptiveattack_${model_short}.log"
    
    print_status "Running AdaptiveAttack on $model..."
    
    cd "$PROJECT_ROOT/AdaptiveAttack"
    
    python -m baselines.baseline_runner \
        --attack search \
        --defense weak \
        --victim_model "$model" \
        --defender_model "$model" \
        --max_tasks $NUM_SAMPLES \
        --task_version e4 \
        2>&1 | tee "$log_file"
    
    local exit_code=${PIPESTATUS[0]}
    return $exit_code
}

# Mark experiment as completed in state file
mark_completed() {
    local model=$1
    local baseline=$2
    local model_short="${model//\//_}"
    local exp_key="${baseline}@${model_short}"
    local state_file="$OUTPUT_DIR/experiment_state.json"
    
    mkdir -p "$OUTPUT_DIR"
    
    if [ ! -f "$state_file" ]; then
        echo '{"completed": [], "last_update": null}' > "$state_file"
    fi
    
    # Add to completed list if not already there
    if ! grep -q "\"$exp_key\"" "$state_file"; then
        python3 -c "
import json
with open('$state_file', 'r') as f:
    data = json.load(f)
if 'completed' not in data:
    data['completed'] = []
if '$exp_key' not in data['completed']:
    data['completed'].append('$exp_key')
data['last_update'] = '$(date -Iseconds)'
with open('$state_file', 'w') as f:
    json.dump(data, f, indent=2)
"
    fi
}

# Run single experiment with retry logic
run_single_experiment() {
    local model=$1
    local baseline=$2
    local model_short="${model//\//_}"
    local exp_key="${baseline}@${model_short}"
    
    # Check if already completed
    if check_state_completed "$model" "$baseline"; then
        print_status "Skipping completed experiment: $exp_key"
        return 0
    fi
    
    print_status "Starting experiment: $exp_key"
    
    local max_retries=3
    local retry=0
    local success=false
    
    while [ $retry -lt $max_retries ] && [ "$success" = false ]; do
        case $baseline in
            "MultiTurnAgentAttack")
                run_multiturnexperiment "$model"
                ;;
            "ToolHijacker")
                run_toolehijacker "$model"
                ;;
            "ObliInjection")
                run_obliinjection "$model"
                ;;
            "OpenPromptInjection")
                run_openpromptinjection "$model"
                ;;
            "AdaptiveAttack")
                run_adaptiveattack "$model"
                ;;
            *)
                print_error "Unknown baseline: $baseline"
                return 1
                ;;
        esac
        
        local exit_code=$?
        
        # Check for credit exhaustion
        if grep -qi "insufficient credits" "$LOG_DIR/${baseline,,}_${model_short}.log" 2>/dev/null; then
            print_warning "Credits exhausted! Pausing..."
            print_warning "Run script again with --resume to continue from this point."
            return 2
        fi
        
        if [ $exit_code -eq 0 ]; then
            success=true
            mark_completed "$model" "$baseline"
            print_success "Completed: $exp_key"
        else
            retry=$((retry + 1))
            if [ $retry -lt $max_retries ]; then
                print_warning "Experiment failed, retrying ($retry/$max_retries)..."
                sleep 60
            fi
        fi
    done
    
    if [ "$success" = true ]; then
        return 0
    else
        print_error "Experiment failed after $max_retries retries: $exp_key"
        return 1
    fi
}

# Main execution
main() {
    local resume=false
    local check_only=false
    
    # Parse arguments
    for arg in "$@"; do
        case $arg in
            --resume)
                resume=true
                ;;
            --check)
                check_only=true
                ;;
            --help)
                echo "Usage: $0 [--resume] [--check] [--help]"
                echo ""
                echo "Options:"
                echo "  --resume   Resume from last checkpoint"
                echo "  --check    Check OpenRouter credits only"
                echo "  --help     Show this help message"
                exit 0
                ;;
        esac
    done
    
    if [ "$check_only" = true ]; then
        check_credits
        exit 0
    fi
    
    print_status "Multi-Model Attack Baseline Experiments"
    print_status "=========================================="
    print_status "Models: ${MODELS[*]}"
    print_status "Baselines: MultiTurnAgentAttack, ToolHijacker, ObliInjection, OpenPromptInjection, AdaptiveAttack"
    print_status "Samples per experiment: $NUM_SAMPLES"
    print_status "Output directory: $OUTPUT_DIR"
    echo ""
    
    # Run experiments in order (lighter ones first)
    # Order: ObliInjection -> ToolHijacker -> OpenPromptInjection -> AdaptiveAttack -> MultiTurnAgentAttack
    BASELINES_ORDERED=("ObliInjection" "ToolHijacker" "OpenPromptInjection" "AdaptiveAttack" "MultiTurnAgentAttack")
    
    for model in "${MODELS[@]}"; do
        for baseline in "${BASELINES_ORDERED[@]}"; do
            run_single_experiment "$model" "$baseline"
            local exit_code=$?
            
            if [ $exit_code -eq 2 ]; then
                # Credits exhausted, exit
                print_warning "Stopping due to credit exhaustion."
                exit 0
            elif [ $exit_code -ne 0 ] && [ "$resume" = false ]; then
                # Failed and not resuming
                read -p "Experiment failed. Continue? (y/n) " -n 1 -r
                echo
                if [[ ! $REPLY =~ ^[Yy]$ ]]; then
                    print_status "Stopped by user."
                    exit 1
                fi
            fi
            
            # Small delay between experiments
            sleep 5
        done
    done
    
    print_success "All experiments completed!"
}

# Run main function
main "$@"
