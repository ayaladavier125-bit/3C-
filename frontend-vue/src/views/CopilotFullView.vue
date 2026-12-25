<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ChevronDown, ChevronUp, Play, ShieldCheck, Wrench } from 'lucide-vue-next'
import { api } from '@/api/client'
import CopilotPanel from '@/components/CopilotPanel.vue'
import { useCopilotStore } from '@/stores/copilot'
import { cleanSkuTitle } from '@/utils/format'
import type { CopilotToolSpec } from '@/types/api'

const copilot = useCopilotStore()
const tools = ref<CopilotToolSpec[]>([])
const toolsExpanded = ref(false)

const demoScripts = [
  {
    title: '实时止损闭环',
    desc: '针对 SIM-002 包装破损差评，自动诊断并派发整改工单。',
    action: async () => {
      const alerts = await api.getAlerts({ sku_id: 'SIM-002' })
      if (alerts.length) {
        await copilot.runAlertDiagnosis(
          alerts[0].alert_id,
          `${alerts[0].sku_id} ${cleanSkuTitle(alerts[0].sku_title)}`,
        )
      } else {
        await copilot.sendChat('分析 SIM-002 近期差评原因并给出整改建议', 'SIM-002')
      }
    },
  },
  {
    title: '预测与智能补货',
    desc: '核查 SIM-001 未来 14 天销量预测与量化补货建议。',
    action: async () => {
      await copilot.sendChat('查看 SIM-001 未来 14 天销量预测与断货风险，并给出建议补货数量', 'SIM-001')
    },
  },
  {
    title: '管理层高危问答',
    desc: '查询当前退货风险最高的前 3 款商品及核心差评原因。',
    action: async () => {
      await copilot.sendChat('退货风险最高的 3 款产品主要差评原因是什么？')
    },
  },
  {
    title: '竞品价格与促销分析',
    desc: '调用第 6 个竞品工具，核对 2026 实时促销竞品与低价威胁。',
    action: async () => {
      await copilot.sendChat('查询当前正在促销的竞品以及 SIM-002 关联竞品的价差情况')
    },
  },
]

onMounted(async () => {
  try {
    tools.value = await api.getCopilotTools()
  } catch {
    tools.value = []
  }
})
</script>

<template>
  <div class="flex h-[calc(100vh-64px)] flex-col gap-6">
    <header class="flex shrink-0 flex-wrap items-center justify-between gap-3">
      <h1 class="page-heading">AI 工作台</h1>

      <span
        class="inline-flex items-center gap-2 rounded-full bg-white/90 px-4 py-1.5 text-[13px] font-medium text-slate-600 ring-1 ring-slate-900/[0.07]"
      >
        <ShieldCheck class="h-4 w-4 text-[#10B981]" />
        <span>受控数据实证模式</span>
      </span>
    </header>

    <div class="grid min-h-0 flex-1 grid-cols-1 gap-6 lg:grid-cols-12">
      <!-- 左侧：演示剧本与可折叠受控工具 -->
      <section class="space-y-5 overflow-y-auto pr-1 lg:col-span-5">
        <div class="surface-card p-6 space-y-4">
          <h2 class="card-heading">快捷场景</h2>

          <div class="space-y-3">
            <button
              v-for="s in demoScripts"
              :key="s.title"
              type="button"
              @click="s.action"
              :disabled="copilot.loading"
              class="group w-full cursor-pointer rounded-2xl border border-slate-900/[0.06] bg-[#F8F9FB] p-4 text-left transition hover:border-[#0071E3]/35 hover:bg-white hover:shadow-[0_10px_24px_-10px_rgba(0,113,227,0.16)] disabled:opacity-50"
            >
              <div class="flex items-center justify-between">
                <span class="text-[15px] font-medium text-slate-900">{{ s.title }}</span>
                <span class="flex h-8 w-8 items-center justify-center rounded-full bg-white text-slate-500 shadow-2xs transition group-hover:bg-[#0071E3] group-hover:text-white">
                  <Play class="h-3.5 w-3.5 fill-current" />
                </span>
              </div>
              <p class="mt-1.5 text-[13px] leading-relaxed text-slate-500">{{ s.desc }}</p>
            </button>
          </div>
        </div>

        <!-- 受控工具列表默认折叠，避免满屏英文函数名 -->
        <div class="surface-card overflow-hidden">
          <button
            type="button"
            @click="toolsExpanded = !toolsExpanded"
            class="flex w-full cursor-pointer items-center justify-between p-6 text-left transition hover:bg-slate-50/60"
          >
            <div class="flex items-center gap-2.5">
              <Wrench class="h-4 w-4 text-[#0071E3]" />
              <span class="card-heading">受控数据工具</span>
              <span class="text-[13px] text-slate-400 tabular-nums">{{ tools.length }}</span>
            </div>
            <ChevronUp v-if="toolsExpanded" class="h-4 w-4 text-slate-400" />
            <ChevronDown v-else class="h-4 w-4 text-slate-400" />
          </button>

          <transition name="expand-fade">
            <div
              v-if="toolsExpanded"
              class="space-y-2.5 border-t border-slate-100 px-6 pb-6 pt-4"
            >
              <div
                v-for="tool in tools"
                :key="tool.name"
                class="rounded-2xl border border-slate-900/[0.05] bg-[#F8F9FB] px-4 py-3"
              >
                <div class="font-mono text-[12.5px] font-medium text-slate-800">{{ tool.name }}</div>
                <div class="mt-1 text-[13px] text-slate-500">{{ tool.description }}</div>
              </div>
            </div>
          </transition>
        </div>
      </section>

      <!-- 右侧：全高对话面板 -->
      <section class="min-h-[540px] h-full lg:col-span-7">
        <CopilotPanel full-mode />
      </section>
    </div>
  </div>
</template>
