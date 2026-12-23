import { mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { describe, expect, it } from 'vitest'

import StatusTag from '@/platform/components/StatusTag.vue'
import TimeText from '@/platform/components/TimeText.vue'

describe('公共组件', () => {
  it('状态标签显示中文', () => {
    const wrapper = mount(StatusTag, {
      props: { kind: 'job', value: 'uncertain' },
      global: { plugins: [ElementPlus] },
    })
    expect(wrapper.text()).toBe('结果不确定')
  })

  it('时间显示沙特时间', () => {
    const wrapper = mount(TimeText, { props: { value: '2026-12-22T22:00:00' } })
    expect(wrapper.text()).toBe('2026/12/23 01:00:00')
  })
})
