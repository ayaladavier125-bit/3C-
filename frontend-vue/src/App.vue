<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { X } from 'lucide-vue-next'
import AppleSideDock from '@/components/AppleSideDock.vue'
import CopilotPanel from '@/components/CopilotPanel.vue'
import { useCopilotStore } from '@/stores/copilot'
import { api } from '@/api/client'

const route = useRoute()
const copilot = useCopilotStore()
const apiHealthy = ref<boolean | null>(null)
const dbName = ref('amazon_3c_dss')

async function syncGlobalBadges() {
  try {
    const [alerts, tickets] = await Promise.all([
      api.getAlerts().catch(() => null),
      api.getTickets().catch(() => null),
    ])
    if (alerts) {
      copilot.activeAlertCount = alerts.filter((a) => a.status !== 'resolved').length
    }
    if (tickets) {
      copilot.openTicketCount = tickets.filter(
        (t) => t.status !== 'closed' && (t.status === 'pending' || t.human_confirmation_status === 'unreviewed'),
      ).length
    }
  } catch {
    // 忽略局部徽标刷新失败
  }
}

async function checkHealth() {
  try {
    const res = await api.getHealth()
    apiHealthy.value = res.status === 'ok'
    dbName.value = res.database
    await syncGlobalBadges()
  } catch {
    apiHealthy.value = false
  }
}

function handleKeydown(e: KeyboardEvent) {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    if (route.name !== 'copilot') {
      copilot.toggleDrawer()
    }
  } else if (e.key === 'Escape' && copilot.drawerOpen) {
    copilot.toggleDrawer(false)
  }
}

watch(() => copilot.dataVersion, syncGlobalBadges)

onMounted(() => {
  checkHealth()
  window.addEventListener('keydown', handleKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleKeydown)
})
</script>

<template>
  <!-- 使用 overflow-x-clip 避免破坏子页面 position: sticky -->
  <div class="min-h-screen w-full ambient-canvas relative overflow-x-clip">
    <!-- 左侧垂直悬浮液态玻璃 Apple Dock -->
    <AppleSideDock :api-healthy="apiHealthy" :db-name="dbName" />

    <!-- 主内容区域：宽屏友好容器，移除右下角悬浮遮挡物，释放完整视野 -->
    <main class="min-h-screen w-full pl-[96px] pr-5 md:pr-8 py-5">
      <div class="mx-auto max-w-[1540px]">
        <router-view v-slot="{ Component }">
          <transition name="page-fade" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </div>
    </main>

    <!-- 右侧滑出液态玻璃 AI 副驾驶抽屉 -->
    <transition name="backdrop-fade">
      <div
        v-if="route.name !== 'copilot' && copilot.drawerOpen"
        @click="copilot.toggleDrawer(false)"
        class="fixed inset-0 z-40 bg-slate-950/[0.14] backdrop-blur-[2px]"
      ></div>
    </transition>

    <transition name="drawer-slide">
      <div
        v-if="route.name !== 'copilot' && copilot.drawerOpen"
        class="fixed top-4 right-4 bottom-4 z-50 w-[calc(100vw-32px)] liquid-glass rounded-[24px] overflow-hidden flex flex-col transition-[max-width] duration-300 ease-out"
        :class="copilot.drawerWide ? 'max-w-[900px]' : 'max-w-[580px]'"
      >
        <button
          type="button"
          @click="copilot.toggleDrawer(false)"
          aria-label="关闭 AI 副驾驶"
          class="absolute top-4 right-4 z-20 flex h-8 w-8 cursor-pointer items-center justify-center rounded-full bg-slate-900/[0.06] text-slate-600 hover:bg-slate-900/[0.12] hover:text-slate-950 transition"
        >
          <X class="h-4 w-4" />
        </button>
        <CopilotPanel />
      </div>
    </transition>
  </div>
</template>
