<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { Sparkles, X } from 'lucide-vue-next'
import AppleSideDock from '@/components/AppleSideDock.vue'
import CopilotPanel from '@/components/CopilotPanel.vue'
import { useCopilotStore } from '@/stores/copilot'
import { api } from '@/api/client'

const route = useRoute()
const copilot = useCopilotStore()
const apiHealthy = ref<boolean | null>(null)
const dbName = ref('amazon_3c_dss')

async function checkHealth() {
  try {
    const res = await api.getHealth()
    apiHealthy.value = res.status === 'ok'
    dbName.value = res.database
    const alerts = await api.getAlerts()
    copilot.activeAlertCount = alerts.filter((a) => a.status !== 'resolved').length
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

onMounted(() => {
  checkHealth()
  window.addEventListener('keydown', handleKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleKeydown)
})
</script>

<template>
  <div class="min-h-screen w-full ambient-canvas relative overflow-x-hidden">
    <!-- 左侧垂直悬浮液态玻璃 Apple Dock -->
    <AppleSideDock :api-healthy="apiHealthy" :db-name="dbName" />

    <!-- 主内容区域：解放完整宽屏视野，左侧留出悬浮 Dock 呼吸安全区 -->
    <main class="min-h-screen w-full pl-[104px] pr-6 md:pr-12 py-8">
      <div class="mx-auto max-w-[1360px]">
        <router-view v-slot="{ Component }">
          <transition name="page-fade" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </div>
    </main>

    <!-- 右下角极精致液态玻璃 AI 副驾驶悬浮胶囊（去掉冗余按键符号） -->
    <transition name="page-fade">
      <button
        v-if="route.name !== 'copilot' && !copilot.drawerOpen"
        type="button"
        @click="copilot.toggleDrawer(true)"
        class="fixed bottom-6 right-7 z-30 liquid-glass flex items-center gap-2.5 rounded-full py-2.5 pl-3.5 pr-5 cursor-pointer transition-all duration-200 hover:-translate-y-0.5 hover:shadow-[0_20px_42px_-10px_rgba(0,113,227,0.28)]"
      >
        <span
          class="flex h-7 w-7 items-center justify-center rounded-full bg-gradient-to-b from-[#0A84FF] to-[#0071E3] text-white shadow-[0_4px_12px_rgba(0,113,227,0.4)]"
        >
          <Sparkles class="h-3.5 w-3.5" />
        </span>
        <span class="text-[14px] font-medium text-slate-900">AI 副驾驶</span>
      </button>
    </transition>

    <!-- 右侧滑出液态玻璃 AI 副驾驶抽屉（方案 1A） -->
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
        class="fixed top-4 right-4 bottom-4 z-50 w-[calc(100vw-32px)] max-w-[450px] liquid-glass rounded-[26px] overflow-hidden flex flex-col"
      >
        <button
          type="button"
          @click="copilot.toggleDrawer(false)"
          aria-label="关闭 AI 副驾驶"
          class="absolute top-4 right-4 z-20 flex h-8 w-8 cursor-pointer items-center justify-center rounded-full bg-slate-900/[0.05] text-slate-500 hover:bg-slate-900/[0.1] hover:text-slate-900 transition"
        >
          <X class="h-4 w-4" />
        </button>
        <CopilotPanel />
      </div>
    </transition>
  </div>
</template>
