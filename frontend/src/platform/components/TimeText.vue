<!-- 冻结区。显示时间（沙特时间），鼠标悬停显示「几分钟前」：<TimeText :value="run.created_at" /> -->
<script setup lang="ts">
import { computed } from 'vue'

import { formatRiyadh, fromNow } from '@/platform/format'

const props = defineProps<{ value: string | null | undefined }>()
const text = computed(() => formatRiyadh(props.value))
const relative = computed(() => fromNow(props.value))
</script>

<template>
  <span class="time-text" :title="relative">{{ text }}</span>
</template>

<style scoped>
.time-text {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
</style>
