#!/usr/bin/env bash
# RUNS trials per harness, alternating which one goes first so API speed drift hits both alike.
set -uo pipefail
. "$(dirname "$0")/common.sh"

for i in $(seq 1 "$RUNS"); do
  if [ $((i % 2)) -eq 1 ]; then order=(freehand claude); else order=(claude freehand); fi
  for h in "${order[@]}"; do
    "$KIT/scripts/run.sh" "$h" "r$i" || echo "run $h r$i failed; continuing"
  done
done
python3 "$KIT/scripts/report.py"
