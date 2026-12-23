// 评审区。路由：平台页面固定在这里；业务页面从 src/features/*/index.ts 自动发现，不用在这里加。
import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import { collectFeatures, featureMenu, featureRoutes, type Feature } from '@/platform/menu'

const modules = import.meta.glob<{ feature?: Feature }>('../features/*/index.ts', { eager: true })
const features = collectFeatures(modules)

export const businessMenu = featureMenu(features)

const platformRoutes: RouteRecordRaw[] = [
  { path: '/', component: () => import('@/platform/pages/StatusPage.vue'), meta: { title: '系统状态' } },
  { path: '/runs', component: () => import('@/platform/pages/RunsPage.vue'), meta: { title: '流程运行' } },
  { path: '/runs/:id', component: () => import('@/platform/pages/RunDetailPage.vue'), meta: { title: '运行详情' } },
  { path: '/flows', component: () => import('@/platform/pages/FlowsPage.vue'), meta: { title: '流程' } },
  { path: '/agents', component: () => import('@/platform/pages/AgentsPage.vue'), meta: { title: '子 Agent' } },
  { path: '/alerts', component: () => import('@/platform/pages/AlertsPage.vue'), meta: { title: '告警' } },
]

export const router = createRouter({
  history: createWebHistory(),
  routes: [...platformRoutes, ...featureRoutes(features), { path: '/:pathMatch(.*)*', redirect: '/' }],
})

router.afterEach((to) => {
  const title = typeof to.meta.title === 'string' ? to.meta.title : ''
  document.title = title ? `${title} · QIMA 内容工厂` : 'QIMA 内容工厂'
})
