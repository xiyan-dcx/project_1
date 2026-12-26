#!/usr/bin/env bash
# 安装 OMS 常驻服务（systemd system unit）。
# 用法：sudo bash deploy/install-oms-service.sh
#
# 行为：
#   1. 只停止名为 oms 的旧 tmux 会话（不动其他 tmux 会话/进程）
#   2. 确认 3000 端口空闲；被其他进程占用则中止，不杀任何进程
#   3. 安装 /etc/systemd/system/oms.service 并 enable --now
#   4. 服务会随机器启动，不依赖 SSH 会话
set -euo pipefail

SERVICE=oms
RUN_USER=gaoruiyang
RUN_HOME=/home/gaoruiyang
PROJECT_DIR=/home/gaoruiyang/OMS-vue
PORT=3000
UNIT_SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/${SERVICE}.service"
UNIT_DST="/etc/systemd/system/${SERVICE}.service"

if [[ ${EUID} -ne 0 ]]; then
  echo "需要 root 权限，请执行：sudo bash $0" >&2
  exit 1
fi

if [[ ! -f ${UNIT_SRC} ]]; then
  echo "找不到单元文件：${UNIT_SRC}" >&2
  exit 1
fi

port_busy() {
  ss -ltnH "sport = :${PORT}" 2>/dev/null | grep -q .
}

echo "[1/5] 停止旧的 tmux 会话 ${SERVICE}（仅此会话）"
if sudo -u "${RUN_USER}" env HOME="${RUN_HOME}" tmux has-session -t "${SERVICE}" 2>/dev/null; then
  sudo -u "${RUN_USER}" env HOME="${RUN_HOME}" tmux kill-session -t "${SERVICE}"
  for _ in $(seq 1 20); do
    port_busy || break
    sleep 0.5
  done
else
  echo "      未发现该 tmux 会话，跳过"
fi

echo "[2/5] 检查 ${PORT} 端口"
if port_busy; then
  echo "端口 ${PORT} 仍被占用，安装中止（未停止任何其他服务）：" >&2
  ss -ltnpH "sport = :${PORT}" >&2 || true
  exit 2
fi

echo "[3/5] 安装单元文件到 ${UNIT_DST}"
install -m 0644 "${UNIT_SRC}" "${UNIT_DST}"

echo "[4/5] 启用并启动 ${SERVICE}.service"
systemctl daemon-reload
systemctl enable "${SERVICE}.service"
systemctl restart "${SERVICE}.service" || true

echo "[5/5] 状态检查"
systemctl --no-pager --full status "${SERVICE}.service" || true
sleep 2
if curl -fsS -m 5 -o /dev/null "http://127.0.0.1:${PORT}/"; then
  echo "OK：http://127.0.0.1:${PORT}/ 已可访问"
else
  echo "WARN：进程已启动但 HTTP 检查失败，请查看 journalctl -u ${SERVICE} -n 50" >&2
fi

cat <<EOF

常用命令：
  systemctl status ${SERVICE}        # 查看状态
  sudo systemctl restart ${SERVICE}  # 重启（改代码/配置后）
  sudo systemctl stop ${SERVICE}     # 停止
  sudo systemctl disable ${SERVICE}  # 取消开机自启
  journalctl -u ${SERVICE} -f        # 实时日志

后台常驻不依赖 SSH 会话，关闭远程后继续运行；机器重启后自动启动。
EOF
