#!/usr/bin/env bash
# Deploys the scheduler display proxy (server/) to the cluster master, where it
# runs as the systemd unit scheduler-display-api on port 18080.
#
# The host only accepts password auth, so run it like this:
#   SSHPASS='<password>' RSYNC_RSH='sshpass -e ssh' SSH_CMD='sshpass -e ssh' ./deploy-server.sh
#
# The last step restarts the service and therefore needs sudo on the remote host.
set -euo pipefail
cd "$(dirname "$0")"

REMOTE_HOST="${REMOTE_HOST:-xhf@10.166.33.158}"
REMOTE_DIR="${REMOTE_DIR:-/home/xhf/scheduler-display-api}"
RSYNC_RSH="${RSYNC_RSH:-ssh}"
SSH_CMD="${SSH_CMD:-ssh}"
# The default registry times out from this host; the mirror is reachable.
NPM_REGISTRY="${NPM_REGISTRY:-https://registry.npmmirror.com}"

echo "==> syncing server/ to ${REMOTE_HOST}:${REMOTE_DIR}"
rsync -az --delete \
  --exclude node_modules \
  --exclude dist \
  --exclude kubeconfig \
  --exclude '*.log' \
  -e "$RSYNC_RSH" \
  server/ "${REMOTE_HOST}:${REMOTE_DIR}/"

echo "==> installing dependencies and building on the remote host"
$SSH_CMD "$REMOTE_HOST" "cd '$REMOTE_DIR' && npm ci --registry='$NPM_REGISTRY' --no-audit --no-fund && npm run build"

echo "==> restarting scheduler-display-api"
if [ -n "${SUDO_PW:-}" ]; then
  # Non-interactive path: feed the password to sudo over stdin.
  $SSH_CMD "$REMOTE_HOST" "echo '$SUDO_PW' | sudo -S -p '' systemctl restart scheduler-display-api && sleep 2 && systemctl is-active scheduler-display-api"
else
  # Interactive path: the remote sudo prompts on the tty.
  $SSH_CMD -t "$REMOTE_HOST" "sudo systemctl restart scheduler-display-api && sleep 2 && systemctl is-active scheduler-display-api"
fi

echo "==> health check"
curl -s -m 10 "http://${REMOTE_HOST#*@}:18080/healthz" | head -c 400
echo
