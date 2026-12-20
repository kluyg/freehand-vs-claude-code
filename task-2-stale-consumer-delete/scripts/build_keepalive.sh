#!/usr/bin/env bash
# Build a third agent image that differs from the first in one thing: Freehand is the stock PyPI release named by
# KEEPALIVE_FREEHAND_VERSION (0.1.6), which keeps the Anthropic prompt cache warm while a command runs and has no
# job command. Needs the network (PyPI). Costs nothing.
set -euo pipefail
. "$(dirname "$0")/common.sh"
need docker

docker image inspect "$AGENT_IMAGE" >/dev/null 2>&1 || die "build the base image first: scripts/build.sh"

echo "== keep-alive image: freehand-ai==$KEEPALIVE_FREEHAND_VERSION on top of $AGENT_IMAGE"
docker build -t "$KEEPALIVE_AGENT_IMAGE" -f "$KIT/docker/Dockerfile.keepalive" \
  --build-arg BASE_IMAGE="$AGENT_IMAGE" \
  --build-arg FREEHAND_VERSION="$KEEPALIVE_FREEHAND_VERSION" \
  "$KIT/docker"

echo "== versions inside the image"
docker run --rm --network none "$KEEPALIVE_AGENT_IMAGE" bash -c '
  py="${FREEHAND_PYTHON:-/opt/freehand/bin/python}"
  rt="$("$py" -c "import freehand, os; print(os.path.join(os.path.dirname(freehand.__file__), \"runtime\"))")"
  echo "freehand:    $(freehand --version 2>&1)"
  echo "package:     $("$py" -m pip freeze 2>/dev/null | grep -i "^freehand-ai")"
  echo "keep-alive:  $(grep -m1 -o "\"cache_keepalive_s\": [0-9A-Za-z]*" "$rt/agent.py" || echo "NOT FOUND")"
  echo "job command: $([ -f "$rt/jobs.py" ] && echo "present (this is the fork)" || echo "absent (stock)")"
  echo "claude:      $(claude --version 2>&1)"
  echo "base:        $(cat ~/TRIAL_BASE)"'
echo "Built $KEEPALIVE_AGENT_IMAGE. Next: scripts/run_keepalive.sh"
