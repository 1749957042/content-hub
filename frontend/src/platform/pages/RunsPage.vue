<!-- 冻结区。流程运行列表：按业务编号搜索、按状态筛选。 -->
<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { api, unwrap, type Schemas } from '@/platform/api'
import { RUN_STATUS } from '@/platform/format'
import PageHeader from '@/platform/components/PageHeader.vue'
import StatusTag from '@/platform/components/StatusTag.vue'
import TimeText from '@/platform/components/TimeText.vue'
import { usePolling } from '@/platform/polling'

const route = useRoute()
const router = useRouter()
const filters = reactive({
  q: String(route.query.q ?? ''),
  status: String(route.query.status ?? ''),
  flow_id: String(route.query.flow_id ?? ''),
})
const page = ref(1)
const pageSize = 50
const rows = ref<Schemas['RunSummary'][]>([])
const total = ref(0)
const flows = ref<Schemas['FlowView'][]>([])

async function load() {
  const data = await unwrap(
    api.GET('/api/runs', {
      params: {
        query: {
          q: filters.q || undefined,
          status: filters.status || undefined,
          flow_id: filters.flow_id || undefined,
          limit: pageSize,
          offset: (page.value - 1) * pageSize,
        },
      },
    }),
  )
  rows.value = data.items
  total.value = data.total
}

const { loading, refresh } = usePolling(load, 5000)
unwrap(api.GET('/api/flows')).then((data) => (flows.value = data))

watch(
  () => ({ ...filters }),
  () => {
    page.value = 1
    router.replace({ query: Object.fromEntries(Object.entries(filters).filter(([, value]) => value)) })
    refresh()
  },
)
</script>

<template>
  <div>
    <PageHeader title="流程运行" description="每一条业务（如一条成片）走一遍流程就是一次运行。点进去能看到每一步的详情。">
      <el-button :loading="loading" @click="refresh">刷新</el-button>
    </PageHeader>

    <el-form inline class="filters" @submit.prevent>
      <el-form-item>
        <el-input v-model.trim="filters.q" placeholder="搜业务编号，如 AB-1210-01-TK26" clearable style="width: 280px" />
      </el-form-item>
      <el-form-item>
        <el-select v-model="filters.status" placeholder="全部状态" clearable style="width: 140px">
          <el-option v-for="(item, key) in RUN_STATUS" :key="key" :label="item.label" :value="key" />
        </el-select>
      </el-form-item>
      <el-form-item>
        <el-select v-model="filters.flow_id" placeholder="全部流程" clearable style="width: 180px">
          <el-option v-for="flow in flows" :key="flow.id" :label="flow.title" :value="flow.id" />
        </el-select>
      </el-form-item>
    </el-form>

    <el-table :data="rows" size="small" @row-click="(row: Schemas['RunSummary']) => router.push(`/runs/${row.id}`)">
      <el-table-column label="状态" width="100">
        <template #default="{ row }"><StatusTag kind="run" :value="row.status" /></template>
      </el-table-column>
      <el-table-column prop="business_key" label="业务编号" min-width="200" />
      <el-table-column prop="flow_title" label="流程" min-width="140" />
      <el-table-column label="当前步骤" min-width="160">
        <template #default="{ row }">
          {{ row.status === 'succeeded' || row.status === 'cancelled' ? '-' : row.current_step_title }}
          <el-tag v-if="row.dry_run" size="small" type="info">预览</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="error" label="失败原因" min-width="240" show-overflow-tooltip />
      <el-table-column prop="started_by" label="谁启动的" min-width="140" show-overflow-tooltip />
      <el-table-column label="开始时间" min-width="170">
        <template #default="{ row }"><TimeText :value="row.created_at" /></template>
      </el-table-column>
    </el-table>

    <el-pagination
      v-if="total > pageSize"
      v-model:current-page="page"
      class="pager"
      layout="total, prev, pager, next"
      :page-size="pageSize"
      :total="total"
      @current-change="refresh"
    />
  </div>
</template>

<style scoped>
.filters {
  margin-bottom: 4px;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
:deep(.el-table__row) {
  cursor: pointer;
}
</style>
