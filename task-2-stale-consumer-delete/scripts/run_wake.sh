#!/usr/bin/env bash
# Second follow-up: Freehand only, same task, the ORIGINAL prompt, in the image that holds the Freehand fork
# (scripts/build_wake.sh). Nothing tells the model to keep waits short: the fork's tool description offers
# `fh-job wait`, and the harness keeps the prompt cache warm during any long command.
# Runs are labelled wake1, wake2, ... so they stay apart from r1..r3 and w1..w3.
set -uo pipefail
. "$(dirname "$0")/common.sh"

docker image inspect "$WAKE_AGENT_IMAGE" >/dev/null 2>&1 || die "build the wake image first: scripts/build_wake.sh"
export RUN_IMAGE="$WAKE_AGENT_IMAGE"
for i in $(seq 1 "${WAKE_RUNS:-3}"); do
  "$KIT/scripts/run.sh" freehand "wake$i" || echo "run freehand wake$i failed; continuing"
done
