# 调度展示页 Vue3 迁移方案

把当前的 React 前端改写成 Vue3 + TypeScript，作为子系统落到 `research-platform/apps/` 下，与门户及其他子系统统一技术栈。后端不动：仍然是 master 上的 `scheduler-display-api` 代理，对外提供 HTTP + SSE。

## 一、现状盘点

当前前端 19 个文件、2322 行，按迁移时的处理方式分三类。

| 类别 | 行数 | 文件 |
| --- | --- | --- |
| 直接搬，只改 import | 289 | `src/api/k8sApi.ts`(99)、`src/types/scheduler.ts`(154)、`src/utils/format.ts`(36) |
| 需要重写 | 1797 | `src/App.tsx`(438)、`src/components/*`(752)、`src/hooks/*`(634) |
| 直接丢弃 | 225 | `src/data/*`(90)、`src/scheduler/predictTargetNode.ts`(108)、`src/hooks/useTaskIngestion.ts`(27) |

丢弃的原因：页面当前写死 `observeMode = true`，调度完全交给集群里的真调度器，本地打分和模拟数据都不在链路上，属于历史遗留。

## 二、目标目录结构

按总平台约定，本子系统占 `apps/` 下的一个位置（编号待定，下文写作 `system-N`）。

```text
research-platform/
├── apps/
│   ├── portal/
│   └── system-N/                       # 本子系统
│       ├── src/
│       │   ├── api/
│       │   │   └── k8s.ts              # 原 k8sApi.ts，改数据源
│       │   ├── assets/
│       │   ├── components/             # 7 个面板组件
│       │   │   ├── TopConsole.vue
│       │   │   ├── LiveQueue.vue
│       │   │   ├── NodeTopologyMatrix.vue
│       │   │   ├── HybridScorePanel.vue
│       │   │   ├── FailedQueue.vue
│       │   │   ├── FlyingTaskLayer.vue
│       │   │   └── TerminalLog.vue
│       │   ├── composables/
│       │   │   ├── useClusterStream.ts # 原 useK8sRealtimeBridge
│       │   │   └── useFlightQueue.ts   # 原 useSchedulerEngine
│       │   ├── router/
│       │   │   └── index.ts
│       │   ├── styles/
│       │   │   └── index.css           # 原 src/index.css
│       │   ├── types/
│       │   │   └── scheduler.ts
│       │   ├── utils/
│       │   │   └── format.ts
│       │   ├── views/
│       │   │   └── SchedulerDisplay.vue  # 原 App.tsx 的编排
│       │   ├── App.vue
│       │   └── main.ts
│       ├── index.html
│       ├── package.json
│       ├── tsconfig.json
│       └── vite.config.ts
├── packages/
│   ├── config/
│   │   └── system_config.ts            # 统一变量
│   ├── styles/
│   └── ui/
└── deploy/
    └── nginx/
```

文档里写的是 `main.js` / `vite.config.js`，技术栈已经定为 TypeScript，建议统一成 `main.ts` / `vite.config.ts`。

## 三、统一变量

放在 `research-platform/packages/config/system_config.ts`。

```ts
// 调度引擎（k8s-scheduler-api 代理）主机。各子系统统一 import，不要在代码里写死 IP。
export const ENGINE_TARGET = '10.166.33.158'

// 代理端口
export const ENGINE_PORT = 18080

// 引擎对外提供的 REST + SSE 前缀
export const ENGINE_API_BASE = `http://${ENGINE_TARGET}:${ENGINE_PORT}/api/k8s`
```

`ENGINE_TARGET` 按你定的命名来，另外两个是同一类东西：端口和路径前缀同样是跨系统要一致的量，一起放进来，后面再加变量按同样位置追加即可。

配套要做三件事：

1. `packages/config/package.json` 里给出包名（例如 `@research/config`）和 `exports`，各子系统在 `package.json` 中声明依赖。
2. 各子系统 `tsconfig.json` 加路径别名，保证 `import { ENGINE_TARGET } from '@research/config/system_config'` 有类型提示。
3. 各子系统 `vite.config.ts` 的开发代理复用同一份值，避免开发环境和生产环境两处 IP：

```ts
import { ENGINE_TARGET, ENGINE_PORT } from '@research/config/system_config'

