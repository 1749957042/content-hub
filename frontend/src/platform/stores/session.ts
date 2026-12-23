// 冻结区。当前登录的人和运行环境。
import { defineStore } from 'pinia'
import { ref } from 'vue'

import { api, unwrap } from '@/platform/api'

export const useSessionStore = defineStore('session', () => {
  const user = ref('')
  const env = ref('')

  async function load() {
    const me = await unwrap(api.GET('/api/me'), { quiet: true }).catch(() => null)
    if (me) {
      user.value = me.user
      env.value = me.env
    }
  }

  return { user, env, load }
})
