<!-- 冻结区。子 Agent 列表：负责人、在哪跑、近 24 小时成功失败数、暂停和恢复。 -->
<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { api, unwrap, type Schemas } from '@/platform/api'
import { RUNS_ON, SIDE_EFFECTS } from '@/platform/format'
import PageHeader from '@/platform/components/PageHeader.vue'
import { usePolling } from '@/platform/polling'

const data = ref<Schemas['AgentList']>()
const { loading, refresh } = usePolling(async () => {
  data.value = await unwrap(api.GET('/api/agents'))
}, 15000)

async function pause(agent: Schemas['AgentView']) {
  const { value } = await ElMessageBox.prompt(`暂停后「${agent.title}」的任务都会停下来排队。原因：`, '暂停子 Agent', {
    type: 'warning',
  })
  await unwrap(api.POST('/api/agents/{name}/pause', { params: { path: { name: agent.name } }, body: { reason: value ?? '' } }))
  ElMessage.success('已暂停')
  await refresh()
}

async function resume(agent: Schemas['AgentView']) {
  await ElMessageBox.confirm(`确认问题已经修好，恢复「${agent.title}」？`, '恢复', { type: 'warning' })
  await unwrap(api.POST('/api/agents/{name}/resume', { params: { path: { name: agent.name } } }))
  ElMessage.success('已恢复，排队的任务会继续执行')
  await refresh()
}
</script>

<template>
  <div>
    <PageHeader title="子 Agent" description="每个子 Agent 负责流程里的一步。连续卡在页面同一步会被自动暂停，修好后在这里恢复。">
      <el-button :loading="loading" @click="refresh">刷新</el-button>
    </PageHeader>
    <template v-if="data">
      <el-alert
        v-for="item in data.broken"
        :key="item.name"
        :title="`「${item.name}」加载失败：${item.reason}`"
        type="error"
        :closable="false"
        class="mb"
      />
      <el-table :data="data.items" size="small">
        <el-table-column label="名称" min-width="200">
          <template #default="{ row }">
            <div><strong>{{ row.title }}</strong></div>
            <div class="muted">{{ row.name }}</div>
          </template>
        </el-table-column>
        <el-table-column prop="owner" label="负责人" width="100" />
        <el-table-column label="在哪跑" width="140">
          <template #default="{ row }">{{ RUNS_ON[row.runs_on] }}</template>
        </el-table-column>
        <el-table-column label="外部动作" width="100">
          <template #default="{ row }">
            <el-tag :type="row.side_effects === 'external' ? 'warning' : 'info'" size="small">
              {{ SIDE_EFFECTS[row.side_effects] }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="近 24 小时" min-width="160">
          <template #default="{ row }">
            <span class="ok">成功 {{ row.stats_24h.succeeded ?? 0 }}</span>
            <span class="bad">失败 {{ row.stats_24h.failed ?? 0 }}</span>
            <span v-if="row.stats_24h.waiting_human" class="warn">等人 {{ row.stats_24h.waiting_human }}</span>
          </template>
        </el-table-column>
        <el-table-column label="用在" min-width="140">
          <template #default="{ row }">{{ row.used_in_flows.join('、') || '-' }}</template>
        </el-table-column>
        <el-table-column label="状态" min-width="200">
          <template #default="{ row }">
            <template v-if="row.paused">
              <el-tag type="danger" size="small">已暂停</el-tag>
              <div class="muted">{{ row.paused_reason }}</div>
            </template>
            <el-tag v-else type="success" size="small">正常</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="" width="90" fixed="right">
          <template #default="{ row }">
            <el-button v-if="row.paused" link type="primary" @click="resume(row)">恢复</el-button>
            <el-button v-else link type="danger" @click="pause(row)">暂停</el-button>
          </template>
        </el-table-column>
      </el-table>
    </template>
    <el-skeleton v-else :rows="6" animated />
  </div>
</template>

<style scoped>
.mb {
  margin-bottom: 12px;
}
.muted {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.ok,
.bad,
.warn {
  margin-right: 10px;
  font-variant-numeric: tabular-nums;
}
.ok {
  color: var(--el-color-success);
}
.bad {
  color: var(--el-color-danger);
}
.warn {
  color: var(--el-color-warning);
}
</style>
