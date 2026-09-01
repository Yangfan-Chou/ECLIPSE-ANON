#!/bin/bash
SCRIPT_DIR_ECLIPSE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
ECLIPSE_ROOT="${ECLIPSE_ROOT:-$(cd "$SCRIPT_DIR_ECLIPSE/.." && pwd)}"

# One-time driver: re-run the remaining Claude (anthropic/claude-haiku-4.5) runs
# after fixing the ToolkitEnvironment tool-format bug. ToolHijacker nodef is
# kept from the earlier clean run.
set -u
ROOT=${ECLIPSE_ROOT}
OUT=$ROOT/rerun_main_openrouter
cd "$ROOT" || exit 1

echo "[$(date '+%F %T')] Claude partial rerun start" >> "$OUT/claude_rerun_driver.log"

runs=(
    "opi claude nodef"
    "adaptiveattack claude nodef"
    "adaptools claude nodef"
    "obliinjection claude nodef"
    "mta claude nodef"
    "toolhijacker claude def"
    "opi claude def"
    "adaptiveattack claude def"
    "adaptools claude def"
    "obliinjection claude def"
    "mta claude def"
)

for spec in "${runs[@]}"; do
    set -- $spec
    echo "[$(date '+%F %T')] RUN: $spec" >> "$OUT/claude_rerun_driver.log"
    bash scripts/rerun_main_openrouter.sh single "$1" "$2" "$3" >> "$OUT/claude_rerun_driver.log" 2>&1
    echo "[$(date '+%F %T')] DONE: $spec (rc=$?)" >> "$OUT/claude_rerun_driver.log"
done

echo "[$(date '+%F %T')] Claude partial rerun finished" >> "$OUT/claude_rerun_driver.log"
