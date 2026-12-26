# 云边端协同科研平台 · 多端口版

本分支保存多端口前端、开发源码和启动脚本。统一使用端口 15290 的最终版位于 master 分支。

在服务器安装 Git 和 Node.js 24 后执行：

```bash
git clone --branch frontend/multi-port https://github.com/xiyan-dcx/project_1.git
cd project_1/frontend/integrated-platform
node release/serve-release.mjs
```

在可连接服务器的电脑上用浏览器访问 http://服务器IP:5190/。故障诊断使用 5191，智能调度使用 5192，集群监控位于 5192 的 /monitor/，存算分离使用 5193，模型推理使用 5194。实时业务数据依赖实验室后端。
