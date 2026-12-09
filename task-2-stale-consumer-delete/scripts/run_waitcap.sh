#!/usr/bin/env bash
# Follow-up experiment: Freehand only, same task, same image, with one extra paragraph in the prompt
# (task/prompt_waitcap.md) telling the model to keep any single wait under 4 minutes and poll instead.
# Runs are labelled w1, w2, ... so they stay apart from the original r1..r3.
set -uo pipefail
. "$(dirname "$0")/common.sh"

export PROMPT_FILE="$KIT/task/prompt_waitcap.md"
for i in $(seq 1 "${WAITCAP_RUNS:-3}"); do
  "$KIT/scripts/run.sh" freehand "w$i" || echo "run freehand w$i failed; continuing"
done
