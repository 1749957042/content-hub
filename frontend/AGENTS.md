# 前端规则

Vue 3（`<script setup lang="ts">`）+ TypeScript + Element Plus + Pinia + Vue Router。所有命令在 `frontend/` 下运行（Windows 上 `npm` 报错就用 `npm.cmd`）。

## 目录

| 目录 | 是什么 | 能不能改 |
| --- | --- | --- |
| `src/platform/` | 平台：布局、接口客户端、公共组件、平台页面（状态、流程运行、子 Agent、告警） | 🔴 冻结区 |
| `src/features/<名字>/` | 业务页面，一个文件夹一个 | 🟢 自己负责的 |
| `src/router/` | 路由（业务页面自动发现，一般不用改） | 🟡 评审区 |
| `src/api/` | 后端接口的类型，**自动生成，不要手改** | 🟡 评审区 |

## 新建业务页面

用 `new-page` 技能，或照 `src/features/trace/` 的样子：

```
src/features/topic_pool/
├─ index.ts          导出 feature（网址、菜单名、图标、排序），自动出现在左侧菜单
├─ TopicPoolPage.vue 页面
└─ components/       只给这个页面用的小组件（可选）
```

```ts
// index.ts
import type { Feature } from '@/platform'
export const feature: Feature = {
  path: '/topics',
  title: '热点选题池',
  icon: 'TrendCharts',
  order: 20,
  component: () => import('./TopicPoolPage.vue'),
}
```

## 硬规则（lint 会拦）

1. 调后端只用 `import { api, unwrap } from '@/platform'`：类型自动生成，字段写错会直接报错。不用 `fetch`、`axios`。
2. 后端接口变了：`npm run gen:api` 重新生成类型，再改页面。
3. 业务页面之间不互相 import；公共的东西请架构组放进 `src/platform/`。
4. UI 组件只用 Element Plus，不加别的 UI 库；不加新的 npm 包（需要就在 PR 里说明）。
5. 不用 `any`；不用 `v-html`（防止注入）；不写全局样式，用 `<style scoped>`。
6. 时间一律用 `<TimeText>` 或 `formatRiyadh()` 显示（沙特时间）；状态用 `<StatusTag>`。
7. 界面文字用中文，提示要具体（「成片编号格式不对，应该像 AB-1210-01-TK26」而不是「输入错误」）。
8. 会产生外部动作的按钮（发布、删除、停止）必须二次确认（`ElMessageBox.confirm`）。

## 测试和检查

- 纯函数、复杂逻辑写测试：`src/features/<名字>/__tests__/*.spec.ts`
- 提交前：`npm run lint && npm run type-check && npm run test`（或在根目录 `uv run scripts/check.py`）
