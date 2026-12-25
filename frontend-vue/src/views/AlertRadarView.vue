<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  Check,
  CheckCheck,
  RefreshCw,
  Sparkles,
  Star,
} from 'lucide-vue-next'
import { api } from '@/api/client'
import { useCopilotStore } from '@/stores/copilot'
import { cleanSkuTitle, shortDefectLabel, shortTime } from '@/utils/format'
import type { AlertDetailResponse, AlertItem } from '@/types/api'

const copilot = useCopilotStore()
const alerts = ref<AlertItem[]>([])
const loading = ref(false)
const statusFilter = ref('')
const severityFilter = ref('')
const autoPoll = ref(true)
const selectedDetail = ref<AlertDetailResponse | null>(null)
const detailLoading = ref(false)
let pollTimer: number | null = null

async function loadAlerts() {
  loading.value = true
  try {
    alerts.value = await api.getAlerts({
      status: statusFilter.value || undefined,
      severity: severityFilter.value || undefined,
    })
    copilot.activeAlertCount = alerts.value.filter((a) => a.status !== 'resolved').length
    if (alerts.value.length && !selectedDetail.value) {
      await openDetail(alerts.value[0].alert_id)
    }
  } finally {
    loading.value = false
  }
}

async function openDetail(alertId: string) {
  detailLoading.value = true
  try {
    selectedDetail.value = await api.getAlertDetail(alertId)
  } finally {
    detailLoading.value = false
  }
}

async function changeStatus(alertId: string, status: 'open' | 'acknowledged' | 'resolved') {
  await api.updateAlertStatus(alertId, status)
  await loadAlerts()
  if (selectedDetail.value?.alert.alert_id === alertId) {
    await openDetail(alertId)
  }
  copilot.bumpDataVersion()
}

function setupPolling() {
  if (pollTimer) clearInterval(pollTimer)
  if (autoPoll.value) {
    pollTimer = window.setInterval(loadAlerts, 15000)
  }
}

onMounted(() => {
  loadAlerts()
  setupPolling()
})

watch([statusFilter, severityFilter], loadAlerts)
watch(autoPoll, setupPolling)
watch(() => copilot.dataVersion, loadAlerts)

onBeforeUnmount(() => {
  if (pollTimer) clearInterval(pollTimer)
})
</script>

