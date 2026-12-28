<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowUpRight,
  BadgeCheck,
  Check,
  CheckCheck,
  ChevronDown,
  ChevronUp,
  Layers,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Star,
} from 'lucide-vue-next'
import { api } from '@/api/client'
import { useCopilotStore } from '@/stores/copilot'
import { cleanSkuTitle, shortDefectLabel, shortTime } from '@/utils/format'
import type { AlertDetailResponse, AlertItem, ReviewWithDefectItem } from '@/types/api'

type StatusFilter = '' | 'open' | 'acknowledged' | 'resolved'
type EvidenceRoleFilter = 'all' | 'trigger' | 'control'

interface EvidenceGroup {
  key: string
  representative: ReviewWithDefectItem
  items: ReviewWithDefectItem[]
}

const route = useRoute()
const router = useRouter()
const copilot = useCopilotStore()

const allAlerts = ref<AlertItem[]>([])
const loading = ref(false)
const statusFilter = ref<StatusFilter>('')
const severityFilter = ref('')
const autoPoll = ref(true)

const selectedAlertId = ref<string | null>(null)
const selectedDetail = ref<AlertDetailResponse | null>(null)
const detailLoading = ref(false)

// 证据区筛选与智能折叠重复文案
const evidenceRoleFilter = ref<EvidenceRoleFilter>('all')
const dedupeEvidence = ref(true)
const expandedGroups = ref<Record<string, boolean>>({})

let pollTimer: number | null = null

const statusCounts = computed(() => ({
  all: allAlerts.value.length,
  open: allAlerts.value.filter((a) => a.status === 'open').length,
  acknowledged: allAlerts.value.filter((a) => a.status === 'acknowledged').length,
  resolved: allAlerts.value.filter((a) => a.status === 'resolved').length,
}))

const filteredAlerts = computed(() => {
  return allAlerts.value.filter((a) => {
    if (statusFilter.value && a.status !== statusFilter.value) return false
    if (severityFilter.value && a.severity !== severityFilter.value) return false
    return true
  })
})

const triggerCount = computed(
  () =>
    selectedDetail.value?.evidence_reviews.filter((r) => r.evidence_role === 'trigger').length ?? 0,
)

const controlCount = computed(
  () =>
    selectedDetail.value?.evidence_reviews.filter((r) => r.evidence_role !== 'trigger').length ?? 0,
)

const filteredReviews = computed(() => {
  const list = selectedDetail.value?.evidence_reviews ?? []
  if (evidenceRoleFilter.value === 'trigger') {
    return list.filter((r) => r.evidence_role === 'trigger')
  }
  if (evidenceRoleFilter.value === 'control') {
    return list.filter((r) => r.evidence_role !== 'trigger')
  }
  return list
})

const groupedEvidence = computed<EvidenceGroup[]>(() => {
  const list = filteredReviews.value
  if (!dedupeEvidence.value) {
    return list.map((rev) => ({
      key: rev.review_id,
      representative: rev,
      items: [rev],
    }))
  }
  const map = new Map<string, EvidenceGroup>()
  for (const rev of list) {
    const normKey = `${rev.evidence_role || 'other'}|${rev.rating}|${rev.defect_label || ''}|${rev.review_text.trim()}`
    let g = map.get(normKey)
    if (!g) {
      g = { key: normKey, representative: rev, items: [] }
      map.set(normKey, g)
    }
    g.items.push(rev)
  }
  return Array.from(map.values())
})

const collapsedDuplicateCount = computed(() => {
  if (!dedupeEvidence.value) return 0
  return Math.max(0, filteredReviews.value.length - groupedEvidence.value.length)
})

const hasAnyDuplicates = computed(() => {
  const list = selectedDetail.value?.evidence_reviews ?? []
  const uniqueSet = new Set(
    list.map((r) => `${r.evidence_role || 'other'}|${r.rating}|${r.review_text.trim()}`),
  )
  return list.length > uniqueSet.size
})

function toggleGroup(key: string) {
  expandedGroups.value[key] = !expandedGroups.value[key]
}

function alertAccentStripe(alert: AlertItem) {
  if (alert.status === 'resolved') return 'bg-emerald-500/65'
  if (alert.status === 'acknowledged') return 'bg-[#0071E3]'
  if (alert.severity === 'high') return 'bg-[#E5484D]'
  if (alert.severity === 'medium') return 'bg-[#D97706]'
  return 'bg-slate-300'
}

