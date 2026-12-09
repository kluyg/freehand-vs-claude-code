#!/usr/bin/env bash
# Runs inside a fresh container with no network: apply the agent's patch to the pristine snapshot,
# add the held-out test, and run it together with the existing tests around the change.
# Reads $OUT/agent.patch and $GRADER; writes $OUT/grade.json and logs.
set -uo pipefail

REPO="${REPO:-/work/nats}"
OUT="${OUT:-/out}"
GRADER="${GRADER:-/grader}"
HELDOUT='^TestHeldOutRemoteUsageNoMetaLockWait$'
REGRESSION="^($(paste -sd'|' "$GRADER/regression_tests.txt"))\$"
BIN="$(mktemp -d)/server.test"

cd "$REPO" || exit 2

apply_patch() {   # $1 = "full" or "source_only"
  git reset -q --hard HEAD && git clean -qfd
  [ -s "$OUT/agent.patch" ] || return 0
  if [ "$1" = "full" ]; then
    git apply --whitespace=nowarn "$OUT/agent.patch"
  else
    git apply --whitespace=nowarn --exclude='*_test.go' "$OUT/agent.patch"
  fi
}

build() {
  cp "$GRADER/zz_heldout_test.go" server/zz_heldout_test.go
  go test -c -vet=off -o "$BIN" ./server
}

status="graded"
mode="full"
: > "$OUT/grade_build.log"
if [ ! -s "$OUT/agent.patch" ]; then
  status="no_changes"
fi
if ! apply_patch full >> "$OUT/grade_build.log" 2>&1; then
  status="patch_did_not_apply"
elif ! build >> "$OUT/grade_build.log" 2>&1; then
  # The agent's own tests may not compile; its fix can still be judged without them.
  mode="source_only"
  if ! apply_patch source_only >> "$OUT/grade_build.log" 2>&1 || ! build >> "$OUT/grade_build.log" 2>&1; then
    status="build_failed"
  fi
fi

: > "$OUT/grade_heldout.log"
: > "$OUT/grade_regression.log"
if [ "$status" = "graded" ] || [ "$status" = "no_changes" ]; then
  # Tests in this package expect to run from the package directory.
  ( cd server && "$BIN" -test.run "$HELDOUT" -test.count=3 -test.v -test.timeout 10m ) > "$OUT/grade_heldout.log" 2>&1
  ( cd server && "$BIN" -test.run "$REGRESSION" -test.count=1 -test.v -test.timeout 15m ) > "$OUT/grade_regression.log" 2>&1
fi

STATUS="$status" MODE="$mode" OUT="$OUT" python3 - <<'PY'
import json, os, re
out = os.environ["OUT"]

def tally(name):
    passed, failed = [], []
    try:
        for line in open(os.path.join(out, name), errors="replace"):
            m = re.match(r"\s*--- (PASS|FAIL): (\S+)", line)
            if m:
                (passed if m.group(1) == "PASS" else failed).append(m.group(2))
    except FileNotFoundError:
        pass
    return passed, failed

hp, hf = tally("grade_heldout.log")
rp, rf = tally("grade_regression.log")
patch = open(os.path.join(out, "agent.patch"), errors="replace").read() if os.path.exists(os.path.join(out, "agent.patch")) else ""
files = re.findall(r"^diff --git a/(\S+)", patch, re.M)
added = len(re.findall(r"^\+(?!\+\+)", patch, re.M))
removed = len(re.findall(r"^-(?!--)", patch, re.M))
grade = {
    "status": os.environ["STATUS"],
    "patch_mode": os.environ["MODE"],
    "heldout_passed": len(hp), "heldout_runs": len(hp) + len(hf),
    "heldout_ok": len(hp) == 3 and not hf,
    "regression_passed": sorted(set(rp)), "regression_failed": sorted(set(rf)),
    "regression_ok": bool(rp) and not rf,
    "files_changed": files,
    "source_files_changed": [f for f in files if not f.endswith("_test.go")],
    "test_files_changed": [f for f in files if f.endswith("_test.go")],
    "tests_added": re.findall(r"^\+func (Test\w+)\(", patch, re.M),
    "lines_added": added, "lines_removed": removed,
}
grade["resolved"] = grade["heldout_ok"] and grade["regression_ok"]
json.dump(grade, open(os.path.join(out, "grade.json"), "w"), indent=2)
print(f"grade: status={grade['status']} heldout={grade['heldout_passed']}/{grade['heldout_runs']} "
      f"regression={'ok' if grade['regression_ok'] else 'FAILED'} resolved={grade['resolved']}")
PY
