#!/usr/bin/env bash
# Shared by the other scripts: settings, paths, and the locked-down network.

KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
set -a
# shellcheck source=../config.env
. "$KIT/config.env"
set +a
RUNS_DIR="$KIT/runs"

die() { echo "error: $*" >&2; exit 1; }

need() { command -v "$1" >/dev/null 2>&1 || die "$1 is not installed"; }

# net_up ID: an internal network (no route out) plus a proxy that is the only door.
net_up() {
  local id="$1"
  docker network create --internal "abnet-$id" >/dev/null
  docker run -d --name "egress-$id" "$EGRESS_IMAGE" >/dev/null
  docker network connect --alias egress "abnet-$id" "egress-$id"
  sleep 2
}

net_down() {
  local id="$1"
  docker rm -f "agent-$id" >/dev/null 2>&1 || true
  docker rm -f "egress-$id" >/dev/null 2>&1 || true
  docker network rm "abnet-$id" >/dev/null 2>&1 || true
}

# Environment that sends the harness's HTTPS through the proxy and keeps the tests' localhost traffic off it.
proxy_env=(
  -e HTTPS_PROXY=http://egress:3128 -e https_proxy=http://egress:3128
  -e HTTP_PROXY=http://egress:3128 -e http_proxy=http://egress:3128
  -e NO_PROXY=localhost,127.0.0.1,::1 -e no_proxy=localhost,127.0.0.1,::1
)
