<!-- 全链路查询：输入脚本编号、成片编号、帖子 ID 或标题，看到脚本 → 成片 → 帖子 → 数据。 -->
<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { api, PageHeader, TimeText, unwrap, type Schemas } from '@/platform'

const route = useRoute()
const router = useRouter()
const query = ref(String(route.query.q ?? ''))
const result = ref<Schemas['TraceResponse']>()
const loading = ref(false)

async function search() {
  if (query.value.trim().length < 2) return
  loading.value = true
  router.replace({ query: { q: query.value } })
  try {
    result.value = await unwrap(api.GET('/api/biz/trace', { params: { query: { q: query.value.trim() } } }))
  } finally {
    loading.value = false
  }
}

if (query.value) search()
</script>

<template>
  <div>
    <PageHeader title="全链路查询" description="从任意一项找到其余四项：脚本、成片文件、封面、帖子、数据。" />
    <el-input
      v-model="query"
      size="large"
      placeholder="输入脚本编号（AB-1210-01）、成片编号（AB-1210-01-TK26）、帖子 ID 或标题里的一段字"
      clearable
      class="search"
      @keyup.enter="search"
    >
      <template #append>
        <el-button :loading="loading" @click="search">查询</el-button>
      </template>
    </el-input>

    <el-empty v-if="result && !result.items.length" description="没有找到。确认编号写对了，或者换个关键词试试" />

    <el-card v-for="item in result?.items ?? []" :key="item.script?.code ?? item.videos[0]?.code" shadow="never" class="item">
      <template #header>
        <div v-if="item.script" class="script">
          <strong>{{ item.script.code }}</strong>
          <span>{{ item.script.title_zh }}</span>
          <span class="ar" dir="rtl">{{ item.script.title_ar }}</span>
          <el-link v-if="item.script.doc_url" :href="item.script.doc_url" target="_blank" type="primary">脚本文档</el-link>
        </div>
        <span v-else class="muted">脚本表里没有这条脚本</span>
      </template>

      <el-table :data="item.videos" size="small">
        <el-table-column prop="code" label="成片编号" min-width="180" />
        <el-table-column prop="status" label="状态" width="100" />
        <el-table-column label="文件" width="120">
          <template #default="{ row }">
            <el-link v-if="row.video_url" :href="row.video_url" target="_blank">视频</el-link>
            <el-link v-if="row.cover_url" :href="row.cover_url" target="_blank" class="ml">封面</el-link>
          </template>
        </el-table-column>
        <el-table-column label="发布时间" min-width="170">
          <template #default="{ row }"><TimeText :value="row.published_at ?? row.planned_at" /></template>
        </el-table-column>
        <el-table-column label="帖子" min-width="120">
          <template #default="{ row }">
            <el-link v-if="row.post_url" :href="row.post_url" target="_blank" type="primary">打开帖子</el-link>
            <span v-else class="muted">还没有链接</span>
          </template>
        </el-table-column>
        <el-table-column label="最新数据" min-width="220">
          <template #default="{ row }">
            <template v-for="post in row.posts" :key="post.post_id">
              <span v-if="post.latest">
                播放 {{ post.latest.views ?? '-' }} · 赞 {{ post.latest.likes ?? '-' }}（{{ post.latest.day }}）
              </span>
            </template>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="item.runs.length" class="runs">
        <span class="muted">相关流程：</span>
        <router-link v-for="run in item.runs" :key="run.id" :to="`/runs/${run.id}`" class="ml">
          {{ run.flow_id }} · {{ run.business_key }}
        </router-link>
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.search {
  max-width: 720px;
  margin-bottom: 20px;
}
.item {
  margin-bottom: 16px;
}
.script {
  display: flex;
  gap: 12px;
  align-items: baseline;
  flex-wrap: wrap;
}
.ar {
  font-family: 'Noto Naskh Arabic', 'Segoe UI', sans-serif;
}
.muted {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.ml {
  margin-left: 10px;
}
.runs {
  margin-top: 12px;
  font-size: 13px;
}
</style>
