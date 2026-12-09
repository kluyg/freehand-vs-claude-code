#!/usr/bin/env bash
# Build the two images. Needs the network: it downloads Go modules, both harnesses and the NATS snapshot.
set -euo pipefail
. "$(dirname "$0")/common.sh"
need docker

uid="$(id -u)"
[ "$uid" = "0" ] && uid=1000

# shellcheck disable=SC2086  # one host per line: word splitting is wanted
printf '%s\n' $ALLOW_HOSTS > "$KIT/docker/allow.txt"

echo "== egress proxy image (allows: $ALLOW_HOSTS)"
docker build -q -t "$EGRESS_IMAGE" -f "$KIT/docker/Dockerfile.egress" "$KIT/docker"

echo "== agent image (Freehand $FREEHAND_VERSION, Claude Code $CLAUDE_CODE_VERSION, NATS ${NATS_BASE:0:7})"
docker build -t "$AGENT_IMAGE" -f "$KIT/docker/Dockerfile.agent" \
  --build-arg GO_IMAGE="$GO_IMAGE" \
  --build-arg AGENT_UID="$uid" \
  --build-arg FREEHAND_VERSION="$FREEHAND_VERSION" \
  --build-arg CLAUDE_CODE_VERSION="$CLAUDE_CODE_VERSION" \
  --build-arg NATS_REPO="$NATS_REPO" \
  --build-arg NATS_BASE="$NATS_BASE" \
  --build-arg HISTORY_DEPTH="$HISTORY_DEPTH" \
  "$KIT/docker"

echo "== versions inside the image"
docker run --rm --network none "$AGENT_IMAGE" bash -c \
  'echo "freehand: $(freehand --version 2>&1)"; echo "claude:   $(claude --version 2>&1)"; go version; echo "base:     $(cat ~/TRIAL_BASE)"'
echo "Built. Next: scripts/verify.sh"
