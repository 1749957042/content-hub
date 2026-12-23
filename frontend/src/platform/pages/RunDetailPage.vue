<!-- 冻结区。一次流程运行的详情：每一步的状态、输入输出、报错；人工确认、重试、跳过、取消。 -->
<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'

import { api, unwrap, type Schemas } from '@/platform/api'
import { ERROR_KIND, RUNS_ON } from '@/platform/format'
import JsonBlock from '@/platform/components/JsonBlock.vue'
import PageHeader from '@/platform/components/PageHeader.vue'
import StatusTag from '@/platform/components/StatusTag.vue'
import TimeText from '@/platform/components/TimeText.vue'
import { usePolling } from '@/platform/polling'

const route = useRoute()
const runId = computed(() => String(route.params.id))
const run = ref<Schemas['RunDetail']>()

const { refresh } = usePolling(async () => {
  run.value = await unwrap(api.GET('/api/runs/{run_id}', { params: { path: { run_id: runId.value } } }))
}, 4000)

const active = computed(() => run.value && ['running', 'waiting_human'].includes(run.value.status))

const OUTCOME_LABEL: Record<string, string> = {
  approved: '通过',
  rejected: '不通过',
  confirm: '确认',
  stop: '停止',
  timeout: '超时',
}

async function signal(step: string, outcome: string) {
  await ElMessageBox.confirm(`确定选择「${OUTCOME_LABEL[outcome] ?? outcome}」？`, '确认', { type: 'warning' })
  await unwrap(api.POST('/api/runs/{run_id}/signal', { params: { path: { run_id: runId.value } }, body: { step, outcome, data: {} } }))
  ElMessage.success('已提交')
  await refresh()
}

async function retry(job: Schemas['JobView']) {
  const warning =
    job.error_kind === 'uncertain' || job.error_kind === 'lost'
      ? '这一步之前「结果不确定」。请先到平台后台确认确实没发出去，否则会重复发布。确定重试？'
      : '确定重试这一步？'
  await ElMessageBox.confirm(warning, '重试', { type: 'warning' })
  await unwrap(api.POST('/api/jobs/{job_id}/retry', { params: { path: { job_id: job.id } } }))
  ElMessage.success('已重新排队')
  await refresh()
}

async function skip(job: Schemas['JobView']) {
  await ElMessageBox.confirm(`跳过「${job.item_key}」这一项，其余的继续？`, '跳过', { type: 'warning' })
  await unwrap(api.POST('/api/jobs/{job_id}/skip', { params: { path: { job_id: job.id } } }))
  await refresh()
}

async function cancel() {
  const { value } = await ElMessageBox.prompt('取消后这条流程不会再往下走。写一下原因：', '取消流程', {
    inputPlaceholder: '如：脚本作废，不发了',
    type: 'warning',
  })
  await unwrap(api.POST('/api/runs/{run_id}/cancel', { params: { path: { run_id: runId.value } }, body: { reason: value ?? '' } }))
  await refresh()
}

function canRetry(job: Schemas['JobView']) {
  return active.value || run.value?.status === 'failed'
    ? ['waiting_human', 'failed', 'uncertain'].includes(job.status) && job.step === run.value?.current_step
    : false
}
</script>

