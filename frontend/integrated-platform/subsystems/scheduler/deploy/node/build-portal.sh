#!/usr/bin/env bash
# Build the portal from server source using the existing Node 22 Docker image.
set -euo pipefail
PROJECT_ROOT=$(cd "$(dirname "$0")/../.." && pwd)
PLATFORM_ROOT="$PROJECT_ROOT/research-platform"
PORTAL_CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/scheduler-display-build"
mkdir -p "$PORTAL_CACHE"

docker run --rm --pull=never \
  --user "$(id -u):$(id -g)" \
  --env CI=true \
  --env PORTAL_INSTALL_MODE="${PORTAL_INSTALL_MODE:-existing}" \
  --env COREPACK_HOME=/build-cache/corepack \
  --env XDG_CACHE_HOME=/build-cache/cache \
  --env XDG_DATA_HOME=/build-cache/data \
  --env XDG_STATE_HOME=/build-cache/state \
  --volume "$PLATFORM_ROOT:/workspace" \
  --volume "$PORTAL_CACHE:/build-cache" \
  --workdir /workspace \
  node:22-alpine sh -ec '
    mkdir -p /tmp/portal-bin
    corepack enable --install-directory /tmp/portal-bin
    export PATH="/tmp/portal-bin:$PATH"
    case "$PORTAL_INSTALL_MODE" in
      existing)
        if ! sha256sum -c /build-cache/frontend-dependencies.sha256; then
          echo "Dependencies changed or cache missing; install with PORTAL_INSTALL_MODE=online first" >&2
          exit 1
        fi
        ;;
      online)
        corepack pnpm install --frozen-lockfile --store-dir /build-cache/pnpm-store
        sha256sum pnpm-lock.yaml pnpm-workspace.yaml package.json apps/scheduler-display/package.json apps/cluster-monitor/package.json packages/config/package.json packages/styles/package.json packages/ui/package.json > /build-cache/frontend-dependencies.sha256
        ;;
      *) echo "PORTAL_INSTALL_MODE must be existing or online" >&2; exit 1 ;;
    esac
    corepack pnpm build:scheduler:portal
    corepack pnpm build:monitor:portal
  '