<template>
  <div class="space-y-7">
    <header class="flex flex-wrap items-center justify-between gap-4">
      <div class="flex items-baseline gap-3.5">
        <h1 class="page-heading">实时预警</h1>
        <span class="text-[14px] text-slate-400 tabular-nums">{{ alerts.length }}</span>
      </div>

      <div class="flex flex-wrap items-center gap-3">
        <label class="inline-flex h-10 cursor-pointer items-center gap-2 rounded-full bg-white/90 px-4 text-[13px] font-medium text-slate-600 ring-1 ring-slate-900/[0.07]">
          <input v-model="autoPoll" type="checkbox" class="accent-[#0071E3]" />
          <span>自动刷新</span>
        </label>

        <select
          v-model="statusFilter"
          class="h-10 rounded-full bg-white/90 px-4 text-[13px] font-medium text-slate-700 ring-1 ring-slate-900/[0.07] outline-none"
        >
          <option value="">全部状态</option>
          <option value="open">待响应</option>
          <option value="acknowledged">已确认</option>
          <option value="resolved">已解决</option>
        </select>

        <select
          v-model="severityFilter"
          class="h-10 rounded-full bg-white/90 px-4 text-[13px] font-medium text-slate-700 ring-1 ring-slate-900/[0.07] outline-none"
        >
          <option value="">全部等级</option>
          <option value="high">高危</option>
          <option value="medium">中危</option>
          <option value="low">低危</option>
        </select>

        <button
          type="button"
          @click="loadAlerts"
          class="flex h-10 w-10 cursor-pointer items-center justify-center rounded-full bg-white/90 text-slate-600 ring-1 ring-slate-900/[0.07] transition hover:text-slate-950"
          title="刷新"
        >
          <RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" />
        </button>
      </div>
    </header>

    <div class="grid grid-cols-1 gap-6 xl:grid-cols-12">
      <!-- 左侧告警列表 -->
      <section class="xl:col-span-7 space-y-4">
        <div
          v-for="alert in alerts"
          :key="alert.alert_id"
          @click="openDetail(alert.alert_id)"
          class="surface-card surface-card-interactive cursor-pointer p-6"
          :class="
            selectedDetail?.alert.alert_id === alert.alert_id
              ? '!border-[#0071E3]/45 ring-4 ring-[#0071E3]/[0.08]'
              : ''
          "
        >
          <div class="flex items-start justify-between gap-4">
            <div class="flex items-start gap-3">
              <span
                class="mt-2 h-2.5 w-2.5 shrink-0 rounded-full"
                :class="
                  alert.severity === 'high'
                    ? 'bg-[#E5484D] pulse-danger-dot'
                    : alert.severity === 'medium'
                      ? 'bg-[#D97706]'
                      : 'bg-slate-400'
                "
              ></span>
              <div>
                <div class="flex flex-wrap items-baseline gap-2.5">
                  <span class="text-[16px] font-medium text-slate-950">
                    {{ cleanSkuTitle(alert.sku_title) }}
                  </span>
                  <span class="font-mono text-[12.5px] text-slate-400 tabular-nums">
                    {{ alert.sku_id }}
                  </span>
                </div>

                <div class="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1 text-[14px] text-slate-600 tabular-nums">
                  <span>
                    差评率
                    <span
                      class="ml-1 font-medium"
                      :class="alert.severity === 'high' ? 'text-[#E5484D]' : 'text-[#D97706]'"
                    >
                      {{ (alert.metric_value * 100).toFixed(1) }}%
                    </span>
                  </span>
                  <span class="text-[13px] text-slate-400">
                    {{ shortTime(alert.window_start_at) }}
                  </span>
                </div>
              </div>
            </div>

            <span
              class="shrink-0 rounded-full px-3 py-1 text-[12px] font-medium"
              :class="
                alert.status === 'resolved'
                  ? 'bg-emerald-500/[0.1] text-[#059669]'
                  : alert.status === 'acknowledged'
                    ? 'bg-[#0071E3]/[0.1] text-[#0071E3]'
                    : 'bg-[#E5484D]/[0.1] text-[#E5484D]'
              "
            >
              {{ alert.status_zh }}
            </span>
          </div>

          <div class="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
            <div class="flex items-center gap-3 text-[13px] text-slate-500">
              <span :title="alert.top_defect_name_zh || ''">
                {{ shortDefectLabel(alert.top_defect_name_zh) }}
              </span>
              <span v-if="alert.linked_ticket_id" class="font-mono text-[12px] text-[#0071E3]">
                {{ alert.linked_ticket_id }}
              </span>
            </div>

            <div class="flex items-center gap-2" @click.stop>
              <button
                v-if="alert.status === 'open'"
                type="button"
                @click="changeStatus(alert.alert_id, 'acknowledged')"
                class="inline-flex cursor-pointer items-center gap-1 rounded-full bg-slate-100 px-3.5 py-1.5 text-[12.5px] font-medium text-slate-700 transition hover:bg-slate-200"
              >
                <Check class="h-3.5 w-3.5" /> 确认
              </button>
              <button
                v-if="alert.status !== 'resolved'"
                type="button"
                @click="changeStatus(alert.alert_id, 'resolved')"
                class="inline-flex cursor-pointer items-center gap-1 rounded-full bg-emerald-500/[0.1] px-3.5 py-1.5 text-[12.5px] font-medium text-[#059669] transition hover:bg-emerald-500/[0.18]"
              >
                <CheckCheck class="h-3.5 w-3.5" /> 解决
              </button>
              <button
                type="button"
                @click="
                  copilot.runAlertDiagnosis(
                    alert.alert_id,
                    `${alert.sku_id} ${cleanSkuTitle(alert.sku_title)}`,
                  )
                "
                class="apple-primary-btn inline-flex cursor-pointer items-center gap-1.5 rounded-full px-4 py-1.5 text-[12.5px] font-medium"
              >
                <Sparkles class="h-3.5 w-3.5" /> AI 诊断
              </button>
            </div>
          </div>
        </div>

        <div
          v-if="!alerts.length && !loading"
          class="surface-card py-14 text-center text-[14px] text-slate-400"
        >
          暂无告警记录
        </div>
      </section>

      <!-- 右侧触发差评原文 -->
      <section class="surface-card xl:col-span-5 p-6 space-y-4 h-fit">
        <div class="flex items-baseline justify-between">
          <h2 class="card-heading">触发证据</h2>
          <span v-if="selectedDetail" class="font-mono text-[12.5px] text-slate-400 tabular-nums">
            {{ selectedDetail.alert.sku_id }}
          </span>
        </div>

        <div v-if="detailLoading" class="py-10 text-center text-[14px] text-slate-400">
          正在加载...
        </div>

        <div v-else-if="selectedDetail" class="space-y-3.5">
          <div
            v-for="rev in selectedDetail.evidence_reviews"
            :key="rev.review_id"
            class="rounded-2xl border p-4 space-y-2.5"
            :class="
              rev.evidence_role === 'trigger'
                ? 'border-[#E5484D]/18 bg-[#E5484D]/[0.025]'
                : 'border-slate-900/[0.05] bg-[#F8F9FB]'
            "
          >
            <div class="flex items-center justify-between gap-2 text-[13px]">
              <div class="flex items-center gap-2.5">
                <span class="inline-flex items-center gap-1 font-medium text-amber-500 tabular-nums">
                  <Star class="h-3.5 w-3.5 fill-amber-400" /> {{ rev.rating }}
                </span>
                <span v-if="rev.defect_name_zh" class="text-slate-600">
                  {{ shortDefectLabel(rev.defect_name_zh) }}
                </span>
              </div>
              <span
                class="rounded-full px-2.5 py-0.5 text-[12px] font-medium"
                :class="
                  rev.evidence_role === 'trigger'
                    ? 'bg-[#E5484D]/[0.1] text-[#E5484D]'
                    : 'bg-slate-200/70 text-slate-500'
                "
              >
                {{ rev.evidence_role === 'trigger' ? '触发差评' : '对照' }}
              </span>
            </div>

            <p class="text-[14px] leading-relaxed text-slate-700">"{{ rev.review_text }}"</p>
          </div>

          <div
            v-if="!selectedDetail.evidence_reviews.length"
            class="py-8 text-center text-[14px] text-slate-400"
          >
            暂无明细证据
          </div>
        </div>
      </section>
    </div>
  </div>
</template>
