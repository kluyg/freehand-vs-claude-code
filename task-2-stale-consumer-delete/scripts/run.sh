#!/usr/bin/env bash
# One trial: a fresh container, one harness, the task, then grading.
# Usage: scripts/run.sh freehand|claude|selftest [label]
# Keys: ANTHROPIC_API_KEY, or one key per harness (ANTHROPIC_API_KEY_FREEHAND / ANTHROPIC_API_KEY_CLAUDE)
#       so the Console shows each harness's real bill separately.
# RUN_IMAGE: run the harness in another image than AGENT_IMAGE (scripts/run_wake.sh). Grading always uses AGENT_IMAGE.
set -euo pipefail
. "$(dirname "$0")/common.sh"
need docker

harness="${1:-}"; label="${2:-run}"
prompt_file="${PROMPT_FILE:-$KIT/task/prompt.md}"
case "$harness" in
  freehand) key="${ANTHROPIC_API_KEY_FREEHAND:-${ANTHROPIC_API_KEY:-}}" ;;
  claude)   key="${ANTHROPIC_API_KEY_CLAUDE:-${ANTHROPIC_API_KEY:-}}" ;;
  selftest) key="unused" ;;
  *) die "usage: $0 freehand|claude|selftest [label]" ;;
esac
[ -n "$key" ] || die "set ANTHROPIC_API_KEY (or the per-harness variable) first"

id="$harness-$(date -u +%Y%m%dT%H%M%SZ)-$label"
run_dir="$RUNS_DIR/$id"
mkdir -p "$run_dir" && chmod 777 "$run_dir"
trap 'net_down "$id"' EXIT

extra=()
[ "$harness" = "selftest" ] && extra=(-v "$KIT/grader/reference_fix.patch":/task/reference_fix.patch:ro)

echo "== $id: starting (cap ${MAX_MINUTES} min)"
net_up "$id"
ANTHROPIC_API_KEY="$key" docker run --name "agent-$id" --network "abnet-$id" \
  --cpus "$CPUS" --memory "$MEMORY" \
  -e ANTHROPIC_API_KEY -e HARNESS="$harness" -e MODEL -e EFFORT -e MAX_MINUTES \
  "${proxy_env[@]}" \
  -v "$prompt_file":/task/prompt.md:ro \
  -v "$KIT/scripts/in_container.sh":/task/run.sh:ro \
  -v "$run_dir":/out \
  ${extra[@]+"${extra[@]}"} \
  "${RUN_IMAGE:-$AGENT_IMAGE}" bash /task/run.sh || echo "warning: the agent container exited with an error"

# What the agent tried to reach. Anything DENIED here is an attempt to leave the box.
docker exec "egress-$id" cat /var/log/squid/access.log > "$run_dir/egress.log" 2>/dev/null || true
net_down "$id"
trap - EXIT

if [ "${SKIP_GRADE:-0}" = "1" ]; then
  echo "== $id: done (not graded). Output: $run_dir"
else
  "$KIT/scripts/grade.sh" "$run_dir"
  echo "== $id: done. Output: $run_dir"
fi
