#!/usr/bin/env bash
# Build a second agent image that differs from the first in one thing: Freehand is the fork from
# github.com/kluyg/FreeHand (branch wake-on-job-exit), which gives the model `fh-job start` / `fh-job wait`
# and keeps the prompt cache warm while a command runs. Needs the network (PyPI and GitHub). Costs nothing.
set -euo pipefail
. "$(dirname "$0")/common.sh"
need docker

docker image inspect "$AGENT_IMAGE" >/dev/null 2>&1 || die "build the base image first: scripts/build.sh"

echo "== wake image: $WAKE_FREEHAND_SPEC on top of $AGENT_IMAGE"
docker build -t "$WAKE_AGENT_IMAGE" -f "$KIT/docker/Dockerfile.wake" \
  --build-arg BASE_IMAGE="$AGENT_IMAGE" \
  --build-arg FREEHAND_SPEC="$WAKE_FREEHAND_SPEC" \
  "$KIT/docker"

echo "== versions inside the image"
docker run --rm --network none "$WAKE_AGENT_IMAGE" bash -c '
  echo "freehand: $(freehand --version 2>&1)"
  echo "jobs:     $(/opt/freehand/bin/python -c "import freehand.runtime.jobs as j; print(j.__file__)")"
  echo "fork:     $(/opt/freehand/bin/pip freeze 2>/dev/null | grep -i "^freehand-ai")"
  echo "claude:   $(claude --version 2>&1)"
  echo "base:     $(cat ~/TRIAL_BASE)"'
echo "Built $WAKE_AGENT_IMAGE. Next: scripts/run_wake.sh"
