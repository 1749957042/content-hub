<!-- 冻结区。状态标签：<StatusTag kind="run" :value="run.status" /> -->
<script setup lang="ts">
import { computed } from 'vue'

import { ALERT_LEVEL, JOB_STATUS, RUN_STATUS, statusOf } from '@/platform/format'

const props = defineProps<{ kind: 'run' | 'job' | 'alert'; value: string }>()

const MAPS = { run: RUN_STATUS, job: JOB_STATUS, alert: ALERT_LEVEL }
const status = computed(() => statusOf(MAPS[props.kind], props.value))
</script>

<template>
  <el-tag :type="status.type" size="small" effect="light">{{ status.label }}</el-tag>
</template>
