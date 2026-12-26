#!/usr/bin/env bash
# 构建 Vue3 版展示页并发布给 launchd 静态服务器（端口 5173）。
#
# 页面由 com.local.scheduler-display-frontend 提供，目录是
# ~/Library/Application Support/scheduler-display-frontend/web，不从仓库目录直接读：
# launchd agent 对 ~/Downloads 没有 TCC 授权，直接服务源码树会在 open() 处挂住。
#
# 两个构建期开关：
#   VITE_BASE_PATH=/                 资源根路径。本地静态服务器挂在根路径，
#                                    门户部署时用默认的 /scheduler/。
#   VITE_ENGINE_API_BASE=...         接口地址。本地静态服务器不做转发，必须写绝对地址；
#                                    门户部署时留空，代码走相对路径 /api/k8s。
# 引擎地址从 packages/config/system_config.ts 读取，脚本里不再重复写 IP。
set -euo pipefail
cd "$(dirname "$0")"

APP_DIR="research-platform/apps/scheduler-display"
CONFIG="research-platform/packages/config/system_config.ts"
TARGET="${TARGET:-$HOME/Library/Application Support/scheduler-display-frontend}"
LABEL="${LABEL:-com.local.scheduler-display-frontend}"

# pnpm 可能装在 homebrew、corepack 或 Codex 运行时里，逐个探测。
if command -v pnpm >/dev/null 2>&1; then
  PNPM_CMD=(pnpm)
elif command -v corepack >/dev/null 2>&1; then
  PNPM_CMD=(corepack pnpm)
else
  echo "找不到 pnpm，请先安装 pnpm 或 corepack" >&2
  exit 1
fi

ENGINE_TARGET=$(grep -oE "ENGINE_TARGET = '[^']+'" "$CONFIG" | cut -d"'" -f2)
ENGINE_PORT=$(grep -oE "ENGINE_PORT = [0-9]+" "$CONFIG" | grep -oE "[0-9]+")

if [ -z "$ENGINE_TARGET" ] || [ -z "$ENGINE_PORT" ]; then
  echo "无法从 $CONFIG 读取 ENGINE_TARGET / ENGINE_PORT" >&2
  exit 1
fi

API_BASE="http://${ENGINE_TARGET}:${ENGINE_PORT}/api/k8s"

echo "==> building (base=/, api=${API_BASE})"
(
  cd research-platform
  env VITE_BASE_PATH=/ VITE_ENGINE_API_BASE="$API_BASE" "${PNPM_CMD[@]}" build:scheduler
)

echo "==> publishing ${APP_DIR}/dist to ${TARGET}/web"
mkdir -p "$TARGET/web"
rsync -a --delete "$APP_DIR/dist/" "$TARGET/web/"

echo "==> restarting ${LABEL}"
launchctl kickstart -k "gui/$(id -u)/${LABEL}"

sleep 2
echo "==> health check"
curl -s -m 5 -o /dev/null -w "http://localhost:5173/ -> HTTP %{http_code}\n" http://127.0.0.1:5173/
