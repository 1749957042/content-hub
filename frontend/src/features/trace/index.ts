// 业务页面示例：全链路查询（需求 A6）。新建业务页面照这个文件夹的样子做。
import type { Feature } from '@/platform'

export const feature: Feature = {
  path: '/trace',
  title: '全链路查询',
  icon: 'Search',
  order: 10,
  component: () => import('./TracePage.vue'),
}
