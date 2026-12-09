#!/usr/bin/env bash
# Grade one run directory. The held-out test is mounted here and only here.
# Usage: scripts/grade.sh runs/<run-dir>
set -euo pipefail
. "$(dirname "$0")/common.sh"
need docker
[ $# -eq 1 ] || die "usage: $0 runs/<run-dir>"
run_dir="$(cd "$1" && pwd)"
[ -f "$run_dir/agent.patch" ] || die "$run_dir has no agent.patch"

docker run --rm --network none --cpus "$CPUS" --memory "$MEMORY" \
  -v "$run_dir":/out \
  -v "$KIT/grader":/grader:ro \
  -v "$KIT/scripts/grade_in_container.sh":/task/grade.sh:ro \
  "$AGENT_IMAGE" bash /task/grade.sh