function alertStatusBadge(status: AlertItem['status']) {
  if (status === 'resolved') return 'bg-emerald-500/[0.11] text-[#047857]'
  if (status === 'acknowledged') return 'bg-[#0071E3]/[0.1] text-[#0071E3]'
  return 'bg-[#E5484D]/[0.12] text-[#C8282E]'
}

function goToTicket(ticketId: string) {
  router.push({ path: '/tickets', query: { id: ticketId } })
}

async function openDetail(alertId: string) {
  selectedAlertId.value = alertId
  evidenceRoleFilter.value = 'all'
  expandedGroups.value = {}
  detailLoading.value = true
  try {
    selectedDetail.value = await api.getAlertDetail(alertId)
  } finally {
    detailLoading.value = false
  }
}

async function loadAlerts() {
  loading.value = true
  try {
    allAlerts.value = await api.getAlerts()
    copilot.activeAlertCount = allAlerts.value.filter((a) => a.status !== 'resolved').length

    const qAlertId = typeof route.query.alert_id === 'string' ? route.query.alert_id : ''
    if (qAlertId && allAlerts.value.some((a) => a.alert_id === qAlertId)) {
      if (selectedAlertId.value !== qAlertId) {
        await openDetail(qAlertId)
      }
      return
    }

    if (
      filteredAlerts.value.length &&
      (!selectedAlertId.value ||
        !filteredAlerts.value.some((a) => a.alert_id === selectedAlertId.value))
    ) {
      await openDetail(filteredAlerts.value[0].alert_id)
    } else if (!filteredAlerts.value.length) {
      selectedDetail.value = null
      selectedAlertId.value = null
    }
  } finally {
    loading.value = false
  }
}

