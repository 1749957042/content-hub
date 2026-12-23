# 前端规范

> Vue 3 + TypeScript + Element Plus + Pinia + Vue Router + Vite。命令在 `frontend/` 下运行（Windows 上 `npm` 报错就用 `npm.cmd`，或者执行一次 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`）。

## 1. 结构

```
frontend/src/
├─ platform/            🔴 布局、接口客户端、公共组件、平台页面、全局样式
│   ├─ api.ts           调后端的唯一入口
│   ├─ format.ts        时间（沙特时间）、状态的中文显示
│   ├─ menu.ts          业务页面自动注册
│   ├─ components/      PageHeader、StatusTag、TimeText、JsonBlock、MermaidView
│   └─ pages/           系统状态、流程运行、流程、子 Agent、告警
├─ features/<名字>/     🟢 业务页面，一个文件夹一个
├─ router/              🟡 路由（业务页面自动发现）
└─ api/                 🟡 后端接口类型（自动生成，不要手改）
```

## 2. 写页面

- `<script setup lang="ts">`，不用选项式写法（lint 会拦）。
- 业务页面只从 `@/platform` 导入公共能力；页面之间不互相导入；只给本页面用的组件放 `features/<名字>/components/`。
- 需要新的公共组件：提给架构组放进 `platform/`，不要每个页面复制一份。

## 3. 调接口

```ts
import { api, unwrap } from '@/platform'

const topics = await unwrap(api.GET('/api/biz/topics', { params: { query: { type: '个股' } } }))
await unwrap(api.POST('/api/biz/topics/{topic_id}/pick', { params: { path: { topic_id: id } } }))
```

- 路径、参数、返回值都有类型，写错直接报错。后端改了接口：`npm run gen:api`。
- `unwrap` 出错时会弹出后端返回的中文说明；需要自己处理错误时用 `unwrap(..., { quiet: true })` 并 `catch`。
- 定时刷新用 `usePolling(加载函数, 毫秒)`。

## 4. 界面

- 组件只用 Element Plus。
- 时间一律 `<TimeText :value="..." />`（沙特时间，悬停显示「几分钟前」）。
- 状态一律 `<StatusTag kind="run|job|alert" :value="..." />`。
- 每个页面顶部 `<PageHeader title="…" description="一句话说明这个页面给谁看、看什么">`。
- 空状态用 `<el-empty description="…">` 说明为什么是空的、该怎么办。
- 会产生外部动作的按钮（发布、停止、删除、恢复）必须 `ElMessageBox.confirm` 二次确认，并写清后果。
- 阿拉伯语内容加 `dir="rtl"`。
- 样式写在 `<style scoped>`，颜色用 Element Plus 的变量（`var(--el-color-danger)`），不写死颜色值。
- 不用 `v-html`。

## 5. 测试

- 纯函数和复杂逻辑写测试：`features/<名字>/__tests__/*.spec.ts`（vitest）。
- 提交前 `npm run lint && npm run type-check && npm run test`。
