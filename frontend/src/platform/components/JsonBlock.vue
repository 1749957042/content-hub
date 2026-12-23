<!-- 冻结区。展示一段 JSON 数据（输入、输出、错误详情）。 -->
<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ value: unknown; maxHeight?: string }>()
const text = computed(() =>
  typeof props.value === 'string' ? props.value : JSON.stringify(props.value ?? null, null, 2),
)
</script>

<template>
  <pre class="json-block" :style="{ maxHeight: maxHeight ?? '320px' }">{{ text }}</pre>
</template>

<style scoped>
.json-block {
  margin: 0;
  padding: 10px 12px;
  overflow: auto;
  font-family: ui-monospace, 'Cascadia Code', Menlo, Consolas, monospace;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-all;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}
</style>
