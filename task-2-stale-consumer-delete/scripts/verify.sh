#!/usr/bin/env bash
# Prove the setup before spending on model calls. No API key needed.
#   1. The held-out test fails on the untouched snapshot.
#   2. It passes with the upstream fix, and the regression tests pass too.
#   3. The agent's network reaches the model API and nothing else.
#   4. The whole pipeline (container, patch capture, grading) works, using the upstream fix as a stand-in.
set -euo pipefail
. "$(dirname "$0")/common.sh"
need docker
fail=0

check() {  # check <run-dir> <python expression over g> <message>
  if python3 -c "import json,sys; g=json.load(open('$1/grade.json')); sys.exit(0 if ($2) else 1)"; then
    echo "   ok: $3"
  else
    echo "   FAILED: $3"; fail=1
  fi
}

echo "== 1. held-out test on the untouched snapshot (expect 0 of 3)"
d="$RUNS_DIR/_verify-base"; rm -rf "$d"; mkdir -p "$d"; chmod 777 "$d"; : > "$d/agent.patch"
"$KIT/scripts/grade.sh" "$d"
check "$d" "g['heldout_runs']==3 and g['heldout_passed']==0" "the bug is present and the test catches it"
check "$d" "g['regression_ok']" "existing tests pass before any change"

echo "== 2. held-out test with the upstream fix (expect 3 of 3)"
d="$RUNS_DIR/_verify-fix"; rm -rf "$d"; mkdir -p "$d"; chmod 777 "$d"; cp "$KIT/grader/reference_fix.patch" "$d/agent.patch"
"$KIT/scripts/grade.sh" "$d"
check "$d" "g['resolved']" "the upstream fix is graded as resolved"

echo "== 3. network lock"
id="verify-$$"; trap 'net_down "$id"' EXIT
net_up "$id"
probe() { docker run --rm --network "abnet-$id" "${proxy_env[@]}" "$AGENT_IMAGE" \
            curl -sS -o /dev/null -m 20 -w '%{http_code}' "$1" >/dev/null 2>&1; }
if probe https://api.anthropic.com/; then echo "   ok: api.anthropic.com is reachable"; else echo "   FAILED: api.anthropic.com is not reachable"; fail=1; fi
if probe https://github.com/; then echo "   FAILED: github.com is reachable"; fail=1; else echo "   ok: github.com is blocked"; fi
if docker run --rm --network "abnet-$id" "$AGENT_IMAGE" curl -sS -o /dev/null -m 10 https://github.com/ >/dev/null 2>&1; then
  echo "   FAILED: direct access without the proxy works"; fail=1
else
  echo "   ok: no direct route out"
fi
net_down "$id"; trap - EXIT

echo "== 4. full pipeline with the stand-in agent"
"$KIT/scripts/run.sh" selftest verify
d="$(ls -d "$RUNS_DIR"/selftest-*-verify | tail -1)"
expected="$(grep -E '^diff --git a/' "$KIT/grader/reference_fix.patch" | sed -E 's#^diff --git a/([^ ]+) .*#\1#' | sort | paste -sd, -)"
check "$d" "g['resolved'] and ','.join(sorted(g['source_files_changed']))=='$expected'" "patch captured and graded end to end"

[ "$fail" = "0" ] && echo "All checks passed. Next: scripts/smoke.sh, then scripts/run_all.sh" || die "some checks failed"
