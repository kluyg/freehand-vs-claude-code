#!/usr/bin/env bash
# One entry point for running the kit from WSL when this folder sits on the Windows side (under /mnt/c).
#   bash /mnt/c/path/to/this/folder/go.sh setup    # build images, then verify (free)
#   bash /mnt/c/path/to/this/folder/go.sh smoke    # one trivial question per harness (cents)
#   bash /mnt/c/path/to/this/folder/go.sh run      # the real trials
#   bash /mnt/c/path/to/this/folder/go.sh report   # the results table
#   bash /mnt/c/path/to/this/folder/go.sh waitcap  # follow-up: Freehand x3 with a 4 minute cap on waits in the prompt
#   bash /mnt/c/path/to/this/folder/go.sh wake-setup  # build the image with the Freehand fork (free)
#   bash /mnt/c/path/to/this/folder/go.sh wake     # follow-up: Freehand fork x3, original prompt (builds the image if needed)
#   bash /mnt/c/path/to/this/folder/go.sh keepalive-setup  # build the image with stock Freehand 0.1.6 (free)
#   bash /mnt/c/path/to/this/folder/go.sh keepalive  # follow-up: stock Freehand 0.1.6 x3, original prompt (builds the image if needed)
#   bash /mnt/c/path/to/this/folder/go.sh grade    # grade runs that have a patch but no verdict, e.g. after an interruption (free)
# It copies the kit to a folder of the same name in your WSL home (Linux filesystem, where Docker mounts behave), runs the step there,
# and mirrors logs and results back next to this file so they can be read from Windows.
set -uo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DST="$HOME/$(basename "$SRC")"
step="${1:-setup}"

say() { printf '\n== %s\n' "$*"; }

mirror() {
  mkdir -p "$SRC/runs"
  [ -d "$DST/runs" ] && cp -r "$DST/runs/." "$SRC/runs/" 2>/dev/null
  cp "$DST"/*.log "$SRC/" 2>/dev/null
  return 0
}

finish() {
  local rc="$1"
  [ -n "${mirror_pid:-}" ] && kill "$mirror_pid" 2>/dev/null
  mirror
  printf '%s step=%s exit=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$step" "$rc" >> "$SRC/status.txt"
  say "step '$step' finished with exit code $rc"
  exit "$rc"
}

command -v docker >/dev/null 2>&1 || { echo "Docker is not available in this WSL distro. Install Docker Desktop and turn on WSL integration for this distro, or install Docker Engine here."; printf '%s step=%s exit=no-docker\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$step" >> "$SRC/status.txt"; exit 1; }
docker info >/dev/null 2>&1 || { echo "Docker is installed but its daemon is not reachable. Start Docker Desktop (or 'sudo service docker start') and run this again."; printf '%s step=%s exit=docker-not-running\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$step" >> "$SRC/status.txt"; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "python3 is not installed in this WSL distro (sudo apt install python3)."; exit 1; }

mkdir -p "$DST"
for item in config.env README.md docker grader scripts task; do
  cp -r "$SRC/$item" "$DST/"
done
chmod +x "$DST"/scripts/*.sh "$DST"/scripts/report.py
cd "$DST" || exit 1

need_key() {
  if [ -z "${ANTHROPIC_API_KEY:-}" ] && { [ -z "${ANTHROPIC_API_KEY_FREEHAND:-}" ] || [ -z "${ANTHROPIC_API_KEY_CLAUDE:-}" ]; }; then
    echo "No API key in this shell. Run:  export ANTHROPIC_API_KEY=...   then run this step again."
    printf '%s step=%s exit=no-key\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$step" >> "$SRC/status.txt"
    [ -n "${mirror_pid:-}" ] && kill "$mirror_pid" 2>/dev/null   # or the mirror loop outlives this script
    exit 1
  fi
}

# Keep the Windows-side copy of logs and results fresh while a long step runs.
( while true; do sleep 60; mirror; done ) &
mirror_pid=$!
trap 'finish 130' INT TERM

case "$step" in
  setup)
    say "building images"
    ./scripts/build.sh 2>&1 | tee "$DST/setup.log" || finish 1
    say "verifying"
    ./scripts/verify.sh 2>&1 | tee -a "$DST/setup.log"
    finish $?
    ;;
  smoke)
    need_key
    ./scripts/smoke.sh 2>&1 | tee "$DST/smoke.log"
    finish $?
    ;;
  run)
    need_key
    ./scripts/run_all.sh 2>&1 | tee "$DST/run.log"
    finish $?
    ;;
  waitcap)
    need_key
    ./scripts/run_waitcap.sh 2>&1 | tee "$DST/waitcap.log"
    finish $?
    ;;
  wake-setup)
    say "building the image with the Freehand fork"
    ./scripts/build_wake.sh 2>&1 | tee "$DST/wake-setup.log"
    finish $?
    ;;
  wake)
    need_key
    say "building the image with the Freehand fork"
    ./scripts/build_wake.sh 2>&1 | tee "$DST/wake.log" || finish 1
    ./scripts/run_wake.sh 2>&1 | tee -a "$DST/wake.log"
    finish $?
    ;;
  keepalive-setup)
    say "building the image with stock Freehand $(. "$DST/config.env"; echo "$KEEPALIVE_FREEHAND_VERSION")"
    ./scripts/build_keepalive.sh 2>&1 | tee "$DST/keepalive-setup.log"
    finish "${PIPESTATUS[0]}"
    ;;
  keepalive)
    need_key
    say "building the image with stock Freehand $(. "$DST/config.env"; echo "$KEEPALIVE_FREEHAND_VERSION")"
    ./scripts/build_keepalive.sh 2>&1 | tee "$DST/keepalive.log"
    [ "${PIPESTATUS[0]}" = 0 ] || finish 1
    ./scripts/run_keepalive.sh 2>&1 | tee -a "$DST/keepalive.log"
    finish "${PIPESTATUS[0]}"
    ;;
  grade)
    found=0
    for d in "$DST"/runs/*-r[0-9]* "$DST"/runs/*-w[0-9]* "$DST"/runs/*-wake[0-9]* "$DST"/runs/*-ka[0-9]*; do
      [ -f "$d/agent.patch" ] && [ ! -f "$d/grade.json" ] || continue
      found=1
      say "grading $(basename "$d")"
      ./scripts/grade.sh "$d" 2>&1 | tee -a "$DST/grade.log"
    done
    [ "$found" = 1 ] || echo "every run already has a verdict"
    finish 0
    ;;
  report)
    python3 scripts/report.py 2>&1 | tee "$DST/report.log"
    finish $?
    ;;
  *)
    echo "usage: go.sh setup|smoke|run|report|waitcap|wake-setup|wake|keepalive-setup|keepalive|grade"; finish 2 ;;
esac
