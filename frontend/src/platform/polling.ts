// 冻结区。页面定时刷新：离开页面自动停止，浏览器标签页隐藏时暂停。
import { onBeforeUnmount, onMounted, ref } from 'vue'

export function usePolling(task: () => Promise<unknown>, intervalMs = 5000) {
  const loading = ref(false)
  let timer: ReturnType<typeof setTimeout> | undefined
  let stopped = false

  async function tick() {
    if (stopped) return
    if (document.visibilityState === 'visible') {
      loading.value = true
      try {
        await task()
      } catch {
        // 错误已由 unwrap 弹出提示，这里只保证轮询继续
      } finally {
        loading.value = false
      }
    }
    if (!stopped) timer = setTimeout(tick, intervalMs)
  }

  async function refresh() {
    if (timer) clearTimeout(timer)
    await tick()
  }

  onMounted(tick)
  onBeforeUnmount(() => {
    stopped = true
    if (timer) clearTimeout(timer)
  })

  return { loading, refresh }
}
