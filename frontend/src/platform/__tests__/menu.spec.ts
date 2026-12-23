import { describe, expect, it, vi } from 'vitest'

import { collectFeatures, featureMenu, type Feature } from '@/platform/menu'

const page = () => Promise.resolve({ default: {} })

function feature(path: string, order?: number): { feature: Feature } {
  return { feature: { path, title: path, order, component: page } }
}

describe('业务页面自动发现', () => {
  it('按 order 排序', () => {
    const features = collectFeatures({
      'a/index.ts': feature('/b', 20),
      'b/index.ts': feature('/a', 10),
    })
    expect(features.map((item) => item.path)).toEqual(['/a', '/b'])
  })

  it('和平台页面冲突、重复、没导出的都跳过，不影响别的页面', () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => {})
    const features = collectFeatures({
      'a/index.ts': feature('/runs'),
      'b/index.ts': feature('/ok'),
      'c/index.ts': feature('/ok'),
      'd/index.ts': {},
      'e/index.ts': feature('no-slash'),
    })
    expect(features.map((item) => item.path)).toEqual(['/ok'])
    expect(error).toHaveBeenCalledTimes(4)
    error.mockRestore()
  })

  it('没写图标用默认图标', () => {
    expect(featureMenu([feature('/x').feature])[0]?.icon).toBe('Document')
  })
})