export default defineConfig({
  plugins: [vue()],
  server: {
    proxy: {
      '/api/k8s': {
        target: `http://${ENGINE_TARGET}:${ENGINE_PORT}`,
        changeOrigin: true,
        timeout: 0,
        proxyTimeout: 0,
      },
    },
  },
})
```

**一个需要留意的点**：nginx 配置没法直接 import 这个 `.ts` 文件。如果希望 IP 只维护一处，可以在 `deploy/nginx/` 下放一个从 `system_config.ts` 生成 upstream 片段的小脚本；否则 nginx 里的 IP 需要单独维护一份，改的时候容易漏。

## 四、文件级迁移清单

| 现在 | 迁移后 | 处理方式 |
| --- | --- | --- |
| `src/App.tsx` | `src/views/SchedulerDisplay.vue` + 两个 composable | 拆成页面组装 + 状态逻辑 |
| `src/hooks/useK8sRealtimeBridge.ts` | `src/composables/useClusterStream.ts` | 重写，逻辑照搬 |
| `src/hooks/useSchedulerEngine.ts` | `src/composables/useFlightQueue.ts` | 重写，逻辑照搬 |
| `src/components/*.tsx`（7 个） | `src/components/*.vue` | 逐个重写 |
| `src/api/k8sApi.ts` | `src/api/k8s.ts` | 复制，API 前缀改为从 config 取 |
| `src/types/scheduler.ts` | `src/types/scheduler.ts` | 复制，不改 |
| `src/utils/format.ts` | `src/utils/format.ts` | 复制，不改 |
| `src/index.css` | `src/styles/index.css` | 保留，按 Tailwind 版本调整 |
| `src/main.tsx` | `src/main.ts` | `createRoot` 换 `createApp` |
| `src/hooks/useTaskIngestion.ts` | — | 丢弃 |
| `src/scheduler/predictTargetNode.ts` | — | 丢弃 |
| `src/data/*` | — | 丢弃 |

两个 composable 的职责边界：

`useClusterStream()` 承接 SSE 连接、集群快照、连接状态、日志缓冲、决策历史与游标（最近 60 条、上一个/下一个、跳回最新），返回一组 `ref` 和操作方法，在 `onMounted` 建立连接、`onUnmounted` 关闭。

`useFlightQueue()` 承接绑定事件的 FIFO 动画队列、每段约 700ms 的串行播放、超过 12 条时的折叠逻辑，需要通过模板 ref 拿到决策面板和节点卡片的坐标。

## 五、React 到 Vue 的对应关系

| React | Vue3 |
| --- | --- |
| `useState` | `ref` / `reactive` |
| `useMemo` | `computed` |
| `useEffect` | `watch` / `watchEffect` / `onMounted` / `onUnmounted` |
| `useCallback` | 普通函数，Vue 里不需要手动记忆化 |
| `useRef` | `ref()`，DOM 引用用模板 ref |
| `props` / 回调 | `defineProps` / `defineEmits` |
| `motion.div` | `motion-v` 的同名组件 |
| `AnimatePresence` | `motion-v` 的同名组件 |

当前代码里的 React 特有调用约一百处：`useRef` 36、`useEffect` 33、`useCallback` 22、`useState` 19、`useMemo` 5。framer-motion 用在 4 个文件、十来处动画加一个 `AnimatePresence`。

浏览器 API 部分不涉及框架：`fetch`、`EventSource`、`getBoundingClientRect` 全部照搬，飞行动画读坐标那套逻辑只需要把注册节点元素的方式换成模板 ref。

## 六、依赖

版本以门户现有为准，下表是各包的对应关系（括号内为当前可获取的最新版）。

```text
vue                 ^3.5      (3.5.43)
vue-router          与门户一致  (4.x / 5.x)
vite                与门户一致  (6.x / 7.x)
@vitejs/plugin-vue  与 vite 配套 (6.0.9)
typescript          ~5.9
vue-tsc             用于类型检查，替代 tsc -b
tailwindcss         与门户一致  (3.4 或 4.x)
motion-v            ^2.4      替代 framer-motion
lucide-vue-next     ^1.0      替代 lucide-react
```

两点需要门户确认后再定：

Tailwind 版本。当前项目用的是 3.4.19 加 `tailwind.config.js`，而现在的 v4 改成了 CSS 优先配置，字体、阴影这些自定义项要写进 CSS 里的 `@theme`。跟门户保持一致即可，但两版的配置方式不一样，迁移时要一起改。

路由版本。Vue Router 的 4 和 5 都面向 Vue3，具体跟门户统一。

## 七、样式隔离

这个页面是深色控制台风格，带自己的全局背景和滚动条样式。如果门户或其他子系统用了 Element Plus、Ant Design Vue 这类组件库，双方的全局样式会互相影响。三种处理方式，按推荐顺序：

1. 给 Tailwind 加 `prefix`，类名加统一前缀，避免和别人的工具类撞名。
2. 用 CSS Modules 替代全局样式表。
3. 最彻底的：用 Shadow DOM 把整个页面隔离，代价是样式调试麻烦一些。

另外建议把深色主题的色值、字体、发光阴影提取到 `packages/styles/`，方便门户统一调整外观。

## 八、部署与集成

推荐让浏览器只跟门户同域通信，nginx 转发到引擎：

```nginx
location /system-N/ {
    proxy_pass http://<前端静态目录或开发服务>/;
}

location /api/k8s/ {
    proxy_pass http://10.166.33.158:18080/api/k8s/;
    proxy_buffering off;          # SSE 必须关掉，否则事件会被缓冲
    proxy_read_timeout 3600s;
}
```

`proxy_buffering off` 这条很关键，SSE 走的是长连接，nginx 默认的缓冲会让事件卡住不推给浏览器。

这样做的好处：前端代码里只写相对路径 `/api/k8s`，不用关心引擎 IP；门户是 https 时也不会因为引擎是 http 而被浏览器按混合内容拦掉。

门户入口两种方式：菜单里放一个外链或子路由，或者在他们页面里用 iframe 引用。如果要共享登录态或者和其他视图做交互联动，就得走组件化而不是 iframe，那属于另一档工作量。

## 九、实施步骤

| 阶段 | 内容 | 产出 |
| --- | --- | --- |
| 1 | 在 `apps/system-N` 搭骨架：vue3 + vite + ts + router + tailwind + motion-v | 空页面能起来 |
| 2 | 复制 `api/` `types/` `utils/`，数据源改从 `packages/config` 取 | 接口能打通 |
| 3 | 写 `useClusterStream`，接上 SSE，控制台能打印事件 | 数据流跑通 |
| 4 | 写 7 个组件，逐个对照现有实现 | 界面完整 |
| 5 | 写 `useFlightQueue`，接飞行动画与决策面板坐标 | 动画对齐 |
| 6 | 组装 `views/SchedulerDisplay.vue` 与路由 | 功能对齐 |
| 7 | 样式隔离与主题对齐，接入门户菜单 | 可交付 |
| 8 | 按下方清单回归 | 验收通过 |
| 9 | 停用旧 React 版，仓库归档 **（已完成 2026-09-21，见 tag `react-final`）** | 收尾 |

## 十、回归验收清单

前端目前没有自动化测试，只能人工过一遍。迁移后按下表逐项确认：

- 点「创建测试 Pod ×10」，队列里出现 10 个，每 2 秒放行一个
- 节点卡片上出现飞行动画，起点是决策面板，终点是目标节点
- 决策明细逐条推进，能点上一个/下一个翻阅，回看时新决策不打断，出现「有 N 条新决策」
- 决策明细保留最近 60 条，刷新页面后能向前翻看旧记录
- 明细里 Pod 名占一行，节点标签和类型标签在第二行（不随节点名长短换行）
- 节点卡片显示 CPU/内存占用、Pod 列表，本页面创建的 Pod 有删除按钮，其他 Pod 只读
- 节点顺序为 master 第一，其余按名字升序
- 失败区能显示调度器判定不可调度的 Pod 及原因
- 日志终端能看到 watch 事件、放行记录、自动清理记录
- 测试 Pod 被回收后约 10 秒从集群和页面消失
- 断网或代理重启后能自动重连

## 十一、风险

飞行动画是最大的风险点。`useSchedulerEngine` 里有队列、定时器和大量 ref，跨框架重写后行为细节容易走样，需要对着现有实现逐条调。

没有测试兜底。前端没有单测，迁移后完全靠上面的清单人工回归。

样式冲突。门户或其他子系统的全局样式可能影响这个页面，反之亦然，需要尽早拿到门户的技术栈再定隔离方案。

时机。当前 React 版能正常演示，迁移期间会有两类实现并存，建议安排在演示窗口之外。

## 十二、工作量

需要重写的约 1800 行，可直接复用的约 290 行，丢弃约 225 行。熟手两到三天，其中飞行动画和样式隔离占大头。

后端不需要改动：`server/` 目录下的代理继续以 systemd 常驻 master，接口契约见 `docs/k8s-backend-contract.md`。
