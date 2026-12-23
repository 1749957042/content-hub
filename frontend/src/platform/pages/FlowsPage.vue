<!-- 冻结区。流程列表：每个流程的步骤图、是否可用、手动启动（默认预览模式）。 -->
<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { api, unwrap, type Schemas } from '@/platform/api'
import MermaidView from '@/platform/components/MermaidView.vue'
import PageHeader from '@/platform/components/PageHeader.vue'

const INPUT_HINT = '如 {"video_code": "AB-1210-01-TK26"}'
const router = useRouter()
const flows = ref<Schemas['FlowView'][]>([])
const loading = ref(true)
const dialog = reactive({ open: false, flow: null as Schemas['FlowView'] | null, key: '', input: '{}', dryRun: true })

async function load() {
  loading.value = true
  try {
    flows.value = await unwrap(api.GET('/api/flows'))
  } finally {
    loading.value = false
  }
}
load()

function openStart(flow: Schemas['FlowView']) {
  Object.assign(dialog, { open: true, flow, key: '', input: '{}', dryRun: true })
}

async function start() {
  let input: Record<string, unknown>
  try {
    input = JSON.parse(dialog.input || '{}')
  } catch {
    ElMessage.error('输入不是合法的 JSON')
    return
  }
  const result = await unwrap(
    api.POST('/api/flows/{flow_id}/runs', {
      params: { path: { flow_id: dialog.flow!.id } },
      body: { business_key: dialog.key, input, dry_run: dialog.dryRun },
    }),
  )
  dialog.open = false
  ElMessage.success(result.created ? '已启动' : '这个业务编号已经启动过，打开已有的那次')
  router.push(`/runs/${result.run_id}`)
}
</script>

<template>
  <div>
    <PageHeader
      title="流程"
      description="流程定义在 backend/workflows/flows/*.yaml，由架构组维护。灰色的是还没启用的（对应的子 Agent 还在开发）。"
    />
    <el-skeleton v-if="loading" :rows="6" animated />
    <el-collapse v-else>
      <el-collapse-item v-for="flow in flows" :key="flow.id" :name="flow.id">
        <template #title>
          <div class="flow-title">
            <el-tag :type="flow.active ? 'success' : 'info'" size="small">{{ flow.active ? '可用' : '未启用' }}</el-tag>
            <strong>{{ flow.title }}</strong>
            <span class="muted">{{ flow.id }} · {{ flow.description }}</span>
          </div>
        </template>
        <el-alert
          v-if="flow.inactive_reason"
          :title="flow.inactive_reason"
          type="info"
          :closable="false"
          class="mb"
        />
        <el-alert
          v-for="problem in flow.problems"
          :key="problem.message"
          :title="problem.message"
          :type="problem.level === 'error' ? 'error' : 'warning'"
          :closable="false"
          class="mb"
        />
        <MermaidView :code="flow.mermaid" />
        <el-table :data="flow.steps" size="small" class="mb">
          <el-table-column prop="name" label="步骤" width="160" />
          <el-table-column prop="title" label="说明" min-width="160" />
          <el-table-column prop="type" label="类型" width="80" />
          <el-table-column prop="agent" label="子 Agent" min-width="160" />
          <el-table-column label="去向" min-width="220">
            <template #default="{ row }">
              <span v-for="(target, outcome) in row.routes" :key="outcome" class="route">{{ outcome }} → {{ target }}</span>
            </template>
          </el-table-column>
          <el-table-column label="独占资源" min-width="160">
            <template #default="{ row }">{{ row.exclusive.join('、') || '-' }}</template>
          </el-table-column>
        </el-table>
        <el-button v-if="flow.active" type="primary" @click="openStart(flow)">手动启动</el-button>
      </el-collapse-item>
    </el-collapse>

    <el-dialog v-model="dialog.open" :title="`启动：${dialog.flow?.title ?? ''}`" width="560px">
      <el-form label-width="90px">
        <el-form-item label="业务编号" required>
          <el-input v-model.trim="dialog.key" placeholder="如 AB-1210-01-TK26。同一个编号只会启动一次" />
        </el-form-item>
        <el-form-item label="输入">
          <el-input v-model="dialog.input" type="textarea" :rows="6" :placeholder="INPUT_HINT" />
        </el-form-item>
        <el-form-item label="模式">
          <el-switch v-model="dialog.dryRun" active-text="预览（不产生外部动作）" inactive-text="正式" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog.open = false">取消</el-button>
        <el-button type="primary" :disabled="!dialog.key" @click="start">启动</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.flow-title {
  display: flex;
  gap: 10px;
  align-items: center;
  overflow: hidden;
}
.muted {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mb {
  margin-bottom: 12px;
}
.route {
  display: inline-block;
  margin-right: 10px;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
}
</style>
