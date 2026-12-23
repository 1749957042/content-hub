// 冻结区。业务页面怎么出现在左侧菜单：在 src/features/<名字>/index.ts 里导出 feature，就会被自动发现。
//
//   // src/features/trace/index.ts
//   import type { Feature } from '@/platform/menu'
//   export const feature: Feature = {
//     path: '/trace',
//     title: '全链路查询',
//     icon: 'Search',
//     order: 10,
//     component: () => import('./TracePage.vue'),
//   }
import type { Component } from 'vue'
import type { RouteRecordRaw } from 'vue-router'

export interface Feature {
  /** 网址，以 / 开头，全站唯一。如 /trace */
  path: string
  /** 菜单里显示的中文名 */
  title: string
  /** Element Plus 图标名，如 Search、VideoCamera（https://element-plus.org/zh-CN/component/icon.html） */
  icon?: string
  /** 排序，小的在前 */
  order?: number
  /** 页面组件，一律写成 () => import('./XxxPage.vue') */
  component: () => Promise<Component | { default: Component }>
}

export interface MenuItem {
  path: string
  title: string
  icon: string
  order: number
}

export const PLATFORM_MENU: MenuItem[] = [
  { path: '/', title: '系统状态', icon: 'Monitor', order: 0 },
  { path: '/runs', title: '流程运行', icon: 'List', order: 1 },
  { path: '/flows', title: '流程', icon: 'Share', order: 2 },
  { path: '/agents', title: '子 Agent', icon: 'Cpu', order: 3 },
  { path: '/alerts', title: '告警', icon: 'Bell', order: 4 },
]

const RESERVED = new Set(['/', '/runs', '/flows', '/agents', '/alerts'])

export function collectFeatures(modules: Record<string, { feature?: Feature }>): Feature[] {
  const features: Feature[] = []
  const seen = new Set<string>()
  for (const [file, module] of Object.entries(modules)) {
    const feature = module.feature
    if (!feature) {
      console.error(`${file} 没有导出 feature，已跳过`)
      continue
    }
    if (!feature.path.startsWith('/') || RESERVED.has(feature.path) || feature.path.startsWith('/runs/')) {
      console.error(`${file} 的 path「${feature.path}」不合规或和平台页面冲突，已跳过`)
      continue
    }
    if (seen.has(feature.path)) {
      console.error(`${file} 的 path「${feature.path}」和别的页面重复了，已跳过`)
      continue
    }
    seen.add(feature.path)
    features.push(feature)
  }
  return features.sort((a, b) => (a.order ?? 100) - (b.order ?? 100))
}

export function featureRoutes(features: Feature[]): RouteRecordRaw[] {
  return features.map((feature) => ({
    path: feature.path,
    component: feature.component,
    meta: { title: feature.title },
  }))
}

export function featureMenu(features: Feature[]): MenuItem[] {
  return features.map((feature, index) => ({
    path: feature.path,
    title: feature.title,
    icon: feature.icon ?? 'Document',
    order: feature.order ?? 100 + index,
  }))
}
