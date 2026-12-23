<!-- 冻结区。画流程图（后端 /api/flows 返回的 mermaid 文本）。 -->
<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'

const props = defineProps<{ code: string }>()
const container = ref<HTMLDivElement>()
const failed = ref(false)
let counter = 0

async function draw() {
  if (!container.value) return
  try {
    const { default: mermaid } = await import('mermaid')
    mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', theme: 'neutral' })
    counter += 1
    const { svg } = await mermaid.render(`flow-${counter}-${Date.now()}`, props.code)
    container.value.innerHTML = svg
    failed.value = false
  } catch {
    failed.value = true
  }
}

onMounted(draw)
watch(() => props.code, draw)
</script>

<template>
  <div>
    <div v-show="!failed" ref="container" class="mermaid-view" />
    <pre v-if="failed" class="mermaid-fallback">{{ code }}</pre>
  </div>
</template>

<style scoped>
.mermaid-view {
  overflow-x: auto;
}
.mermaid-fallback {
  font-size: 12px;
  white-space: pre-wrap;
}
</style>
