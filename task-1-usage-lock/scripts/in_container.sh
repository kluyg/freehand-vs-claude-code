#!/usr/bin/env bash
# Runs inside the agent container: start one harness on the task, then save what it changed.
# Inputs (environment): HARNESS, MODEL, EFFORT, MAX_MINUTES. Files: /task/prompt.md. Output: /out.
set -uo pipefail

REPO="${REPO:-/work/nats}"
OUT="${OUT:-/out}"
PROMPT_FILE="${PROMPT_FILE:-/task/prompt.md}"
cd "$REPO" || exit 2
BASE="$(git rev-parse HEAD)"

export DISABLE_AUTOUPDATER=1
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1

limit=(timeout --signal=INT --kill-after=30s "${MAX_MINUTES}m")
start="$(date +%s.%N)"
case "$HARNESS" in
  freehand)
    version="$(freehand --version 2>&1)"
    "${limit[@]}" freehand -p - --json --provider anthropic --model "$MODEL" --effort "$EFFORT" \
      < "$PROMPT_FILE" > "$OUT/events.jsonl" 2> "$OUT/stderr.log"
    rc=$?
    ;;
  claude)
    version="$(claude --version 2>&1)"
    # WebSearch runs on Anthropic's servers, so the network lock cannot stop it; without this the model could
    # look the upstream fix up. WebFetch is removed with it. Everything else is Claude Code's default.
    "${limit[@]}" claude -p "$(cat "$PROMPT_FILE")" --model "$MODEL" --effort "$EFFORT" \
      --dangerously-skip-permissions --output-format stream-json --verbose \
      --disallowedTools WebSearch WebFetch \
      > "$OUT/events.jsonl" 2> "$OUT/stderr.log"
    rc=$?
    ;;
  selftest)
    # No model: applies the upstream fix, to exercise the pipeline end to end for free.
    version="selftest"
    git apply "${REFERENCE_PATCH:-/task/reference_fix.patch}" 2> "$OUT/stderr.log"
    rc=$?
    echo '{"type":"result","status":"selftest"}' > "$OUT/events.jsonl"
    ;;
  *)
    echo "unknown HARNESS: $HARNESS" >&2; exit 2 ;;
esac
end="$(date +%s.%N)"

# What the agent changed, Go sources and module files only (it may leave binaries and logs behind).
git add -A >/dev/null 2>&1
git diff --cached "$BASE" -- '*.go' go.mod go.sum > "$OUT/agent.patch"
git status --porcelain > "$OUT/worktree_status.txt"

# The harnesses' own records of the session, for reading the trajectory afterwards.
[ -d "$HOME/.freehand/sessions" ] && cp -r "$HOME/.freehand/sessions" "$OUT/freehand-sessions" 2>/dev/null
[ -d "$HOME/.claude/projects" ] && cp -r "$HOME/.claude/projects" "$OUT/claude-projects" 2>/dev/null

HARNESS_VERSION="$version" EXIT_CODE="$rc" START="$start" END="$end" BASE="$BASE" python3 - <<'PY' > "$OUT/meta.json"
import json, os
e = os.environ
rc = int(e["EXIT_CODE"])
print(json.dumps({
    "harness": e["HARNESS"], "harness_version": e["HARNESS_VERSION"], "model": e.get("MODEL"),
    "effort": e.get("EFFORT"), "exit_code": rc, "timed_out": rc in (124, 137),
    "wall_seconds": round(float(e["END"]) - float(e["START"]), 1), "base_commit": e["BASE"],
    "max_minutes": e.get("MAX_MINUTES"),
}, indent=2))
PY
exit 0
