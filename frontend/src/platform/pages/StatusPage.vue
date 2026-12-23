<!-- 冻结区。系统状态：主 Agent、执行器在不在线，任务排队情况，有没有坏掉的子 Agent 和流程。 -->
<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { api, unwrap, type Schemas } from '@/platform/api'
import { JOB_STATUS, RUNS_ON, statusOf } from '@/platform/format'
import PageHeader from '@/platform/components/PageHeader.vue'
import TimeText from '@/platform/components/TimeText.vue'
import { usePolling } from '@/platform/polling'

const status = ref<Schemas['StatusView']>()
const { loading, refresh } = usePolling(async () => {
  status.value = await unwrap(api.GET('/api/status'))
}, 10000)

const queue = computed(() => {
  const jobs = (status.value?.queue?.jobs ?? {}) as Record<string, number>
  return ['queued', 'running', 'waiting', 'waiting_human', 'uncertain'].map((key) => ({
    key,
    label: statusOf(JOB_STATUS, key).label,
    count: jobs[key] ?? 0,
    alarm: (key === 'waiting_human' || key === 'uncertain') && (jobs[key] ?? 0) > 0,
  }))
})

const problems = computed(() => {
  if (!status.value) return []
  return [
    ...status.value.broken_agents.map((item) => `子 Agent「${item.name}」加载失败：${item.reason}`),
    ...status.value.flow_problems
      .filter((item) => item.level === 'error')
      .map((item) => `流程「${item.flow}」：${item.message}`),
    ...status.value.schedule_problems.filter((item) => item.startsWith('错误')),
    ...status.value.paused_agents.map((name) => `子 Agent「${name}」已暂停（到「子 Agent」页面恢复）`),
  ]
})

async function sendTestAlert() {
  await unwrap(api.POST('/api/alerts/test'))
  ElMessage.success('已发送，10 秒内会出现在飞书告警群里')
}

async function toggleWorker(worker: Schemas['WorkerView']) {
  const path = worker.enabled ? '/api/workers/{worker_id}/disable' : '/api/workers/{worker_id}/enable'
  await unwrap(api.POST(path, { params: { path: { worker_id: worker.id } } }))
  await refresh()
}
</script>

<template>
  <div>
    <PageHeader title="系统状态" description="每 10 秒自动刷新。任何一项变红，飞书告警群里也会收到消息。">
      <el-button :loading="loading" @click="refresh">刷新</el-button>
      <el-button @click="sendTestAlert">发一条测试告警</el-button>
    </PageHeader>

    <template v-if="status">
      <el-alert
        v-for="problem in problems"
        :key="problem"
        :title="problem"
        type="error"
        show-icon
        :closable="false"
        class="mb"
      />

      <el-row :gutter="16" class="mb">
        <el-col :xs="24" :md="8">
          <el-card shadow="never">
            <template #header>主 Agent</template>
            <div class="big" :class="status.engine.online ? 'ok' : 'bad'">
              {{ status.engine.online ? '运行中' : '已停止' }}
            </div>
            <div class="muted">最后心跳 <TimeText :value="status.engine.last_seen_at" /></div>
            <div class="muted">版本 {{ status.version }} · 环境 {{ status.env }}</div>
          </el-card>
        </el-col>
        <el-col :xs="24" :md="16">
          <el-card shadow="never">
            <template #header>任务</template>
            <div class="queue">
              <div v-for="item in queue" :key="item.key" class="queue__item" :class="{ bad: item.alarm }">
                <div class="big">{{ item.count }}</div>
                <div class="muted">{{ item.label }}</div>
              </div>
              <div class="queue__item">
                <div class="big" :class="status.open_alerts ? 'bad' : ''">{{ status.open_alerts }}</div>
                <div class="muted">未处理告警</div>
              </div>
            </div>
          </el-card>
        </el-col>
      </el-row>

      <el-card shadow="never">
        <template #header>执行器（服务器、Windows 发布电脑）</template>
        <el-empty v-if="!status.workers.length" description="还没有执行器连上来" />
        <el-table v-else :data="status.workers" size="small">
          <el-table-column label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="row.online ? 'success' : 'danger'" size="small">
                {{ row.online ? '在线' : '离线' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="id" label="名称" min-width="140" />
          <el-table-column prop="hostname" label="主机" min-width="140" />
          <el-table-column label="能跑" min-width="160">
            <template #default="{ row }">
              {{ row.capabilities.map((item: string) => RUNS_ON[item] ?? item).join('、') }}
            </template>
          </el-table-column>
          <el-table-column label="正在跑" width="80">
            <template #default="{ row }">{{ (row.info.running_jobs ?? []).length }}</template>
          </el-table-column>
          <el-table-column label="待补发" width="80">
            <template #default="{ row }">{{ row.info.outbox ?? 0 }}</template>
          </el-table-column>
          <el-table-column prop="version" label="版本" min-width="160" />
          <el-table-column label="最后心跳" min-width="170">
            <template #default="{ row }"><TimeText :value="row.last_seen_at" /></template>
          </el-table-column>
          <el-table-column label="" width="110" fixed="right">
            <template #default="{ row }">
              <el-popconfirm
                :title="row.enabled ? '停用后它不再领新任务，确定？' : '确定启用？'"
                @confirm="toggleWorker(row)"
              >
                <template #reference>
                  <el-button link :type="row.enabled ? 'danger' : 'primary'">
                    {{ row.enabled ? '停用' : '启用' }}
                  </el-button>
                </template>
              </el-popconfirm>
            </template>
          </el-table-column>
        </el-table>
      </el-card>
    </template>
    <el-skeleton v-else :rows="6" animated />
  </div>
</template>

<style scoped>
.mb {
  margin-bottom: 16px;
}
.big {
  font-size: 26px;
  font-weight: 600;
  line-height: 1.3;
  font-variant-numeric: tabular-nums;
}
.ok {
  color: var(--el-color-success);
}
.bad,
.bad .big {
  color: var(--el-color-danger);
}
.muted {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  margin-top: 4px;
}
.queue {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 8px;
}
@media (max-width: 900px) {
  .queue {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
</style>
