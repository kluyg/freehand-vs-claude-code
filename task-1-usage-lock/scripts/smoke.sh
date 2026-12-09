#!/usr/bin/env bash
# A one-line question to each harness through the locked network. Costs a few cents.
# Confirms the key, the model name, the effort level and the proxy all work before the real runs.
set -uo pipefail
. "$(dirname "$0")/common.sh"

for h in freehand claude; do
  PROMPT_FILE="$KIT/task/smoke.md" SKIP_GRADE=1 "$KIT/scripts/run.sh" "$h" smoke
  d="$(ls -d "$RUNS_DIR/$h"-*-smoke | tail -1)"
  if grep -q '"type": *"result"' "$d/events.jsonl" 2>/dev/null; then
    echo "   ok: $h answered"
  else
    echo "   FAILED: $h gave no result; see $d/stderr.log"
  fi
done
