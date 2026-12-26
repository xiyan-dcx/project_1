# OMS Vue 迁移验证记录

日期：2026-09-17。最新状态：用户通过 SSH 反向代理完成前端依赖安装；类型检查、lint、34 项单元测试和生产构建已通过，浏览器与依赖安全验收仍待完成。下方网络记录为此前历史结果。

## 已验证

- 本次修复 Vue TypeScript 脚本的 ESLint 符号误报、设置控制字符检查、无效初始赋值及模板格式；Mermaid 保留严格模式与转义标签，只对受控 SVG 插入点局部豁免 `vue/no-v-html`，未全局关闭该规则。
- Vite 配置导入显式使用 `.ts` 扩展名，消除 native config loader 兼容性提示。
- `npm run typecheck` 通过；`npm run lint` 无错误、无警告；`npm test` 4 个文件共 34 项通过（新增 CR/LF/NUL 凭据拦截回归用例）；`npm run build` 通过，产物为 `dist/`。
- `npm ls --depth=0` 通过，当前安装 Vue 3.5.43、Vite 8.3.0、Vue Router 5.3.1、Pinia 4.0.3、Element Plus 2.14.5、Mermaid 12.0.0；本次未升级依赖。
- 独立目录 `/home/gaoruiyang/OMS-vue`，根目录配置 + `src/` 源码，没有 `frontend/` 层级。
- 原项目 4,871 个文件哈希复核：变化 0，新增 0。原服务未停止、未重启，未创建 Git 提交。
- `PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -B -m unittest discover -s tests -p 'test_*.py'`：36 项通过。使用机器现有系统依赖，不代表新 `.venv` 已安装完毕。
- 副本实际结果目录：33 条记录（5 条普通结果、28 条实验结果），98 份关联主机分析，0 条发现警告。
- 目录返回的 164 个不同诊断 JSON、Markdown、主机 JSON 资源 URL 全部响应 HTTP 200。
- 临时目录测试覆盖缺失文件 404、禁止源码/密钥静态访问、越界与软链接、同名事件不同批次、配置更新和任务接口。写操作及模型请求均使用临时夹具/模拟。
- 诊断数据与拓扑辅助逻辑的 Node 烟雾检查已通过；不等同于完整 Vue 编译或 Mermaid 浏览器渲染测试。

## 未完成

- 用户安装输出中的 5 个高危依赖问题及 `lucide-vue-next` 弃用提示尚待单独审计、迁移和复验；本次 lint 修复不代表依赖安全问题已解决。
- 副本 Python 环境独立运行状态与锁文件尚需复验；本次只执行前端检查。
- `npm run test:browser`、桌面/窄屏视觉检查、Vite 真实运行下的资源访问限制检查和子路径联调。
- 真实模型端到端诊断、连接检查与调度建议：按计划不自动运行，需用户配置后手动确认。

没有伪造构建产物、测试截图或锁文件，没有将失败检查标记为通过。

## 网络重试记录

按用户明确指示执行：

1. 清除当前执行环境的 `http_proxy`、`https_proxy`、`HTTP_PROXY`、`HTTPS_PROXY`、`ALL_PROXY`、`all_proxy`。
2. 删除用户级 npm `proxy`、`https-proxy` 配置；用户级 registry 改为 `https://registry.npmmirror.com`。
3. 用户级 pip index-url 改为 `https://pypi.tuna.tsinghua.edu.cn/simple`。
4. 显式向 uv 传递清华镜像，再尝试阿里云备用镜像。uv 不读取 pip 的 index 配置。

重试结果：

| 请求 | 结果 |
|---|---|
| `npm view vue version`，npmmirror，20 秒超时 | ETIMEDOUT |
| curl 强制 IPv4、禁用所有代理访问 npmmirror | TCP 连接 8 秒超时 |
| uv sync 使用清华 PyPI | 连接超时 |
| curl/uv sync 使用阿里云 PyPI | 连接超时 |

TLS 校验未关闭，防火墙、DNS、系统服务未修改。仍需要可达的网络出口、内部仓库或依赖离线包。

## 网络恢复后的继续步骤

从副本根目录执行，先核对镜像可达性：

```bash
cd /home/gaoruiyang/OMS-vue
unset http_proxy https_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY all_proxy
export UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple
npm view vue version --fetch-retries=0 --fetch-timeout=20000
npm install
uv sync
npm run typecheck
npm run lint
npm test
npm run build
uv run python -m unittest discover -s tests -p 'test_*.py'
npx playwright install chromium
npm run test:browser
python3 -B scripts/verify_original_unchanged.py
```

如最新工具链的 engines/peer dependencies 有冲突，应选择相互兼容的最新稳定版本并重新验证，不使用 `--force` 或 `--legacy-peer-deps` 隐藏问题。通过后再更新本记录及实施记录，完成验证待办。
