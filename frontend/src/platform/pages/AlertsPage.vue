<!-- 冻结区。告警记录：和飞书群里收到的是同一批，在这里标记「已处理」。 -->
<script setup lang="ts">
import { ref, watch } from 'vue'

import { api, unwrap, type Schemas } from '@/platform/api'
import PageHeader from '@/platform/components/PageHeader.vue'
import StatusTag from '@/platform/components/StatusTag.vue'
import TimeText from '@/platform/components/TimeText.vue'
import { usePolling } from '@/platform/polling'

const status = ref<'open' | 'resolved' | ''>('open')
const rows = ref<Schemas['AlertView'][]>([])

const { loading, refresh } = usePolling(async () => {
  rows.value = await unwrap(api.GET('/api/alerts', { params: { query: { status: status.value || undefined } } }))
}, 10000)
watch(status, refresh)

async function resolve(alert: Schemas['AlertView']) {
  await unwrap(api.POST('/api/alerts/{alert_id}/resolve', { params: { path: { alert_id: alert.id } } }))
  await refresh()
}
</script>

<template>
  <div>
    <PageHeader title="告警" description="同一件事 30 分钟内只发一次飞书，这里能看到累计发生了几次。处理完点「已处理」。">
      <el-radio-group v-model="status">
        <el-radio-button value="open">未处理</el-radio-button>
        <el-radio-button value="resolved">已处理</el-radio-button>
        <el-radio-button value="">全部</el-radio-button>
      </el-radio-group>
      <el-button :loading="loading" @click="refresh">刷新</el-button>
    </PageHeader>
    <el-empty v-if="!rows.length" description="没有告警" />
    <el-table v-else :data="rows" size="small">
      <el-table-column type="expand">
        <template #default="{ row }">
          <pre class="body">{{ row.body || '（没有详情）' }}</pre>
          <div v-if="row.send_error" class="danger">飞书发送失败：{{ row.send_error }}</div>
        </template>
      </el-table-column>
      <el-table-column label="级别" width="80">
        <template #default="{ row }"><StatusTag kind="alert" :value="row.level" /></template>
      </el-table-column>
      <el-table-column prop="title" label="标题" min-width="300" show-overflow-tooltip />
      <el-table-column prop="count" label="次数" width="70" />
      <el-table-column prop="source" label="来源" width="120" />
      <el-table-column label="最近一次" min-width="170">
        <template #default="{ row }"><TimeText :value="row.last_at" /></template>
      </el-table-column>
      <el-table-column label="飞书" width="80">
        <template #default="{ row }">{{ row.sent_at ? '已发' : row.send_error ? '失败' : '待发' }}</template>
      </el-table-column>
      <el-table-column label="" width="140" fixed="right">
        <template #default="{ row }">
          <el-link v-if="row.link" :href="row.link" type="primary" class="link">去看看</el-link>
          <el-button v-if="row.status === 'open'" link type="primary" @click="resolve(row)">已处理</el-button>
          <span v-else class="muted">{{ row.resolved_by }}</span>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style scoped>
.body {
  margin: 0;
  padding: 4px 16px 4px 48px;
  white-space: pre-wrap;
  font-family: inherit;
  font-size: 13px;
}
.danger {
  padding-left: 48px;
  color: var(--el-color-danger);
}
.muted {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.link {
  margin-right: 10px;
}
</style>
