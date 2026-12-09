#!/usr/bin/env bash
# Runs inside a fresh container with no network: apply the agent's patch to the pristine snapshot,
# add the held-out test, and run it together with the existing tests around the change.
# Reads $OUT/agent.patch and $GRADER; writes $OUT/grade.json and logs.
set -uo pipefail

REPO="${REPO:-/work/nats}"
OUT="${OUT:-/out}"
GRADER="${GRADER:-/grader}"
HELDOUT_NAME="$(tr -d '[:space:]' < "$GRADER/heldout_name.txt")"
HELDOUT="^${HELDOUT_NAME}\$"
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
: > "$OUT/grade_regression_retry.log"
if [ "$status" = "graded" ] || [ "$status" = "no_changes" ]; then
  # Tests in this package expect to run from the package directory.
  ( cd server && "$BIN" -test.run "$HELDOUT" -test.count=3 -test.v -test.timeout 15m ) > "$OUT/grade_heldout.log" 2>&1
  ( cd server && "$BIN" -test.run "$REGRESSION" -test.count=1 -test.v -test.timeout 20m ) > "$OUT/grade_regression.log" 2>&1
  # Cluster tests can be flaky. A regression test counts as failed only if it also fails twice more.
  failed="$(grep -E '^--- FAIL: ' "$OUT/grade_regression.log" | awk '{print $3}' | sort -u | paste -sd'|' -)"
  if [ -n "$failed" ]; then
    ( cd server && "$BIN" -test.run "^(${failed})\$" -test.count=2 -test.v -test.timeout 20m ) > "$OUT/grade_regression_retry.log" 2>&1
  fi
fi

STATUS="$status" MODE="$mode" OUT="$OUT" HELDOUT_NAME="$HELDOUT_NAME" python3 - <<'PY'
import collections, json, os, re
out = os.environ["OUT"]
name = os.environ["HELDOUT_NAME"]

def results(fname):
    """(top-level, subtests): each a list of (PASS|FAIL, test name)."""
    top, sub = [], []
    try:
        for line in open(os.path.join(out, fname), errors="replace"):
            m = re.match(r"(\s*)--- (PASS|FAIL): (\S+)", line)
            if m:
                (sub if m.group(1) else top).append((m.group(2), m.group(3)))
    except FileNotFoundError:
        pass
    return top, sub

h_top, h_sub = results("grade_heldout.log")
h_pass = sum(1 for r, _ in h_top if r == "PASS")
sub_runs = collections.defaultdict(list)
for r, n in h_sub:
    sub_runs[n.split("/", 1)[1] if "/" in n else n].append(r)
sub_ok = sorted(n for n, rs in sub_runs.items() if all(r == "PASS" for r in rs))
sub_bad = sorted(n for n, rs in sub_runs.items() if any(r == "FAIL" for r in rs))

r_top, _ = results("grade_regression.log")
retry_top, _ = results("grade_regression_retry.log")
first_fail = sorted({n for r, n in r_top if r == "FAIL"})
retry_pass = {n for r, n in retry_top if r == "PASS"}
r_failed = [n for n in first_fail if n not in retry_pass]       # failed every time
r_flaky = [n for n in first_fail if n in retry_pass]            # failed once, passed on retry
r_passed = sorted({n for r, n in r_top if r == "PASS"} | set(r_flaky))

patch_path = os.path.join(out, "agent.patch")
patch = open(patch_path, errors="replace").read() if os.path.exists(patch_path) else ""
files = re.findall(r"^diff --git a/(\S+)", patch, re.M)
grade = {
    "status": os.environ["STATUS"],
    "patch_mode": os.environ["MODE"],
    "heldout_test": name,
    "heldout_passed": h_pass, "heldout_runs": len(h_top),
    "heldout_ok": h_pass == 3 and len(h_top) == 3,
    "heldout_subtests_total": len(sub_runs),
    "heldout_subtests_ok": len(sub_ok),
    "heldout_subtests_failing": sub_bad,
    "regression_passed": r_passed, "regression_failed": r_failed, "regression_flaky": r_flaky,
    "regression_ok": bool(r_passed) and not r_failed,
    "files_changed": files,
    "source_files_changed": [f for f in files if not f.endswith("_test.go")],
    "test_files_changed": [f for f in files if f.endswith("_test.go")],
    "tests_added": re.findall(r"^\+func (Test\w+)\(", patch, re.M),
    "lines_added": len(re.findall(r"^\+(?!\+\+)", patch, re.M)),
    "lines_removed": len(re.findall(r"^-(?!--)", patch, re.M)),
}
grade["resolved"] = grade["heldout_ok"] and grade["regression_ok"]
json.dump(grade, open(os.path.join(out, "grade.json"), "w"), indent=2)
print(f"grade: status={grade['status']} heldout={grade['heldout_passed']}/{grade['heldout_runs']} "
      f"subtests={grade['heldout_subtests_ok']}/{grade['heldout_subtests_total']} "
      f"regression={'ok' if grade['regression_ok'] else 'FAILED'} resolved={grade['resolved']}")
PY
