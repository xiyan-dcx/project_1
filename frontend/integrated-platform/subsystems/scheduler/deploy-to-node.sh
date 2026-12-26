#!/usr/bin/env bash
# Build locally, sync source and deploy the full display app on a Linux node.
# Runtime dependencies currently contain no native binaries. Base Docker images
# must already be loaded on the destination if its external network is blocked.
set -euo pipefail
cd "$(dirname "$0")"

REMOTE_HOST="${REMOTE_HOST:-p3-02@10.166.33.36}"
REMOTE_ROOT="${REMOTE_ROOT:-/home/p3-02/scheduler-display}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/codex_remote}"
WEB_PORT="${WEB_PORT:-5173}"
if [[ ! "$REMOTE_ROOT" =~ ^/[a-zA-Z0-9/_-]+$ ]] || [[ ! "$WEB_PORT" =~ ^[0-9]+$ ]]; then
  echo 'REMOTE_ROOT must be an absolute path without spaces; WEB_PORT must be numeric' >&2
  exit 1
fi
SSH_ARGS=(-i "$SSH_KEY" -o BatchMode=yes -o ConnectTimeout=10)
printf -v RSYNC_SSH 'ssh -i %q -o BatchMode=yes -o ConnectTimeout=10' "$SSH_KEY"

ssh "${SSH_ARGS[@]}" "$REMOTE_HOST" 'docker compose version; systemctl is-enabled docker; docker image inspect node:22-alpine nginx:1.28-alpine --format "{{.Id}}"'

if command -v pnpm >/dev/null 2>&1; then
  PNPM_CMD=(pnpm)
else
  PNPM_CMD=(corepack pnpm)
fi
(
  cd research-platform
  env VITE_BASE_PATH=/ VITE_ENGINE_API_BASE=/api/k8s "${PNPM_CMD[@]}" build:scheduler
  env VITE_BASE_PATH=/monitor/ VITE_MONITOR_API_BASE=/api/monitor "${PNPM_CMD[@]}" build:monitor
)
(
  cd server
  npm test
  npm run build
)

STAGING_DIR=$(mktemp -d "${TMPDIR:-/tmp}/scheduler-api-build.XXXXXX")
trap 'rm -rf "$STAGING_DIR"' EXIT
cp server/package.json server/package-lock.json "$STAGING_DIR/"
(
  cd "$STAGING_DIR"
  npm ci --omit=dev --no-audit --no-fund
)
if find "$STAGING_DIR/node_modules" -name '*.node' -print -quit | read -r; then
  echo 'Native runtime dependency found; build production dependencies on Linux instead' >&2
  exit 1
fi
cp -R server/dist "$STAGING_DIR/dist"
cp deploy/node/api.Dockerfile "$STAGING_DIR/Dockerfile"

ssh "${SSH_ARGS[@]}" "$REMOTE_HOST" "mkdir -p '$REMOTE_ROOT/source' '$REMOTE_ROOT/runtime/api-build'"
rsync -az -e "$RSYNC_SSH" \
  --exclude .git --exclude .idea --exclude node_modules --exclude dist \
  --exclude '.env*' --exclude '*.log' --exclude kubeconfig --exclude runtime \
  ./ "$REMOTE_HOST:$REMOTE_ROOT/source/"
rsync -az --delete -e "$RSYNC_SSH" \
  research-platform/apps/scheduler-display/dist/ \
  "$REMOTE_HOST:$REMOTE_ROOT/source/research-platform/apps/scheduler-display/dist/"
rsync -az --delete -e "$RSYNC_SSH" \
  research-platform/apps/cluster-monitor/dist/ \
  "$REMOTE_HOST:$REMOTE_ROOT/source/research-platform/apps/cluster-monitor/dist/"
rsync -az --delete -e "$RSYNC_SSH" "$STAGING_DIR/" "$REMOTE_HOST:$REMOTE_ROOT/runtime/api-build/"

ssh "${SSH_ARGS[@]}" "$REMOTE_HOST" bash -s -- "$REMOTE_ROOT" "$WEB_PORT" <<'REMOTE'
set -euo pipefail
SCHEDULER_ROOT=$1
SCHEDULER_WEB_PORT=$2
chmod 700 "$SCHEDULER_ROOT/runtime"
kubectl apply -f "$SCHEDULER_ROOT/source/k8s/monitoring-rbac.yaml"
python3 "$SCHEDULER_ROOT/source/deploy/node/prepare-kubeconfig.py" "$SCHEDULER_ROOT/runtime/kubeconfig"
umask 077
cat > "$SCHEDULER_ROOT/runtime/compose.env" <<ENV
KUBECONFIG_PATH=$SCHEDULER_ROOT/runtime/kubeconfig
API_BUILD_CONTEXT=$SCHEDULER_ROOT/runtime/api-build
WEB_PORT=$SCHEDULER_WEB_PORT
NODE_IMAGE=node:22-alpine
NGINX_IMAGE=nginx:1.28-alpine
ENV
COMPOSE=(docker compose --env-file "$SCHEDULER_ROOT/runtime/compose.env" -f "$SCHEDULER_ROOT/source/deploy/node/compose.yaml")
DOCKER_BUILDKIT=0 "${COMPOSE[@]}" build
# Recreate web too: nginx resolves the api container address when it starts.
"${COMPOSE[@]}" up -d --force-recreate --wait --wait-timeout 180
"${COMPOSE[@]}" exec -T web nginx -t
"${COMPOSE[@]}" ps
curl -fsS --max-time 15 "http://127.0.0.1:$SCHEDULER_WEB_PORT/healthz"
printf '\n'
curl -fsS --max-time 30 "http://127.0.0.1:$SCHEDULER_WEB_PORT/api/monitor/dashboard?range=15m" >/dev/null
curl -fsS --max-time 15 "http://127.0.0.1:$SCHEDULER_WEB_PORT/monitor/" >/dev/null
printf 'monitor page: HTTP %s\n' "$(curl -sS -o /dev/null -w '%{http_code}' "http://127.0.0.1:$SCHEDULER_WEB_PORT/monitor/")"
REMOTE

echo "Deployed: http://${REMOTE_HOST#*@}:$WEB_PORT/"
echo "Monitor:  http://${REMOTE_HOST#*@}:$WEB_PORT/monitor/"