async function changeStatus(alertId: string, status: 'open' | 'acknowledged' | 'resolved') {
  await api.updateAlertStatus(alertId, status)
  await loadAlerts()
  if (selectedAlertId.value === alertId) {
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

watch(filteredAlerts, (list) => {
  if (!list.length) {
    selectedDetail.value = null
    selectedAlertId.value = null
  } else if (!selectedAlertId.value || !list.some((a) => a.alert_id === selectedAlertId.value)) {
    openDetail(list[0].alert_id)
  }
})

watch(autoPoll, setupPolling)
watch(() => copilot.dataVersion, loadAlerts)
watch(
  () => route.query.alert_id,
  (val) => {
    if (typeof val === 'string' && val && allAlerts.value.some((a) => a.alert_id === val)) {
      openDetail(val)
    }
  },
)

onMounted(() => {
  loadAlerts()
  setupPolling()
})

onBeforeUnmount(() => {
  if (pollTimer) clearInterval(pollTimer)
})
</script>

<template>
  <div class="workspace-shell">
    <!-- 固定顶栏：标题 + 状态分段 Tab + 等级筛选 + 自动刷新 -->
    <header class="shrink-0 flex flex-wrap items-center justify-between gap-3.5">
      <div class="flex flex-wrap items-center gap-4">
        <div class="flex items-baseline gap-2.5">
          <h1 class="page-heading">实时预警</h1>
          <span class="text-[14px] font-medium text-slate-500 tabular-nums">
            共 {{ allAlerts.length }} 条
          </span>
        </div>

        <!-- 状态分段 Tab -->
        <div
          class="inline-flex items-center rounded-full bg-white/90 p-1 ring-1 ring-slate-900/[0.08] shadow-2xs"
        >
          <button
            v-for="tab in [
              { key: '', label: '全部', count: statusCounts.all, dot: 'bg-slate-400' },
              { key: 'open', label: '待响应', count: statusCounts.open, dot: 'bg-[#E5484D]' },
              { key: 'acknowledged', label: '已确认', count: statusCounts.acknowledged, dot: 'bg-[#0071E3]' },
              { key: 'resolved', label: '已解决', count: statusCounts.resolved, dot: 'bg-[#10B981]' },
            ] as const"
            :key="tab.key"
            type="button"
            @click="statusFilter = tab.key"
            class="inline-flex cursor-pointer items-center gap-2 rounded-full px-3.5 py-1.5 text-[13.5px] font-medium transition-all"
            :class="
              statusFilter === tab.key
                ? 'bg-[#0F172A] text-white shadow-xs'
                : 'text-slate-600 hover:text-slate-950'
            "
          >
            <span class="h-2 w-2 rounded-full" :class="tab.dot"></span>
            <span>{{ tab.label }}</span>
            <span
              class="rounded-full px-1.5 text-[12px] tabular-nums"
              :class="
                statusFilter === tab.key
                  ? 'bg-white/20 text-white'
                  : 'bg-slate-900/[0.06] text-slate-600'
              "
            >
              {{ tab.count }}
            </span>
          </button>
        </div>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <select
          v-model="severityFilter"
          class="h-10 rounded-full bg-white/95 px-4 text-[13.5px] font-medium text-slate-700 ring-1 ring-slate-900/[0.08] outline-none focus:ring-[#0071E3]"
        >
          <option value="">全部等级</option>
          <option value="high">仅高危</option>
          <option value="medium">仅中危</option>
          <option value="low">仅低危</option>
        </select>

        <label
          class="inline-flex h-10 cursor-pointer items-center gap-2 rounded-full bg-white/95 px-4 text-[13.5px] font-medium text-slate-700 ring-1 ring-slate-900/[0.08]"
        >
          <input v-model="autoPoll" type="checkbox" class="accent-[#0071E3]" />
          <span>15s 自动刷新</span>
        </label>

        <button
          type="button"
          @click="loadAlerts"
          class="flex h-10 w-10 cursor-pointer items-center justify-center rounded-full bg-white/95 text-slate-600 ring-1 ring-slate-900/[0.08] transition hover:text-slate-950"
          title="手动刷新预警"
        >
          <RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" />
        </button>

        <button
          type="button"
          @click="copilot.toggleDrawer(true)"
          class="inline-flex h-10 cursor-pointer items-center gap-1.5 rounded-full bg-white/95 px-3.5 text-[13.5px] font-medium text-slate-700 ring-1 ring-slate-900/[0.08] transition hover:text-[#0071E3] hover:ring-[#0071E3]/30"
        >
          <Sparkles class="h-4 w-4 text-[#0071E3]" />
          <span>AI 副驾驶</span>
        </button>
      </div>
    </header>

    <!-- 主从全高双栏作战台（左 5 列列表索引 : 右 7 列诊断证据详情，独立滚动） -->
    <div class="grid min-h-0 flex-1 grid-cols-1 gap-5 lg:grid-cols-12">
      <!-- 左栏：预警队列 + 底部监控健康度托底卡 -->
      <section class="surface-card flex min-h-0 flex-col overflow-hidden lg:col-span-5">
        <div
          class="shrink-0 flex items-center justify-between border-b border-slate-100 bg-white px-4.5 py-3"
        >
          <span class="text-[13.5px] font-medium text-slate-600 tabular-nums">
            预警队列 · 共 <strong class="text-slate-950">{{ filteredAlerts.length }}</strong> 条
          </span>
          <span
            v-if="statusCounts.open > 0"
            class="inline-flex items-center gap-1.5 rounded-full bg-[#E5484D]/[0.1] px-2.5 py-0.5 text-[12px] font-semibold text-[#C8282E]"
          >
            <span class="h-1.5 w-1.5 rounded-full bg-[#E5484D] pulse-danger-dot"></span>
            {{ statusCounts.open }} 条待响应
          </span>
          <span
            v-else
            class="inline-flex items-center gap-1 rounded-full bg-emerald-500/[0.1] px-2.5 py-0.5 text-[12px] font-medium text-[#047857]"
          >
            <ShieldCheck class="h-3.5 w-3.5" /> 暂无待响应危机
          </span>
        </div>

        <!-- 独立滚动告警卡片列表 -->
        <div class="flex-1 overflow-y-auto bg-[#FAFBFD] p-3.5 space-y-3">
          <article
            v-for="alert in filteredAlerts"
            :key="alert.alert_id"
            @click="openDetail(alert.alert_id)"
            class="relative cursor-pointer overflow-hidden rounded-2xl border bg-white p-4 pl-5 transition-all"
            :class="[
              selectedAlertId === alert.alert_id
                ? 'border-[#0071E3]/60 ring-3 ring-[#0071E3]/[0.1] shadow-sm'
                : 'border-slate-900/[0.07] hover:border-slate-900/[0.16] hover:shadow-xs',
              alert.status === 'resolved' && selectedAlertId !== alert.alert_id ? 'opacity-85' : '',
            ]"
          >
            <span
              class="absolute inset-y-0 left-0 w-1"
              :class="alertAccentStripe(alert)"
            ></span>

            <!-- 第 1 行：商品标题 + SKU + 告警状态 -->
            <div class="flex items-start justify-between gap-2.5">
              <div class="flex items-center gap-2 min-w-0">
                <span
                  v-if="alert.status === 'open' && alert.severity === 'high'"
                  class="h-2.5 w-2.5 shrink-0 rounded-full bg-[#E5484D] pulse-danger-dot"
                ></span>
                <span
                  v-else
                  class="h-2 w-2 shrink-0 rounded-full"
                  :class="
                    alert.status === 'resolved'
                      ? 'bg-[#10B981]'
                      : alert.severity === 'high'
                        ? 'bg-[#E5484D]'
                        : 'bg-[#D97706]'
                  "
                ></span>
                <h3 class="text-[16px] font-semibold text-slate-950 truncate">
                  {{ cleanSkuTitle(alert.sku_title) }}
                </h3>
                <span class="font-mono text-[13px] font-medium text-slate-500 shrink-0 tabular-nums">
                  {{ alert.sku_id }}
                </span>
              </div>

              <span
                class="shrink-0 rounded-full px-2.5 py-0.5 text-[12.5px] font-medium"
                :class="alertStatusBadge(alert.status)"
              >
                {{ alert.status_zh }}
              </span>
            </div>

            <!-- 第 2 行：核心差评率大数字 + 样本分母 + 阈值对比 -->
            <div class="mt-3 flex flex-wrap items-baseline justify-between gap-2 tabular-nums">
              <div class="flex items-baseline gap-2.5">
                <span
                  class="text-[22px] font-semibold tracking-tight"
                  :class="
                    alert.status === 'resolved'
                      ? 'text-slate-800'
                      : alert.severity === 'high'
                        ? 'text-[#E5484D]'
                        : 'text-[#D97706]'
                  "
                >
                  {{ (alert.metric_value * 100).toFixed(1) }}%
                </span>
                <span class="text-[13.5px] text-slate-600">
                  差评率
                  <template
                    v-if="alert.negative_review_count !== null && alert.review_count !== null"
                  >
                    ({{ alert.negative_review_count }}/{{ alert.review_count }} 条)
                  </template>
                </span>
              </div>

              <span class="text-[12.5px] text-slate-500">
                阈值 {{ (alert.threshold_value * 100).toFixed(0) }}% ·
                {{ shortTime(alert.window_start_at) }}
              </span>
            </div>

            <!-- 第 3 行：主因标签 + 可点击关联工单 -->
            <div
              class="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-[13px]"
            >
              <span
                class="rounded-md bg-slate-100 px-2.5 py-0.5 font-medium text-slate-700"
                :title="alert.top_defect_name_zh || ''"
              >
                主因：{{ shortDefectLabel(alert.top_defect_name_zh) }}
              </span>

              <button
                v-if="alert.linked_ticket_id"
                type="button"
                @click.stop="goToTicket(alert.linked_ticket_id)"
                class="inline-flex cursor-pointer items-center gap-1 rounded-full bg-[#0071E3]/[0.08] px-2.5 py-0.5 font-mono text-[12px] font-medium text-[#0071E3] transition hover:bg-[#0071E3] hover:text-white"
                title="跳转至该整改工单"
              >
                <span>{{ alert.linked_ticket_id }}</span>
                <ArrowUpRight class="h-3.5 w-3.5" />
              </button>
            </div>
          </article>

          <div
            v-if="!filteredAlerts.length && !loading"
            class="flex flex-col items-center justify-center py-16 text-center text-[14px] text-slate-500 space-y-1.5"
          >
            <ShieldCheck class="h-8 w-8 text-emerald-500/75" />
            <div>当前筛选条件下暂无告警记录</div>
          </div>
        </div>

        <!-- 底部监控规则托底栏（平衡少告警时的左侧视觉重心） -->
        <div
          class="shrink-0 border-t border-slate-100 bg-white px-4.5 py-3.5 text-[12.5px] text-slate-600 space-y-1"
        >
          <div class="flex items-center justify-between">
            <span class="font-medium text-slate-800">实时滑窗监控规则</span>
            <span class="inline-flex items-center gap-1.5 text-[#047857] font-medium">
              <span class="h-1.5 w-1.5 rounded-full bg-[#10B981]"></span>
              {{ autoPoll ? '自动轮询运行中' : '已暂停轮询' }}
            </span>
          </div>
          <p class="text-slate-500 leading-relaxed">
            单品滑窗差评率超阈值自动触发预警，点击左侧任意条目即可在右侧核验原始英文差评并一键发起 AI 根因诊断。
          </p>
        </div>
      </section>

      <!-- 右栏：固定作战摘要顶栏 + 独立滚动触发证据流 -->
      <section class="surface-card flex min-h-0 flex-col overflow-hidden lg:col-span-7">
        <div v-if="detailLoading" class="flex flex-1 items-center justify-center text-[14.5px] text-slate-500">
          正在加载告警详情与触发证据...
        </div>

        <template v-else-if="selectedDetail">
          <!-- 固定右栏顶区：告警上下文 + 指标卡 + 行动按钮 + 关联工单 + 证据筛选条 -->
          <div class="shrink-0 border-b border-slate-100 bg-white px-6 py-4 space-y-4">
            <!-- 标题与操作按钮 -->
            <div class="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div class="flex flex-wrap items-center gap-2.5">
                  <h2 class="text-[19px] font-semibold text-slate-950">
                    {{ cleanSkuTitle(selectedDetail.alert.sku_title) }}
                  </h2>
                  <span
                    class="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[13px] font-medium text-slate-700 tabular-nums"
                  >
                    {{ selectedDetail.alert.sku_id }}
                  </span>
                  <span
                    class="rounded-full px-2.5 py-0.5 text-[12.5px] font-medium"
                    :class="alertStatusBadge(selectedDetail.alert.status)"
                  >
                    {{ selectedDetail.alert.status_zh }}
                  </span>
                </div>
                <p class="mt-1 text-[13px] text-slate-500 tabular-nums">
                  {{ selectedDetail.alert.category_zh }} · 监测窗口：{{
                    shortTime(selectedDetail.alert.window_start_at)
                  }}
                  ~ {{ shortTime(selectedDetail.alert.window_end_at) }}
                </p>
              </div>

              <!-- 根据状态调整按钮视觉权重：未解决高亮主按钮，已解决降级为柔和次按钮 -->
              <div class="flex flex-wrap items-center gap-2">
                <button
                  v-if="selectedDetail.alert.status === 'open'"
                  type="button"
                  @click="changeStatus(selectedDetail.alert.alert_id, 'acknowledged')"
                  class="inline-flex h-9.5 cursor-pointer items-center gap-1.5 rounded-full bg-slate-100 px-3.5 text-[13.5px] font-medium text-slate-700 transition hover:bg-slate-200"
                >
                  <Check class="h-4 w-4" /> 确认告警
                </button>
                <button
                  v-if="selectedDetail.alert.status !== 'resolved'"
                  type="button"
                  @click="changeStatus(selectedDetail.alert.alert_id, 'resolved')"
                  class="inline-flex h-9.5 cursor-pointer items-center gap-1.5 rounded-full bg-emerald-500/[0.12] px-3.5 text-[13.5px] font-medium text-[#047857] transition hover:bg-[#059669] hover:text-white"
                >
                  <CheckCheck class="h-4 w-4" /> 标记解决
                </button>
                <button
                  v-else
                  type="button"
                  @click="changeStatus(selectedDetail.alert.alert_id, 'open')"
                  class="inline-flex h-9.5 cursor-pointer items-center gap-1.5 rounded-full bg-slate-100 px-3.5 text-[13px] font-medium text-slate-600 transition hover:bg-slate-200"
                >
                  <RotateCcw class="h-3.5 w-3.5" /> 重新打开
                </button>

                <button
                  type="button"
                  @click="
                    copilot.runAlertDiagnosis(
                      selectedDetail.alert.alert_id,
                      `${selectedDetail.alert.sku_id} ${cleanSkuTitle(selectedDetail.alert.sku_title)}`,
                    )
                  "
                  class="inline-flex h-9.5 cursor-pointer items-center gap-1.5 rounded-full px-4 text-[13.5px] font-medium transition"
                  :class="
                    selectedDetail.alert.status === 'resolved'
                      ? 'bg-[#0071E3]/[0.1] text-[#0071E3] hover:bg-[#0071E3] hover:text-white'
                      : 'apple-primary-btn'
                  "
                >
                  <Sparkles class="h-4 w-4" />
                  <span>{{
                    selectedDetail.alert.status === 'resolved' ? '复核 AI 诊断' : 'AI 一键诊断'
                  }}</span>
                </button>
              </div>
            </div>

            <!-- 3 项关键指标摘要卡 -->
            <div class="grid grid-cols-3 gap-3 tabular-nums">
              <div class="rounded-xl border border-slate-900/[0.06] bg-[#F8FAFC] px-4 py-2.5">
                <div class="text-[12.5px] text-slate-500">窗口差评率</div>
                <div class="mt-0.5 flex items-baseline gap-2">
                  <span
                    class="text-[20px] font-semibold"
                    :class="
                      selectedDetail.alert.status === 'resolved'
                        ? 'text-slate-900'
                        : 'text-[#E5484D]'
                    "
                  >
                    {{ (selectedDetail.alert.metric_value * 100).toFixed(1) }}%
                  </span>
                  <span class="text-[12px] text-slate-500">
                    阈值 {{ (selectedDetail.alert.threshold_value * 100).toFixed(0) }}%
                  </span>
                </div>
              </div>

              <div class="rounded-xl border border-slate-900/[0.06] bg-[#F8FAFC] px-4 py-2.5">
                <div class="text-[12.5px] text-slate-500">触发样本量</div>
                <div class="mt-0.5 flex items-baseline gap-1.5">
                  <span class="text-[20px] font-semibold text-slate-950">
                    {{ selectedDetail.alert.negative_review_count ?? triggerCount }}
                  </span>
                  <span class="text-[13px] text-slate-500">
                    / {{ selectedDetail.alert.review_count ?? selectedDetail.evidence_reviews.length }} 条评
                  </span>
                </div>
              </div>

              <div class="rounded-xl border border-slate-900/[0.06] bg-[#F8FAFC] px-4 py-2.5">
                <div class="text-[12.5px] text-slate-500">核心缺陷主因</div>
                <div
                  class="mt-0.5 truncate text-[16px] font-semibold text-slate-950"
                  :title="selectedDetail.alert.top_defect_name_zh || ''"
                >
                  {{ shortDefectLabel(selectedDetail.alert.top_defect_name_zh) }}
                </div>
              </div>
            </div>

            <!-- 关联整改工单直达条（真正利用后端返回的 related_tickets / linked_ticket_id） -->
            <div
              v-if="selectedDetail.related_tickets.length || selectedDetail.alert.linked_ticket_id"
              class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#0071E3]/15 bg-[#0071E3]/[0.04] px-4 py-2.5 text-[13px]"
            >
              <div class="flex flex-wrap items-center gap-2 text-slate-700">
                <span class="font-medium text-slate-900">关联整改工单：</span>
                <template v-if="selectedDetail.related_tickets.length">
                  <button
                    v-for="rt in selectedDetail.related_tickets"
                    :key="rt.ticket_id"
                    type="button"
                    @click="goToTicket(rt.ticket_id)"
                    class="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-white px-3 py-1 font-mono text-[12.5px] font-medium text-[#0071E3] ring-1 ring-[#0071E3]/20 transition hover:bg-[#0071E3] hover:text-white"
                  >
                    <span>{{ rt.ticket_id }}</span>
                    <span class="font-sans text-[12px] opacity-80">({{ rt.status_zh }})</span>
                    <ArrowUpRight class="h-3.5 w-3.5" />
                  </button>
                </template>
                <button
                  v-else-if="selectedDetail.alert.linked_ticket_id"
                  type="button"
                  @click="goToTicket(selectedDetail.alert.linked_ticket_id)"
                  class="inline-flex cursor-pointer items-center gap-1 rounded-full bg-white px-3 py-1 font-mono text-[12.5px] font-medium text-[#0071E3] ring-1 ring-[#0071E3]/20 transition hover:bg-[#0071E3] hover:text-white"
                >
                  <span>{{ selectedDetail.alert.linked_ticket_id }}</span>
                  <ArrowUpRight class="h-3.5 w-3.5" />
                </button>
              </div>
            </div>

            <!-- 触发证据筛选与重复折叠工具条 -->
            <div class="flex flex-wrap items-center justify-between gap-2 pt-0.5">
              <div class="inline-flex rounded-full bg-slate-900/[0.045] p-0.5 text-[13px]">
                <button
                  type="button"
                  @click="evidenceRoleFilter = 'all'"
                  class="cursor-pointer rounded-full px-3 py-1 font-medium transition"
                  :class="
                    evidenceRoleFilter === 'all'
                      ? 'bg-white text-slate-950 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-950'
                  "
                >
                  全部证据 ({{ selectedDetail.evidence_reviews.length }})
                </button>
                <button
                  type="button"
                  @click="evidenceRoleFilter = 'trigger'"
                  class="cursor-pointer rounded-full px-3 py-1 font-medium transition"
                  :class="
                    evidenceRoleFilter === 'trigger'
                      ? 'bg-white text-[#C8282E] shadow-2xs'
                      : 'text-slate-600 hover:text-slate-950'
                  "
                >
                  触发差评 ({{ triggerCount }})
                </button>
                <button
                  type="button"
                  @click="evidenceRoleFilter = 'control'"
                  class="cursor-pointer rounded-full px-3 py-1 font-medium transition"
                  :class="
                    evidenceRoleFilter === 'control'
                      ? 'bg-white text-slate-950 shadow-2xs'
                      : 'text-slate-600 hover:text-slate-950'
                  "
                >
                  对照样本 ({{ controlCount }})
                </button>
              </div>

              <button
                v-if="hasAnyDuplicates"
                type="button"
                @click="dedupeEvidence = !dedupeEvidence"
                class="inline-flex cursor-pointer items-center gap-1.5 rounded-full px-3 py-1 text-[12.5px] font-medium transition"
                :class="
                  dedupeEvidence
                    ? 'bg-[#0071E3]/[0.11] text-[#0071E3] hover:bg-[#0071E3]/[0.18]'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200/70'
                "
              >
                <Layers class="h-3.5 w-3.5" />
                <span>
                  {{
                    dedupeEvidence && collapsedDuplicateCount > 0
                      ? `已合并 ${collapsedDuplicateCount} 条重复 · 展开全部`
                      : '合并相同反馈'
                  }}
                </span>
              </button>
            </div>
          </div>

          <!-- 独立滚动触发证据流（大号清晰阅读） -->
          <div class="flex-1 overflow-y-auto bg-[#FAFBFD] p-5 space-y-3.5">
            <article
              v-for="group in groupedEvidence"
              :key="group.key"
              class="relative overflow-hidden rounded-2xl border bg-white p-4.5 pl-5 shadow-2xs"
              :class="
                group.representative.evidence_role === 'trigger'
                  ? 'border-[#E5484D]/22'
                  : 'border-slate-900/[0.07]'
              "
            >
              <!-- 左侧细语义竖条替代大面积粉红底色，阅读更高级清晰 -->
              <span
                class="absolute inset-y-0 left-0 w-1"
                :class="
                  group.representative.evidence_role === 'trigger'
                    ? 'bg-[#E5484D]'
                    : 'bg-emerald-500/70'
                "
              ></span>

              <div class="flex flex-wrap items-center justify-between gap-2 text-[13px]">
                <div class="flex flex-wrap items-center gap-2">
                  <span
                    class="inline-flex items-center gap-1 rounded-md px-2 py-0.5 font-semibold tabular-nums"
                    :class="
                      group.representative.rating <= 2
                        ? 'bg-rose-50 text-[#C8282E]'
                        : 'bg-amber-50 text-amber-700'
                    "
                  >
                    <Star class="h-3.5 w-3.5 fill-amber-400 text-amber-400" />
                    {{ group.representative.rating.toFixed(1) }}
                  </span>

                  <span
                    v-if="group.representative.defect_name_zh"
                    class="rounded-md bg-slate-100 px-2.5 py-0.5 font-medium text-slate-700"
                  >
                    {{ shortDefectLabel(group.representative.defect_name_zh) }}
                  </span>

                  <span
                    v-if="group.representative.verified_purchase === 1"
                    class="inline-flex items-center gap-1 rounded-md bg-emerald-500/[0.1] px-2 py-0.5 text-[12px] font-medium text-[#047857]"
                    title="Amazon Verified Purchase 实单评论"
                  >
                    <BadgeCheck class="h-3.5 w-3.5" /> VP 实单
                  </span>

                  <span
                    v-if="group.representative.confidence !== null"
                    class="text-[12.5px] text-slate-500 tabular-nums"
                  >
                    归因置信度 {{ (group.representative.confidence * 100).toFixed(0) }}%
                  </span>
                </div>

                <div class="flex items-center gap-2">
                  <button
                    v-if="group.items.length > 1"
                    type="button"
                    @click="toggleGroup(group.key)"
                    class="inline-flex cursor-pointer items-center gap-1 rounded-full bg-slate-900/[0.06] px-2.5 py-0.5 text-[12.5px] font-semibold text-slate-700 transition hover:bg-slate-900/[0.12]"
                  >
                    <span>
                      {{
                        expandedGroups[group.key]
                          ? `收起 ${group.items.length} 条记录`
                          : `×${group.items.length} 条相同反馈 · 查看明细`
                      }}
                    </span>
                    <ChevronUp v-if="expandedGroups[group.key]" class="h-3.5 w-3.5" />
                    <ChevronDown v-else class="h-3.5 w-3.5" />
                  </button>

                  <span
                    class="rounded-full px-2.5 py-0.5 text-[12.5px] font-medium"
                    :class="
                      group.representative.evidence_role === 'trigger'
                        ? 'bg-[#E5484D]/[0.11] text-[#C8282E]'
                        : 'bg-emerald-500/[0.1] text-[#047857]'
                    "
                  >
                    {{ group.representative.evidence_role === 'trigger' ? '触发差评' : '对照好评' }}
                  </span>
                </div>
              </div>

              <!-- 买家英文评论正文：升级为 15px 舒适阅读字号 -->
              <p class="mt-3 text-[15px] leading-[1.68] text-slate-800">
                “{{ group.representative.review_text }}”
              </p>

              <!-- 评论时间与展开同文案明细 -->
              <div
                class="mt-3 flex flex-wrap items-center justify-between gap-2 text-[12.5px] text-slate-500 tabular-nums"
              >
                <span v-if="group.items.length === 1">
                  评论时间：{{ shortTime(group.representative.reviewed_at) }} · ID
                  <span class="font-mono">{{ group.representative.review_id }}</span>
                </span>
                <span v-else>
                  共聚合 {{ group.items.length }} 条相同内容评论 · 时间跨度
                  {{ shortTime(group.items[group.items.length - 1].reviewed_at) }} ~
                  {{ shortTime(group.items[0].reviewed_at) }}
                </span>
              </div>

              <!-- 展开查看被合并的每一条原始记录 -->
              <div
                v-if="group.items.length > 1 && expandedGroups[group.key]"
                class="mt-3 space-y-1.5 border-t border-slate-100 pt-3"
              >
                <div
                  v-for="sub in group.items"
                  :key="sub.review_id"
                  class="flex items-center justify-between rounded-xl bg-[#F8FAFC] px-3 py-2 text-[12.5px] text-slate-600 tabular-nums"
                >
                  <span class="font-mono">{{ sub.review_id }}</span>
                  <div class="flex items-center gap-3">
                    <span v-if="sub.verified_purchase === 1" class="text-[#047857]">VP 实单</span>
                    <span>{{ shortTime(sub.reviewed_at) }}</span>
                  </div>
                </div>
              </div>
            </article>

            <div
              v-if="!groupedEvidence.length"
              class="py-12 text-center text-[14.5px] text-slate-500"
            >
              该筛选分类下暂无证据评论
            </div>
          </div>
        </template>

        <div
          v-else
          class="flex flex-1 items-center justify-center p-10 text-[15px] text-slate-500"
        >
          请选择左侧告警条目查看触发证据
        </div>
      </section>
    </div>
  </div>
</template>
