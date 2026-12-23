---
name: new-page
description: 新建或修改前端业务页面（如热点选题池、发布看板、数据看板）时使用。覆盖：页面放在哪、怎么出现在菜单、怎么调后端接口、要用哪些公共组件、要遵守的界面规范。
---

# 新建业务页面

## 1. 位置和注册

页面放在 `frontend/src/features/<英文名>/`，**不要**放进 `src/platform/`（冻结区）。

```
frontend/src/features/<英文名>/
├─ index.ts            导出 feature，页面自动出现在左侧菜单
├─ <名字>Page.vue      页面
├─ components/         只给这个页面用的组件（可选）
└─ __tests__/          复杂逻辑的测试（可选）
```

```ts
// index.ts
import type { Feature } from '@/platform'
export const feature: Feature = {
  path: '/英文网址',
  title: '中文菜单名',
  icon: 'Element Plus 图标名',
  order: 20,
  component: () => import('./XxxPage.vue'),
}
```

参考现成的例子：`src/features/trace/`。

## 2. 数据从哪来

1. 后端已经有接口：直接用 `api.GET('/api/biz/xxx', ...)`，用 `unwrap()` 取数据（出错自动弹中文提示）。
2. 后端没有接口：先在 `backend/src/qima_hub/api/business/<名字>.py` 写（参考 `trace.py`，返回值必须是 Pydantic 模型），然后在 `frontend/` 运行 `npm run gen:api` 生成类型。
3. 不要用 `fetch`、`axios`，不要手写接口类型。

## 3. 界面规范

- 只用 Element Plus 组件；时间用 `<TimeText>`（沙特时间）；状态用 `<StatusTag>`；标题栏用 `<PageHeader>`。
- 都从 `@/platform` 导入：`import { api, unwrap, PageHeader, TimeText, StatusTag, usePolling } from '@/platform'`
- 需要定时刷新的用 `usePolling(加载函数, 毫秒)`，离开页面自动停止。
- 发布、删除、停止这类按钮：`ElMessageBox.confirm` 二次确认，写清后果。
- 文字用中文、具体；空状态用 `<el-empty description="……">` 说明为什么空、该怎么办。
- 样式写在 `<style scoped>` 里。

## 4. 自检

```bash
cd frontend
npm run dev          # 打开 http://localhost:5173 看效果（后端要先 uv run qima-hub dev）
npm run lint && npm run type-check && npm run test
```

最后在根目录 `uv run scripts/check.py` 全部通过，再用 `ready-to-commit` 技能提交。
