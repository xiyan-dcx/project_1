# OMS Vue 启动

本文件只适用于 p3-02（`10.166.33.36`）上的 `/home/gaoruiyang/OMS-vue` 副本。页面入口为 3000；启动前确认端口空闲，不要自动停止占用该端口的其他服务。

联网后首次安装：

```bash
cd /home/gaoruiyang/OMS-vue
export UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
npm install
uv sync
```

## 查看已构建页面（推荐）

常驻运行由 systemd 服务 `oms.service` 提供（见下节），关闭远程 SSH 后仍在运行，并随机器启动：

```bash
systemctl status oms        # 状态
sudo systemctl restart oms  # 重启（改代码或配置后）
journalctl -u oms -f        # 实时日志
```

页面和 API 均在 3000 端口，默认监听所有网卡（`0.0.0.0`），内网可直接访问 `http://10.166.33.36:3000`。接口没有鉴权；只想本机访问时把单元文件里的 `OMS_HOST` 改为 `127.0.0.1` 再重启服务。

需要看终端输出时，先停服务再前台运行（二者不能同时占用 3000）：

```bash
sudo systemctl stop oms
cd /home/gaoruiyang/OMS-vue
uv run --no-sync python serve_all.py
```

如果配置过 `OMS_PORT`，需取消或改为 3000。

## 常驻运行（systemd）

单元文件在 [deploy/oms.service](deploy/oms.service)，安装或重装：

```bash
cd /home/gaoruiyang/OMS-vue
sudo bash deploy/install-oms-service.sh
```

脚本只停止名为 `oms` 的旧 tmux 会话；3000 端口被其他进程占用时会中止安装，不会停掉别的服务。服务以 `gaoruiyang` 身份运行，`Restart=always`，退出 5 秒后自动拉起。

```bash
systemctl status oms          # 状态
sudo systemctl restart oms    # 重启
sudo systemctl stop oms       # 停止
sudo systemctl disable oms    # 取消开机自启
journalctl -u oms -n 200      # 最近日志
```

`.env` 和 `config.json` 由程序按项目根目录读取，与启动目录无关；改完 `sudo systemctl restart oms` 生效。

## 开发模式（二选一，不与上述方式同时运行）

终端一运行 API，监听 5001：

```bash
uv run --no-sync python api_server.py
```

终端二运行 Vue 开发服务器，监听 3000：

```bash
npm run dev
```

## 远程访问

内网直接打开 `http://10.166.33.36:3000`。不能直连时，在 Cursor 中转发服务器 3000 端口，或在本地 PowerShell / 终端运行：

```powershell
ssh -N -L 15001:127.0.0.1:3000 gaoruiyang@10.166.33.36
```

访问 `http://127.0.0.1:15001`。不要使用 `python -m http.server` 暴露整个项目。

uv 不读取 pip 的镜像配置。若提示缺少 Flask，须先通过可用网络或 SSH 反向代理完成 `uv sync`，改变端口不能解决缺失依赖。完整说明见 [README.md](README.md) 和 [验证记录](docs/migration-verification.md)。