<template>
  <div v-if="run">
    <PageHeader :title="run.business_key" :description="`${run.flow_title} · ${run.id}`">
      <el-button v-if="active" type="danger" plain @click="cancel">取消流程</el-button>
      <el-button @click="refresh">刷新</el-button>
    </PageHeader>

    <el-descriptions :column="3" border size="small" class="mb">
      <el-descriptions-item label="状态"><StatusTag kind="run" :value="run.status" /></el-descriptions-item>
      <el-descriptions-item label="当前步骤">{{ run.current_step_title ?? '-' }}</el-descriptions-item>
      <el-descriptions-item label="模式">{{ run.dry_run ? '预览（不产生外部动作）' : '正式' }}</el-descriptions-item>
      <el-descriptions-item label="谁启动的">{{ run.started_by }}</el-descriptions-item>
      <el-descriptions-item label="开始"><TimeText :value="run.created_at" /></el-descriptions-item>
      <el-descriptions-item label="结束"><TimeText :value="run.finished_at" /></el-descriptions-item>
      <el-descriptions-item v-if="run.error" label="失败原因" :span="3">
        <span class="danger">{{ run.error }}</span>
      </el-descriptions-item>
    </el-descriptions>

    <el-card v-for="item in run.waiting" :key="item.step" shadow="never" class="mb waiting">
      <div class="waiting__row">
        <div><strong>{{ item.title }}</strong>：流程在等你操作</div>
        <div>
          <el-button
            v-for="outcome in item.outcomes.filter((name) => name !== 'timeout')"
            :key="outcome"
            :type="outcome === 'rejected' || outcome === 'stop' ? 'danger' : 'primary'"
            @click="signal(item.step, outcome)"
          >
            {{ OUTCOME_LABEL[outcome] ?? outcome }}
          </el-button>
        </div>
      </div>
    </el-card>

    <el-row :gutter="16">
      <el-col :xs="24" :lg="15">
        <el-card shadow="never" class="mb">
          <template #header>步骤</template>
          <el-table :data="run.jobs" size="small" row-key="id">
            <el-table-column type="expand">
              <template #default="{ row }">
                <div class="expand">
                  <div v-if="row.error_message" class="mb">
                    <div class="label">报错（{{ ERROR_KIND[row.error_kind ?? ''] ?? row.error_kind }}）</div>
                    <div class="danger">{{ row.error_message }}</div>
                  </div>
                  <div v-if="row.error_details?.log_tail" class="mb">
                    <div class="label">执行器日志（最后几十行）</div>
                    <JsonBlock :value="row.error_details.log_tail" />
                  </div>
                  <div v-if="row.error_details?.traceback" class="mb">
                    <div class="label">程序出错的位置</div>
                    <JsonBlock :value="row.error_details.traceback" />
                  </div>
                  <div class="label">输入</div>
                  <JsonBlock :value="row.input" class="mb" />
                  <template v-if="row.output">
                    <div class="label">输出</div>
                    <JsonBlock :value="row.output" />
                  </template>
                </div>
              </template>
            </el-table-column>
            <el-table-column label="步骤" min-width="160">
              <template #default="{ row }">
                {{ row.step_title }}
                <span v-if="row.item_key" class="muted">「{{ row.item_key }}」</span>
                <span v-if="row.visit > 1" class="muted">第 {{ row.visit }} 轮</span>
              </template>
            </el-table-column>
            <el-table-column label="状态" width="110">
              <template #default="{ row }"><StatusTag kind="job" :value="row.status" /></template>
            </el-table-column>
            <el-table-column label="第几次" width="80">
              <template #default="{ row }">{{ row.attempt }}/{{ row.max_attempts }}</template>
            </el-table-column>
            <el-table-column label="在哪跑" min-width="120">
              <template #default="{ row }">{{ row.lease_owner ?? RUNS_ON[row.runs_on] ?? row.runs_on }}</template>
            </el-table-column>
            <el-table-column prop="outcome" label="结果" width="100" />
            <el-table-column label="" width="120" fixed="right">
              <template #default="{ row }">
                <el-button v-if="canRetry(row)" link type="primary" @click.stop="retry(row)">重试</el-button>
                <el-button
                  v-if="row.step_type === 'map' && ['waiting_human', 'uncertain', 'queued'].includes(row.status) && active"
                  link
                  @click.stop="skip(row)"
                >
                  跳过
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="9">
        <el-card shadow="never" class="mb">
          <template #header>流水账</template>
          <el-timeline>
            <el-timeline-item
              v-for="event in run.events"
              :key="event.id"
              :timestamp="new Date(event.created_at + 'Z').toLocaleString('zh-CN', { timeZone: 'Asia/Riyadh', hour12: false })"
              size="small"
            >
              {{ event.message }}
              <span v-if="event.actor !== 'engine'" class="muted">（{{ event.actor }}）</span>
            </el-timeline-item>
          </el-timeline>
        </el-card>
        <el-card shadow="never">
          <template #header>流程输入</template>
          <JsonBlock :value="run.input" />
        </el-card>
      </el-col>
    </el-row>
  </div>
  <el-skeleton v-else :rows="8" animated />
</template>

<style scoped>
.mb {
  margin-bottom: 16px;
}
.muted {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.danger {
  color: var(--el-color-danger);
}
.label {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin-bottom: 4px;
}
.expand {
  padding: 4px 16px 4px 48px;
}
.waiting {
  border-color: var(--el-color-warning-light-5);
  background: var(--el-color-warning-light-9);
}
.waiting__row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
</style>
