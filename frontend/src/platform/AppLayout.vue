<!-- 冻结区。整体布局：左侧菜单（平台页面 + 自动发现的业务页面），右侧内容。 -->
<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import * as Icons from '@element-plus/icons-vue'

import { PLATFORM_MENU, type MenuItem } from '@/platform/menu'
import { useSessionStore } from '@/platform/stores/session'

const props = defineProps<{ businessMenu: MenuItem[] }>()
const route = useRoute()
const session = useSessionStore()
onMounted(session.load)

const activePath = computed(() => {
  if (route.path.startsWith('/runs/')) return '/runs'
  return route.path
})

const ENV_LABEL: Record<string, string> = { dev: '本机开发', test: '测试环境', prod: '' }

function icon(name: string) {
  return (Icons as Record<string, unknown>)[name] ?? Icons.Document
}

const groups = computed(() => [
  { title: '业务', items: props.businessMenu },
  { title: '平台', items: PLATFORM_MENU },
])
</script>

<template>
  <el-container class="layout">
    <el-aside width="208px" class="aside">
      <div class="brand">
        <span class="brand__name">QIMA 内容工厂</span>
        <el-tag v-if="ENV_LABEL[session.env]" size="small" type="warning">{{ ENV_LABEL[session.env] }}</el-tag>
      </div>
      <el-menu :default-active="activePath" router class="menu">
        <template v-for="group in groups" :key="group.title">
          <el-menu-item-group v-if="group.items.length" :title="group.title">
            <el-menu-item v-for="item in group.items" :key="item.path" :index="item.path">
              <el-icon><component :is="icon(item.icon)" /></el-icon>
              <span>{{ item.title }}</span>
            </el-menu-item>
          </el-menu-item-group>
        </template>
      </el-menu>
      <div class="user">{{ session.user || '未登录' }}</div>
    </el-aside>
    <el-main class="main">
      <router-view v-slot="{ Component }">
        <component :is="Component" :key="route.path" />
      </router-view>
    </el-main>
  </el-container>
</template>

<style scoped>
.layout {
  min-height: 100vh;
}
.aside {
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--el-border-color-lighter);
  background: var(--el-bg-color);
}
.brand {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 18px 20px 10px;
}
.brand__name {
  font-weight: 700;
  font-size: 15px;
  letter-spacing: 0.04em;
}
.menu {
  flex: 1;
  border-right: none;
}
.user {
  padding: 12px 20px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  border-top: 1px solid var(--el-border-color-lighter);
}
.main {
  padding: 24px 28px;
  background: var(--el-bg-color-page);
}
</style>
