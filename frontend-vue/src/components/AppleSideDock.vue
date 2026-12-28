<script setup lang="ts">
import { useMotionValue } from 'motion-v'
import { useRoute, useRouter } from 'vue-router'
import {
  BellRing,
  Bot,
  KanbanSquare,
  LayoutGrid,
  Sparkles,
  Tags,
  TrendingUp,
} from 'lucide-vue-next'
import AppleSideDockItem from '@/components/AppleSideDockItem.vue'
import { useCopilotStore } from '@/stores/copilot'

defineProps<{
  apiHealthy: boolean | null
  dbName: string
}>()

const route = useRoute()
const router = useRouter()
const copilot = useCopilotStore()
const mouseY = useMotionValue(Infinity)

// 注：lucide-vue-next 0.469 兼容性——如无 MessageSquareSparkles 则改用 Sparkles
const navItems = [
  { name: 'overview', to: '/', label: '经营总览', icon: LayoutGrid },
  { name: 'competitors', to: '/competitors', label: '竞品监控', icon: Tags },
  { name: 'alerts', to: '/alerts', label: '预警雷达', icon: BellRing },
  { name: 'forecasts', to: '/forecasts', label: '预测补货', icon: TrendingUp },
  { name: 'tickets', to: '/tickets', label: '整改工单', icon: KanbanSquare },
  { name: 'copilot', to: '/copilot', label: 'AI 工作台', icon: Sparkles },
]

function onPointerMove(event: MouseEvent) {
  mouseY.set(event.clientY)
}

function onPointerLeave() {
  mouseY.set(Infinity)
}
</script>

<template>
  <aside
    class="fixed left-4 top-1/2 -translate-y-1/2 z-40 flex flex-col items-start select-none"
  >
    <nav
      aria-label="主导航"
      @mousemove="onPointerMove"
      @mouseleave="onPointerLeave"
      class="liquid-glass-dock flex w-[66px] flex-col items-start gap-2.5 rounded-[24px] py-3 pl-[11px] pr-2"
    >
      <!-- 顶部极简 3C 标识 -->
      <button
        type="button"
        @click="router.push('/')"
        title="Amazon 3C Intelligence"
        class="mb-1 flex h-[42px] w-[42px] cursor-pointer items-center justify-center rounded-[14px] bg-[#0F172A] text-white text-[13px] font-bold tracking-tight shadow-[inset_0_1px_0_rgba(255,255,255,0.22),0_6px_14px_-4px_rgba(15,23,42,0.4)] transition hover:scale-105"
      >
        3C
      </button>

      <!-- 6 大核心视图磁吸图标 -->
      <AppleSideDockItem
        v-for="item in navItems"
        :key="item.name"
        :label="item.label"
        :icon="item.icon"
        :mouse-y="mouseY"
        :active="route.name === item.name"
        :badge="
          item.name === 'alerts'
            ? copilot.activeAlertCount
            : item.name === 'tickets'
              ? copilot.openTicketCount
              : 0
        "
        @select="router.push(item.to)"
      />

      <!-- 细分隔线 -->
      <div class="my-0.5 ml-1 h-px w-[34px] bg-slate-900/[0.08]"></div>

      <!-- 快捷唤起右侧液态玻璃 AI 抽屉 -->
      <AppleSideDockItem
        v-if="route.name !== 'copilot'"
        :label="copilot.drawerOpen ? '收起 AI 副驾驶 (⌘K)' : 'AI 副驾驶 (⌘K)'"
        :icon="Bot"
        :mouse-y="mouseY"
        :active="copilot.drawerOpen"
        accent-variant="ai"
        @select="copilot.toggleDrawer()"
      />

      <!-- 数据库实时连接微光指示 -->
      <div
        class="group relative mt-0.5 flex h-6 w-[42px] items-center justify-center"
      >
        <span
          class="h-2 w-2 rounded-full transition-colors"
          :class="
            apiHealthy === true
              ? 'bg-[#10B981] shadow-[0_0_8px_rgba(16,185,129,0.75)]'
              : apiHealthy === false
                ? 'bg-[#E5484D] shadow-[0_0_8px_rgba(229,72,77,0.75)]'
                : 'bg-amber-400'
          "
        ></span>
        <span
          class="pointer-events-none absolute left-full ml-3.5 rounded-lg bg-[#0F172A]/92 px-2.5 py-1 text-[11px] font-medium text-white whitespace-nowrap opacity-0 transition-opacity group-hover:opacity-100"
        >
          {{ apiHealthy === true ? `已连接 ${dbName}` : '后端服务离线' }}
        </span>
      </div>
    </nav>
  </aside>
</template>
