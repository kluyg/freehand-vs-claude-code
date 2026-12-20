#!/usr/bin/env bash
# Third follow-up: Freehand only, same task, the ORIGINAL prompt, in the image that holds stock Freehand 0.1.6
# (scripts/build_keepalive.sh). That release keeps the prompt cache warm during any long command and has no job
# command, so these runs measure the keep-alive alone. Nothing in the prompt or the settings changes.
# Runs are labelled ka1, ka2, ... so they stay apart from r1..r3, w1..w3 and wake1..wake3.
set -uo pipefail
. "$(dirname "$0")/common.sh"

docker image inspect "$KEEPALIVE_AGENT_IMAGE" >/dev/null 2>&1 || die "build the keep-alive image first: scripts/build_keepalive.sh"
export RUN_IMAGE="$KEEPALIVE_AGENT_IMAGE"
for i in $(seq 1 "${KEEPALIVE_RUNS:-3}"); do
  "$KIT/scripts/run.sh" freehand "ka$i" || echo "run freehand ka$i failed; continuing"
done
