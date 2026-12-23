import { describe, expect, it } from 'vitest'

import { formatRiyadh, fromNow, statusOf, RUN_STATUS } from '@/platform/format'

describe('时间显示按沙特时间', () => {
  it('后端返回的 UTC 时间（不带 Z）转成沙特时间', () => {
    expect(formatRiyadh('2026-12-22T18:30:00')).toBe('2026/12/22 21:30:00')
  })

  it('带时区的时间也能正确转换', () => {
    expect(formatRiyadh('2026-12-22T18:30:00+00:00')).toBe('2026/12/22 21:30:00')
  })

  it('空值显示短横线', () => {
    expect(formatRiyadh(null)).toBe('-')
  })

  it('相对时间', () => {
    const now = new Date('2026-12-22T18:30:00Z')
    expect(fromNow('2026-12-22T18:25:00', now)).toBe('5 分钟前')
    expect(fromNow('2026-12-22T15:30:00', now)).toBe('3 小时前')
  })
})

describe('状态显示中文', () => {
  it('认识的状态', () => {
    expect(statusOf(RUN_STATUS, 'waiting_human').label).toBe('等人处理')
  })

  it('不认识的状态原样显示，不报错', () => {
    expect(statusOf(RUN_STATUS, 'something_new').label).toBe('something_new')
  })
})
