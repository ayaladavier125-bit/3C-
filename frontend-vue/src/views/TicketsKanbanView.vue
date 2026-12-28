<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  AlertTriangle,
  ArrowRight,
  BellRing,
  Check,
  CheckCircle2,
  Clock,
  Columns3,
  Copy,
  Layers,
  LayoutList,
  Package,
  PanelRightClose,
  PanelRightOpen,
  Pencil,
  Plus,
  RotateCcw,
  Search,
  ShieldCheck,
  ShieldX,
  Sparkles,
  User,
  UserCheck,
  X,
} from 'lucide-vue-next'
import { api } from '@/api/client'
import { useCopilotStore } from '@/stores/copilot'
import {
  classifyTicketCategory,
  cleanSkuTitle,
  humanizeIssueText,
  shortTime,
} from '@/utils/format'
import type { TicketCreateRequest, TicketItem } from '@/types/api'

type StatusTab = 'pending' | 'in_progress' | 'closed' | 'all'
type CategoryFilter = 'all' | 'quality' | 'replenishment'
type ReviewFilter = 'all' | 'unreviewed' | 'confirmed' | 'rejected'
type SourceFilter = 'all' | 'agent_action' | 'manual_action' | 'seed'
type ViewMode = 'workbench' | 'kanban'

const route = useRoute()
const router = useRouter()
const copilot = useCopilotStore()

const tickets = ref<TicketItem[]>([])
const loading = ref(false)
const errorMsg = ref('')
const submitting = ref(false)
const initializedTab = ref(false)

// 视图与筛选状态
const viewMode = ref<ViewMode>('workbench')
const activeStatusTab = ref<StatusTab>('pending')
const categoryFilter = ref<CategoryFilter>('all')
const reviewFilter = ref<ReviewFilter>('all')
const sourceFilter = ref<SourceFilter>('all')
const ownerFilter = ref('')
const searchQuery = ref('')
const groupBySku = ref(false)
const collapseClosedCol = ref(false)

// 当前选中工单（工作台主从视图）& 看板抽屉工单 & 跳转定位高亮
const selectedTicketId = ref<string | null>(null)
const kanbanDrawerTicketId = ref<string | null>(null)
const copiedTicketId = ref<string | null>(null)
const highlightedTicketId = ref<string | null>(null)
let highlightTimer: ReturnType<typeof setTimeout> | null = null

// 新建工单弹窗
const showCreateModal = ref(false)
const form = ref<TicketCreateRequest>({
  sku_id: 'SIM-002',
  issue_description: '',
  recommended_action: '',
  priority: 'high',
  owner_role: 'supply_chain',
  data_source: 'manual_action',
})

// 人工审核（确认 / 驳回）弹窗
const reviewModalTicket = ref<TicketItem | null>(null)
const reviewDecision = ref<'confirmed' | 'rejected'>('confirmed')
const reviewNote = ref('')
const reviewError = ref('')
const alsoCloseAfterReview = ref(false)

const quickReviewNotes = {
  confirmed: [
    '已核实差评证据与入库批次，同意立即抽检外箱并加厚缓冲',
    '已复核库存与 14 天预测数据，批准按建议量发起加急补货',
    '方案可行，已同步责任团队落地跟进',
  ],
  rejected: [
    '核实为恶意差评攻击，无需抽检外箱',
    '该批次已在库完成整改，驳回重复派单',
    '需结合最新竞品促销节奏调整方案后再议',
  ],
}

// 编辑整改方案弹窗
const editModalTicket = ref<TicketItem | null>(null)
const editForm = ref({
  recommended_action: '',
  priority: 'high' as 'low' | 'medium' | 'high',
  owner_role: 'supply_chain',
})
const editError = ref('')

// 优先级排序权重
const priorityRank: Record<string, number> = { high: 0, medium: 1, low: 2 }

function ticketCategory(t: TicketItem) {
  return classifyTicketCategory(t.issue_description, t.alert_id, t.owner_role)
}

function categoryMeta(t: TicketItem) {
  const cat = ticketCategory(t)
  if (cat === 'replenishment') {
    return {
      label: '补货防断货',
      short: '补货',
      cls: 'bg-sky-500/[0.11] text-sky-700',
    }
  }
  if (cat === 'quality') {
    return {
      label: '差评品控',
      short: '品控',
      cls: 'bg-rose-500/[0.1] text-[#D9383E]',
    }
  }
  return {
    label: '运营综合',
    short: '运营',
    cls: 'bg-slate-900/[0.06] text-slate-600',
  }
}

function sourceBadgeMeta(t: TicketItem) {
  if (t.data_source === 'agent_action') {
    return {
      label: 'AI 建议',
      cls: 'bg-[#0071E3]/[0.1] text-[#0071E3]',
      isAi: true,
    }
  }
  if (t.data_source === 'manual_action') {
    return {
      label: '人工新建',
      cls: 'bg-slate-900/[0.06] text-slate-700',
      isAi: false,
    }
  }
  return {
    label: t.agent_suggestion ? '基线 · AI' : '基线演示',
    cls: 'bg-slate-900/[0.055] text-slate-600',
    isAi: Boolean(t.agent_suggestion),
  }
}

function reviewBadgeMeta(status: TicketItem['human_confirmation_status']) {
  if (status === 'confirmed') {
    return {
      label: '已人工确认',
      short: '已确认',
      cls: 'bg-emerald-500/[0.12] text-[#047857]',
    }
  }
  if (status === 'rejected') {
    return {
      label: '已驳回',
      short: '已驳回',
      cls: 'bg-[#E5484D]/[0.11] text-[#C8282E]',
    }
  }
  return {
    label: '待人工确认',
    short: '待确认',
    cls: 'bg-amber-500/[0.14] text-[#B45309]',
  }
}

function priorityMeta(priority: TicketItem['priority']) {
  if (priority === 'high') {
    return {
      label: '高危',
      stripe: 'bg-[#E5484D]',
      badge: 'bg-[#E5484D]/[0.11] text-[#C8282E]',
    }
  }
  if (priority === 'medium') {
    return {
      label: '中危',
      stripe: 'bg-[#D97706]',
      badge: 'bg-amber-500/[0.14] text-[#B45309]',
    }
  }
  return {
    label: '低危',
    stripe: 'bg-slate-300',
    badge: 'bg-slate-100 text-slate-600',
  }
}

function shortTicketCode(ticketId: string) {
  const parts = ticketId.split('-')
  return parts.length >= 3 ? `#${parts[parts.length - 1]}` : ticketId
}

// 统计各状态数量（始终基于全量工单，便于状态 Tab 直观对比）
const statusCounts = computed(() => ({
  pending: tickets.value.filter((t) => t.status === 'pending').length,
  in_progress: tickets.value.filter((t) => t.status === 'in_progress').length,
  closed: tickets.value.filter((t) => t.status === 'closed').length,
  all: tickets.value.length,
}))

const unreviewedCount = computed(
  () => tickets.value.filter((t) => t.human_confirmation_status === 'unreviewed').length,
)

// 同 SKU 数量统计，便于识别批量/重复工单
const skuRepeatCounts = computed(() => {
  const map: Record<string, number> = {}
  for (const t of filteredWorkbenchTickets.value) {
    map[t.sku_id] = (map[t.sku_id] || 0) + 1
  }
  return map
})

// 通用维度筛选（不含状态 Tab，方便看板与工作台复用）
const baseFilteredTickets = computed(() => {
  const kw = searchQuery.value.trim().toLowerCase()
  return tickets.value
    .filter((t) => {
      if (categoryFilter.value !== 'all' && ticketCategory(t) !== categoryFilter.value) {
        return false
      }
      if (reviewFilter.value !== 'all' && t.human_confirmation_status !== reviewFilter.value) {
        return false
      }
      if (sourceFilter.value !== 'all') {
        if (sourceFilter.value === 'seed') {
          if (t.data_source === 'agent_action' || t.data_source === 'manual_action') return false
        } else if (t.data_source !== sourceFilter.value) {
          return false
        }
      }
      if (ownerFilter.value && t.owner_role !== ownerFilter.value) {
        return false
      }
      if (kw) {
        const hay =
          `${t.ticket_id} ${t.sku_id} ${t.sku_title} ${t.issue_description} ${t.recommended_action} ${t.owner_role_zh}`.toLowerCase()
        if (!hay.includes(kw)) return false
      }
      return true
    })
    .sort((a, b) => {
      const pDiff = (priorityRank[a.priority] ?? 9) - (priorityRank[b.priority] ?? 9)
      if (pDiff !== 0) return pDiff
      return (b.updated_at || '').localeCompare(a.updated_at || '')
    })
})

const filteredWorkbenchTickets = computed(() => {
  if (activeStatusTab.value === 'all') return baseFilteredTickets.value
  return baseFilteredTickets.value.filter((t) => t.status === activeStatusTab.value)
})

const groupedBySkuList = computed(() => {
  const map = new Map<string, { skuId: string; title: string; items: TicketItem[] }>()
  for (const t of filteredWorkbenchTickets.value) {
    let g = map.get(t.sku_id)
    if (!g) {
      g = { skuId: t.sku_id, title: cleanSkuTitle(t.sku_title), items: [] }
      map.set(t.sku_id, g)
    }
    g.items.push(t)
  }
  return Array.from(map.values())
})

const hasActiveSecondaryFilters = computed(
  () =>
    categoryFilter.value !== 'all' ||
    reviewFilter.value !== 'all' ||
    sourceFilter.value !== 'all' ||
    Boolean(ownerFilter.value) ||
    Boolean(searchQuery.value.trim()),
)

function resetFilters() {
  categoryFilter.value = 'all'
  reviewFilter.value = 'all'
  sourceFilter.value = 'all'
  ownerFilter.value = ''
  searchQuery.value = ''
}

const selectedTicket = computed<TicketItem | null>(() => {
  if (!filteredWorkbenchTickets.value.length) return null
  const found = filteredWorkbenchTickets.value.find((t) => t.ticket_id === selectedTicketId.value)
  return found ?? filteredWorkbenchTickets.value[0]
})

const kanbanDrawerTicket = computed<TicketItem | null>(() => {
  if (!kanbanDrawerTicketId.value) return null
  return tickets.value.find((t) => t.ticket_id === kanbanDrawerTicketId.value) ?? null
})

// 看板三列数据（支持筛选联动）
const kanbanColumns = computed(() => [
  {
    key: 'pending' as const,
    title: '待处理',
    dotCls: 'bg-[#E5484D]',
    badgeCls: 'bg-[#E5484D]/[0.1] text-[#C8282E]',
    items: baseFilteredTickets.value.filter((t) => t.status === 'pending'),
  },
  {
    key: 'in_progress' as const,
    title: '处理中',
    dotCls: 'bg-[#D97706]',
    badgeCls: 'bg-amber-500/[0.14] text-[#B45309]',
    items: baseFilteredTickets.value.filter((t) => t.status === 'in_progress'),
  },
  {
    key: 'closed' as const,
    title: '已闭环',
    dotCls: 'bg-[#10B981]',
    badgeCls: 'bg-emerald-500/[0.12] text-[#047857]',
    items: baseFilteredTickets.value.filter((t) => t.status === 'closed'),
  },
])

function isActionModifiedFromAi(t: TicketItem): boolean {
  if (!t.agent_suggestion) return false
  return t.recommended_action.trim() !== t.agent_suggestion.trim()
}

function triggerTicketHighlight(ticketId: string) {
  highlightedTicketId.value = ticketId
  if (highlightTimer) {
    clearTimeout(highlightTimer)
  }
  highlightTimer = setTimeout(() => {
    if (highlightedTicketId.value === ticketId) {
      highlightedTicketId.value = null
    }
  }, 4500)
  nextTick(() => {
    const escaped =
      typeof CSS !== 'undefined' && typeof CSS.escape === 'function'
        ? CSS.escape(ticketId)
        : ticketId
    const el = document.querySelector(`[data-ticket-id="${escaped}"]`) as HTMLElement | null
    el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  })
}

function applyDeepLinkIfPresent() {
  const qId = typeof route.query.id === 'string' ? route.query.id : ''
  if (!qId || !tickets.value.length) return
  const hit = tickets.value.find((t) => t.ticket_id === qId)
  if (hit) {
    // 清理可能遮挡目标工单的次级筛选条件
    categoryFilter.value = 'all'
    reviewFilter.value = 'all'
    sourceFilter.value = 'all'
    ownerFilter.value = ''
    searchQuery.value = ''
    activeStatusTab.value = hit.status
    selectedTicketId.value = hit.ticket_id
    viewMode.value = 'workbench'
    initializedTab.value = true
    triggerTicketHighlight(hit.ticket_id)
  }
}

async function loadTickets() {
  loading.value = true
  errorMsg.value = ''
  try {
    tickets.value = await api.getTickets()
    copilot.openTicketCount = tickets.value.filter(
      (t) =>
        t.status !== 'closed' &&
        (t.status === 'pending' || t.human_confirmation_status === 'unreviewed'),
    ).length

    applyDeepLinkIfPresent()

    if (!initializedTab.value) {
      if (statusCounts.value.pending > 0) {
        activeStatusTab.value = 'pending'
      } else if (statusCounts.value.in_progress > 0) {
        activeStatusTab.value = 'in_progress'
      } else {
        activeStatusTab.value = 'all'
      }
      initializedTab.value = true
    }

    if (
      filteredWorkbenchTickets.value.length &&
      (!selectedTicketId.value ||
        !filteredWorkbenchTickets.value.some((t) => t.ticket_id === selectedTicketId.value))
    ) {
      selectedTicketId.value = filteredWorkbenchTickets.value[0].ticket_id
    }
  } catch (e: unknown) {
    errorMsg.value = e instanceof Error ? e.message : '加载整改工单失败，请检查后端服务。'
  } finally {
    loading.value = false
  }
}

async function copyTicketId(id: string) {
  try {
    await navigator.clipboard.writeText(id)
    copiedTicketId.value = id
    setTimeout(() => {
      if (copiedTicketId.value === id) copiedTicketId.value = null
    }, 1600)
  } catch {
    // 忽略剪贴板受限
  }
}

async function moveStatus(ticket: TicketItem, nextStatus: 'pending' | 'in_progress' | 'closed') {
  // 业务护栏：若尚未人工确认就准备闭环，先弹窗引导确认并直接闭环
  if (nextStatus === 'closed' && ticket.human_confirmation_status === 'unreviewed') {
    alsoCloseAfterReview.value = true
    openReviewModal(ticket, 'confirmed')
    return
  }

  errorMsg.value = ''
  try {
    await api.updateTicket(ticket.ticket_id, { status: nextStatus })
    await loadTickets()
    copilot.bumpDataVersion()
  } catch (e: unknown) {
    errorMsg.value = e instanceof Error ? e.message : '更新工单状态失败。'
  }
}

async function forceCloseWithoutReview(ticket: TicketItem) {
  errorMsg.value = ''
  try {
    await api.updateTicket(ticket.ticket_id, { status: 'closed' })
    closeReviewModal()
    await loadTickets()
    copilot.bumpDataVersion()
  } catch (e: unknown) {
    reviewError.value = e instanceof Error ? e.message : '标记闭环失败。'
  }
}

function openReviewModal(ticket: TicketItem, decision: 'confirmed' | 'rejected') {
  reviewModalTicket.value = ticket
  reviewDecision.value = decision
  reviewNote.value = ticket.confirmation_note ?? ''
  reviewError.value = ''
}

function closeReviewModal() {
  reviewModalTicket.value = null
  reviewNote.value = ''
  reviewError.value = ''
  alsoCloseAfterReview.value = false
}

async function submitReview() {
  if (!reviewModalTicket.value) return
  const note = reviewNote.value.trim()
  if (!note) {
    reviewError.value = '请填写具体复核理由，便于团队审计溯源。'
    return
  }
  submitting.value = true
  reviewError.value = ''
  try {
    await api.updateTicket(reviewModalTicket.value.ticket_id, {
      human_confirmation_status: reviewDecision.value,
      confirmation_note: note,
      ...(alsoCloseAfterReview.value && reviewDecision.value === 'confirmed'
        ? { status: 'closed' as const }
        : {}),
    })
    closeReviewModal()
    await loadTickets()
    copilot.bumpDataVersion()
  } catch (e: unknown) {
    reviewError.value = e instanceof Error ? e.message : '提交人工复核意见失败。'
  } finally {
    submitting.value = false
  }
}

function openEditModal(ticket: TicketItem) {
  editModalTicket.value = ticket
  editForm.value = {
    recommended_action: ticket.recommended_action,
    priority: ticket.priority,
    owner_role: ticket.owner_role,
  }
  editError.value = ''
}

function closeEditModal() {
  editModalTicket.value = null
  editError.value = ''
}

async function submitEdit() {
  if (!editModalTicket.value) return
  const actionText = editForm.value.recommended_action.trim()
  if (actionText.length < 2) {
    editError.value = '整改方案内容不能为空。'
    return
  }
  submitting.value = true
  editError.value = ''
  try {
    await api.updateTicket(editModalTicket.value.ticket_id, {
      recommended_action: actionText,
      priority: editForm.value.priority,
      owner_role: editForm.value.owner_role,
    })
    closeEditModal()
    await loadTickets()
    copilot.bumpDataVersion()
  } catch (e: unknown) {
    editError.value = e instanceof Error ? e.message : '保存整改方案修改失败。'
  } finally {
    submitting.value = false
  }
}

async function submitCreate() {
  if (!form.value.issue_description.trim() || !form.value.recommended_action.trim()) return
  submitting.value = true
  errorMsg.value = ''
  try {
    const created = await api.createTicket(form.value)
    showCreateModal.value = false
    form.value.issue_description = ''
    form.value.recommended_action = ''
    activeStatusTab.value = 'pending'
    selectedTicketId.value = created.ticket_id
    await loadTickets()
    copilot.bumpDataVersion()
  } catch (e: unknown) {
    errorMsg.value = e instanceof Error ? e.message : '新建工单失败，请检查 SKU 是否存在。'
  } finally {
    submitting.value = false
  }
}

function jumpToAlert(alertId: string) {
  router.push({ path: '/alerts', query: { alert_id: alertId } })
}

function switchTab(tab: StatusTab) {
  activeStatusTab.value = tab
  selectedTicketId.value = filteredWorkbenchTickets.value[0]?.ticket_id ?? null
}

watch(filteredWorkbenchTickets, (list) => {
  if (!list.length) {
    selectedTicketId.value = null
  } else if (!selectedTicketId.value || !list.some((t) => t.ticket_id === selectedTicketId.value)) {
    selectedTicketId.value = list[0].ticket_id
  }
})

watch(() => route.query.id, applyDeepLinkIfPresent)
watch(() => copilot.dataVersion, loadTickets)
onMounted(loadTickets)
onBeforeUnmount(() => {
  if (highlightTimer) {
    clearTimeout(highlightTimer)
    highlightTimer = null
  }
})
</script>

<template>
  <div class="workspace-shell">
    <!-- 固定顶栏：标题 + 状态分栏 Tab（彻底分离三类工单）+ 视图切换与行动按钮 -->
    <header class="shrink-0 flex flex-wrap items-center justify-between gap-3.5">
      <div class="flex flex-wrap items-center gap-4">
        <div class="flex items-baseline gap-2.5">
          <h1 class="page-heading">整改工单</h1>
          <span class="text-[14px] font-medium text-slate-500 tabular-nums">
            共 {{ tickets.length }} 张
          </span>
        </div>

        <!-- 状态分段 Tab（工作台模式显示，彻底解耦待处理 / 处理中 / 已闭环） -->
        <div
          v-if="viewMode === 'workbench'"
          class="inline-flex items-center rounded-full bg-white/90 p-1 ring-1 ring-slate-900/[0.08] shadow-2xs"
        >
          <button
            v-for="tab in [
              { key: 'pending', label: '待处理', count: statusCounts.pending, dot: 'bg-[#E5484D]' },
              { key: 'in_progress', label: '处理中', count: statusCounts.in_progress, dot: 'bg-[#D97706]' },
              { key: 'closed', label: '已闭环', count: statusCounts.closed, dot: 'bg-[#10B981]' },
              { key: 'all', label: '全部', count: statusCounts.all, dot: 'bg-slate-400' },
            ] as const"
            :key="tab.key"
            type="button"
            @click="switchTab(tab.key)"
            class="inline-flex cursor-pointer items-center gap-2 rounded-full px-3.5 py-1.5 text-[13.5px] font-medium transition-all"
            :class="
              activeStatusTab === tab.key
                ? 'bg-[#0F172A] text-white shadow-xs'
                : 'text-slate-600 hover:text-slate-950'
            "
          >
            <span class="h-2 w-2 rounded-full" :class="tab.dot"></span>
            <span>{{ tab.label }}</span>
            <span
              class="rounded-full px-1.5 py-0.2 text-[12px] tabular-nums"
              :class="
                activeStatusTab === tab.key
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
        <!-- 视图切换：工作台（默认推荐） / 独立滚动看板 -->
        <div class="inline-flex rounded-full bg-white/90 p-1 ring-1 ring-slate-900/[0.08]">
          <button
            type="button"
            @click="viewMode = 'workbench'"
            class="inline-flex cursor-pointer items-center gap-1.5 rounded-full px-3 py-1 text-[13px] font-medium transition"
            :class="
              viewMode === 'workbench'
                ? 'bg-slate-900/[0.08] text-slate-950'
                : 'text-slate-500 hover:text-slate-900'
            "
          >
            <LayoutList class="h-3.5 w-3.5" />
            <span>工作台</span>
          </button>
          <button
            type="button"
            @click="viewMode = 'kanban'"
            class="inline-flex cursor-pointer items-center gap-1.5 rounded-full px-3 py-1 text-[13px] font-medium transition"
            :class="
              viewMode === 'kanban'
                ? 'bg-slate-900/[0.08] text-slate-950'
                : 'text-slate-500 hover:text-slate-900'
            "
          >
            <Columns3 class="h-3.5 w-3.5" />
            <span>看板</span>
          </button>
        </div>

        <button
          type="button"
          @click="copilot.toggleDrawer(true)"
          class="inline-flex h-10 cursor-pointer items-center gap-1.5 rounded-full bg-white/95 px-3.5 text-[13.5px] font-medium text-slate-700 ring-1 ring-slate-900/[0.08] transition hover:text-[#0071E3] hover:ring-[#0071E3]/30"
        >
          <Sparkles class="h-4 w-4 text-[#0071E3]" />
          <span>AI 副驾驶</span>
        </button>

        <button
          type="button"
          @click="showCreateModal = true"
          class="apple-primary-btn inline-flex h-10 cursor-pointer items-center gap-1.5 rounded-full px-4.5 text-[14px] font-medium"
        >
          <Plus class="h-4 w-4" />
          <span>新建工单</span>
        </button>
      </div>
    </header>

    <!-- 固定多维筛选条（区分差评品控 vs 断货补货 + 待人工确认 + 团队 + 搜索） -->
    <section
      class="surface-card shrink-0 flex flex-wrap items-center justify-between gap-3 px-4 py-3"
    >
      <div class="flex flex-wrap items-center gap-2.5">
        <!-- 业务类型分流 -->
        <div class="inline-flex rounded-full bg-slate-900/[0.045] p-0.5 text-[13px]">
          <button
            v-for="cat in [
              { key: 'all', label: '全部业务' },
              { key: 'quality', label: '差评品控' },
              { key: 'replenishment', label: '断货补货' },
            ] as const"
            :key="cat.key"
            type="button"
            @click="categoryFilter = cat.key"
            class="cursor-pointer rounded-full px-3 py-1 font-medium transition"
            :class="
              categoryFilter === cat.key
                ? 'bg-white text-slate-950 shadow-2xs'
                : 'text-slate-600 hover:text-slate-950'
            "
          >
            {{ cat.label }}
          </button>
        </div>

        <!-- 待人工复核一键筛选胶囊 -->
        <button
          type="button"
          @click="reviewFilter = reviewFilter === 'unreviewed' ? 'all' : 'unreviewed'"
          class="inline-flex cursor-pointer items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[13px] font-medium transition"
          :class="
            reviewFilter === 'unreviewed'
              ? 'bg-[#D97706] text-white shadow-xs'
              : 'bg-amber-500/[0.11] text-[#B45309] hover:bg-amber-500/[0.18]'
          "
        >
          <UserCheck class="h-3.5 w-3.5" />
          <span>待人工确认</span>
          <span
            class="rounded-full px-1.5 text-[12px] tabular-nums"
            :class="
              reviewFilter === 'unreviewed'
                ? 'bg-white/25 text-white'
                : 'bg-amber-600/15 text-[#92400E]'
            "
          >
            {{ unreviewedCount }}
          </span>
        </button>

        <!-- 来源与团队筛选 -->
        <select
          v-model="sourceFilter"
          class="h-8.5 rounded-full border border-slate-900/[0.09] bg-[#F8FAFC] px-3 text-[13px] font-medium text-slate-700 outline-none focus:border-[#0071E3]"
        >
          <option value="all">全部来源</option>
          <option value="agent_action">AI 建议</option>
          <option value="manual_action">人工新建</option>
          <option value="seed">基线演示</option>
        </select>

        <select
          v-model="ownerFilter"
          class="h-8.5 rounded-full border border-slate-900/[0.09] bg-[#F8FAFC] px-3 text-[13px] font-medium text-slate-700 outline-none focus:border-[#0071E3]"
        >
          <option value="">全部团队</option>
          <option value="supply_chain">供应链团队</option>
          <option value="operations">跨境运营</option>
          <option value="quality_assurance">品控质检</option>
          <option value="customer_support">客服售后</option>
        </select>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <!-- 搜索框 -->
        <div class="relative">
          <Search
            class="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400"
          />
          <input
            v-model="searchQuery"
            type="text"
            placeholder="搜商品 / SKU / 单号..."
            class="h-8.5 w-52 rounded-full border border-slate-900/[0.09] bg-[#F8FAFC] pl-8.5 pr-3 text-[13px] text-slate-800 outline-none transition placeholder:text-slate-400 focus:w-64 focus:border-[#0071E3] focus:bg-white"
          />
        </div>

        <button
          v-if="hasActiveSecondaryFilters"
          type="button"
          @click="resetFilters"
          class="inline-flex cursor-pointer items-center gap-1 rounded-full px-3 py-1 text-[13px] font-medium text-[#0071E3] hover:bg-[#0071E3]/[0.08]"
        >
          <RotateCcw class="h-3.5 w-3.5" />
          重置
        </button>
      </div>
    </section>

    <!-- 异常提示条 -->
    <div
      v-if="errorMsg"
      class="surface-card shrink-0 flex items-center justify-between gap-3 border-[#E5484D]/30 bg-rose-50/80 px-5 py-3 text-[14px] text-rose-700"
    >
      <div class="flex items-center gap-2">
        <AlertTriangle class="h-4 w-4 shrink-0" />
        <span>{{ errorMsg }}</span>
      </div>
      <button
        type="button"
        @click="errorMsg = ''"
        class="cursor-pointer text-[13px] font-medium underline"
      >
        关闭
      </button>
    </div>

    <!-- ==================== 模式 1：主从分屏工作台（默认推荐） ==================== -->
    <div
      v-if="viewMode === 'workbench'"
      class="grid min-h-0 flex-1 grid-cols-1 gap-5 lg:grid-cols-12"
    >
      <!-- 左栏（5列）：固定头部 + 独立垂直滚动队列 + 底部队列状态锚点（永不头重脚轻） -->
      <section class="surface-card flex min-h-0 flex-col overflow-hidden lg:col-span-5">
        <div
          class="shrink-0 flex items-center justify-between border-b border-slate-100 bg-white px-4 py-3"
        >
          <span class="text-[13.5px] font-medium text-slate-600 tabular-nums">
            当前列表
            <strong class="mx-0.5 text-slate-950">{{ filteredWorkbenchTickets.length }}</strong>
            张工单
          </span>

          <button
            type="button"
            @click="groupBySku = !groupBySku"
            class="inline-flex cursor-pointer items-center gap-1.5 rounded-full px-3 py-1 text-[12.5px] font-medium transition"
            :class="
              groupBySku
                ? 'bg-[#0071E3]/[0.12] text-[#0071E3]'
                : 'bg-slate-100 text-slate-600 hover:bg-slate-200/70'
            "
          >
            <Layers class="h-3.5 w-3.5" />
            <span>按 SKU 归组</span>
          </button>
        </div>

        <!-- 独立滚动工单列表 -->
        <div class="flex-1 overflow-y-auto bg-[#FAFBFD] p-3.5 space-y-2.5">
          <!-- 分组模式 -->
          <template v-if="groupBySku && groupedBySkuList.length">
            <div v-for="group in groupedBySkuList" :key="group.skuId" class="space-y-2">
              <div
                class="sticky top-0 z-10 flex items-center justify-between rounded-xl bg-[#EEF2F6]/95 px-3 py-1.5 text-[13px] font-semibold text-slate-700 backdrop-blur-sm"
              >
                <span class="flex items-center gap-2">
                  <Package class="h-3.5 w-3.5 text-[#0071E3]" />
                  {{ group.title }}
                  <span class="font-mono text-[12px] font-normal text-slate-500">{{
                    group.skuId
                  }}</span>
                </span>
                <span class="rounded-full bg-white px-2 py-0.5 text-[12px] tabular-nums">
                  {{ group.items.length }} 张
                </span>
              </div>

              <article
                v-for="t in group.items"
                :key="t.ticket_id"
                :data-ticket-id="t.ticket_id"
                @click="selectedTicketId = t.ticket_id"
                class="relative cursor-pointer overflow-hidden rounded-2xl border bg-white p-4 pl-5 transition-all"
                :class="[
                  selectedTicket?.ticket_id === t.ticket_id
                    ? 'border-[#0071E3]/60 ring-3 ring-[#0071E3]/[0.1] shadow-sm'
                    : 'border-slate-900/[0.07] hover:border-slate-900/[0.16] hover:shadow-xs',
                  highlightedTicketId === t.ticket_id ? 'ticket-jump-highlight' : '',
                ]"
              >
                <span
                  class="absolute inset-y-0 left-0 w-1"
                  :class="priorityMeta(t.priority).stripe"
                ></span>

                <div class="flex items-center justify-between gap-2">
                  <div class="flex items-center gap-2 min-w-0">
                    <span
                      class="rounded-md px-2 py-0.5 text-[12px] font-medium"
                      :class="categoryMeta(t).cls"
                    >
                      {{ categoryMeta(t).short }}
                    </span>
                    <span class="font-mono text-[12.5px] font-medium text-slate-600 tabular-nums">
                      {{ shortTicketCode(t.ticket_id) }}
                    </span>
                  </div>
                  <span
                    class="shrink-0 rounded-full px-2.5 py-0.5 text-[12px] font-medium"
                    :class="reviewBadgeMeta(t.human_confirmation_status).cls"
                  >
                    {{ reviewBadgeMeta(t.human_confirmation_status).short }}
                  </span>
                </div>

                <p class="mt-2 text-[14px] leading-[1.55] text-slate-800 line-clamp-2">
                  {{ humanizeIssueText(t.issue_description) }}
                </p>

                <div class="mt-2.5 flex items-center justify-between text-[12.5px] text-slate-500">
                  <div class="flex items-center gap-2">
                    <span>{{ t.owner_role_zh }}</span>
                    <span>·</span>
                    <span
                      class="inline-flex items-center gap-1 font-medium"
                      :class="sourceBadgeMeta(t).isAi ? 'text-[#0071E3]' : 'text-slate-600'"
                    >
                      <Sparkles v-if="sourceBadgeMeta(t).isAi" class="h-3 w-3" />
                      {{ sourceBadgeMeta(t).label }}
                    </span>
                  </div>
                  <span class="tabular-nums">{{ shortTime(t.updated_at) }}</span>
                </div>
              </article>
            </div>
          </template>

          <!-- 平铺列表模式（默认） -->
          <template v-else-if="filteredWorkbenchTickets.length">
            <article
              v-for="t in filteredWorkbenchTickets"
              :key="t.ticket_id"
              :data-ticket-id="t.ticket_id"
              @click="selectedTicketId = t.ticket_id"
              class="relative cursor-pointer overflow-hidden rounded-2xl border bg-white p-4 pl-5 transition-all"
              :class="[
                selectedTicket?.ticket_id === t.ticket_id
                  ? 'border-[#0071E3]/60 ring-3 ring-[#0071E3]/[0.1] shadow-sm'
                  : 'border-slate-900/[0.07] hover:border-slate-900/[0.16] hover:shadow-xs',
                highlightedTicketId === t.ticket_id ? 'ticket-jump-highlight' : '',
              ]"
            >
              <!-- 左侧优先级语义色条 -->
              <span
                class="absolute inset-y-0 left-0 w-1"
                :class="priorityMeta(t.priority).stripe"
              ></span>

              <!-- 第 1 行：商品主标题 + SKU + 复核状态（一眼看懂对象与紧迫度） -->
              <div class="flex items-start justify-between gap-2.5">
                <div class="flex flex-wrap items-baseline gap-2 min-w-0">
                  <h3 class="text-[15.5px] font-semibold text-slate-950 truncate">
                    {{ cleanSkuTitle(t.sku_title) }}
                  </h3>
                  <span class="font-mono text-[13px] font-medium text-slate-500 tabular-nums">
                    {{ t.sku_id }}
                  </span>
                </div>

                <span
                  class="shrink-0 rounded-full px-2.5 py-0.5 text-[12.5px] font-medium"
                  :class="reviewBadgeMeta(t.human_confirmation_status).cls"
                >
                  {{ reviewBadgeMeta(t.human_confirmation_status).short }}
                </span>
              </div>

              <!-- 第 2–3 行：两行完整问题描述，告别一刀切截断 -->
              <p class="mt-2 text-[14px] leading-[1.58] text-slate-700 line-clamp-2">
                {{ humanizeIssueText(t.issue_description) }}
              </p>

              <!-- 第 4 行：业务标签 + 责任部门 + 来源 + 精简单号 + 时间 -->
              <div
                class="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-[12.5px] text-slate-500"
              >
                <div class="flex flex-wrap items-center gap-1.5">
                  <span
                    class="rounded-md px-2 py-0.5 text-[12px] font-medium"
                    :class="categoryMeta(t).cls"
                  >
                    {{ categoryMeta(t).short }}
                  </span>
                  <span class="rounded-md bg-slate-100 px-2 py-0.5 text-[12px] text-slate-700">
                    {{ t.owner_role_zh }}
                  </span>
                  <span
                    class="inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[12px] font-medium"
                    :class="sourceBadgeMeta(t).cls"
                  >
                    <Sparkles v-if="sourceBadgeMeta(t).isAi" class="h-3 w-3" />
                    <User v-else class="h-3 w-3" />
                    {{ sourceBadgeMeta(t).label }}
                  </span>
                  <span
                    v-if="(skuRepeatCounts[t.sku_id] || 0) >= 3 && !groupBySku"
                    class="rounded-md bg-slate-900/[0.05] px-1.5 py-0.5 text-[11.5px] text-slate-500"
                    title="可点击右上角「按 SKU 归组」合并查看"
                  >
                    同品×{{ skuRepeatCounts[t.sku_id] }}
                  </span>
                </div>

                <div class="flex items-center gap-2 font-mono text-[12px] text-slate-500 tabular-nums">
                  <span>{{ shortTicketCode(t.ticket_id) }}</span>
                  <span>·</span>
                  <span>{{ shortTime(t.updated_at) }}</span>
                </div>
              </div>
            </article>
          </template>

          <div
            v-else-if="!loading"
            class="flex flex-col items-center justify-center py-16 text-center space-y-2"
          >
            <CheckCircle2 class="h-8 w-8 text-emerald-500/70" />
            <div class="text-[15px] font-medium text-slate-700">当前筛选条件下暂无工单</div>
            <button
              v-if="hasActiveSecondaryFilters"
              type="button"
              @click="resetFilters"
              class="mt-1 cursor-pointer rounded-full bg-[#0071E3]/[0.1] px-4 py-1.5 text-[13px] font-medium text-[#0071E3] hover:bg-[#0071E3] hover:text-white transition"
            >
              清空筛选条件
            </button>
          </div>
        </div>

        <!-- 左栏底部贴底队列导览条（避免少量工单时左下角空洞） -->
        <div
          class="shrink-0 flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 bg-white px-4 py-3 text-[13px] text-slate-600"
        >
          <span class="tabular-nums">
            全局进度：待处理 <strong class="text-[#C8282E]">{{ statusCounts.pending }}</strong> ·
            处理中 <strong class="text-[#B45309]">{{ statusCounts.in_progress }}</strong> · 已闭环
            <strong class="text-[#047857]">{{ statusCounts.closed }}</strong>
          </span>
          <button
            v-if="activeStatusTab === 'pending' && statusCounts.in_progress > 0"
            type="button"
            @click="switchTab('in_progress')"
            class="cursor-pointer font-medium text-[#0071E3] hover:underline"
          >
            去跟进处理中 ({{ statusCounts.in_progress }}) →
          </button>
          <button
            v-else-if="activeStatusTab !== 'pending' && statusCounts.pending > 0"
            type="button"
            @click="switchTab('pending')"
            class="cursor-pointer font-medium text-[#E5484D] hover:underline"
          >
            回到待处理 ({{ statusCounts.pending }}) →
          </button>
        </div>
      </section>

      <!-- 右栏（7列）：固定顶栏 + 舒适大字滚动体 + 固定底操作栏 -->
      <section
        class="surface-card flex min-h-0 flex-col overflow-hidden transition-shadow duration-300 lg:col-span-7"
        :class="
          selectedTicket && highlightedTicketId === selectedTicket.ticket_id
            ? 'ticket-detail-highlight'
            : ''
        "
      >
        <template v-if="selectedTicket">
          <!-- 固定右侧详情顶栏 -->
          <div class="shrink-0 border-b border-slate-100 bg-white px-6 py-4 space-y-3.5">
            <div class="flex flex-wrap items-start justify-between gap-3">
              <div class="space-y-1">
                <div class="flex flex-wrap items-center gap-2.5">
                  <span
                    v-if="highlightedTicketId === selectedTicket.ticket_id"
                    class="inline-flex items-center gap-1 rounded-full bg-[#0071E3] px-2.5 py-0.5 text-[11.5px] font-medium text-white shadow-xs"
                  >
                    已定位工单
                  </span>
                  <h2 class="text-[19px] font-semibold text-slate-950">
                    {{ cleanSkuTitle(selectedTicket.sku_title) }}
                  </h2>
                  <span
                    class="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[13px] font-medium text-slate-700 tabular-nums"
                  >
                    {{ selectedTicket.sku_id }}
                  </span>
                  <span
                    class="rounded-full px-2.5 py-0.5 text-[12.5px] font-medium"
                    :class="priorityMeta(selectedTicket.priority).badge"
                  >
                    {{ priorityMeta(selectedTicket.priority).label }}
                  </span>
                  <span
                    class="rounded-full px-2.5 py-0.5 text-[12.5px] font-medium"
                    :class="categoryMeta(selectedTicket).cls"
                  >
                    {{ categoryMeta(selectedTicket).label }}
                  </span>
                </div>

                <div class="flex flex-wrap items-center gap-2.5 text-[13px] text-slate-500">
                  <button
                    type="button"
                    @click="copyTicketId(selectedTicket.ticket_id)"
                    class="inline-flex cursor-pointer items-center gap-1 font-mono hover:text-[#0071E3] transition"
                    title="点击复制完整工单号"
                  >
                    <span>{{ selectedTicket.ticket_id }}</span>
                    <Check v-if="copiedTicketId === selectedTicket.ticket_id" class="h-3.5 w-3.5 text-[#10B981]" />
                    <Copy v-else class="h-3.5 w-3.5" />
                  </button>
                  <span>·</span>
                  <span>更新于 {{ shortTime(selectedTicket.updated_at) }}</span>
                </div>
              </div>

              <!-- 三段式流转进度条 -->
              <div
                class="inline-flex items-center gap-1.5 rounded-full bg-slate-100/90 px-3 py-1.5 text-[12.5px] font-medium"
              >
                <span
                  class="rounded-full px-2.5 py-0.5 transition"
                  :class="
                    selectedTicket.status === 'pending'
                      ? 'bg-[#E5484D] text-white'
                      : 'text-slate-500'
                  "
                >
                  1. 待处理
                </span>
                <span class="text-slate-300">→</span>
                <span
                  class="rounded-full px-2.5 py-0.5 transition"
                  :class="
                    selectedTicket.status === 'in_progress'
                      ? 'bg-[#D97706] text-white'
                      : 'text-slate-500'
                  "
                >
                  2. 处理中
                </span>
                <span class="text-slate-300">→</span>
                <span
                  class="rounded-full px-2.5 py-0.5 transition"
                  :class="
                    selectedTicket.status === 'closed'
                      ? 'bg-[#10B981] text-white'
                      : 'text-slate-500'
                  "
                >
                  3. 已闭环
                </span>
              </div>
            </div>

            <!-- 4 项紧凑业务属性条 -->
            <div class="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              <div class="rounded-xl bg-[#F8FAFC] px-3.5 py-2 border border-slate-900/[0.05]">
                <div class="text-[12px] text-slate-500">责任团队</div>
                <div class="mt-0.5 text-[14px] font-semibold text-slate-900">
                  {{ selectedTicket.owner_role_zh }}
                </div>
              </div>
              <div class="rounded-xl bg-[#F8FAFC] px-3.5 py-2 border border-slate-900/[0.05]">
                <div class="text-[12px] text-slate-500">工单来源</div>
                <div class="mt-0.5 text-[14px] font-semibold text-slate-900">
                  {{ sourceBadgeMeta(selectedTicket).label }}
                </div>
              </div>
              <div class="rounded-xl bg-[#F8FAFC] px-3.5 py-2 border border-slate-900/[0.05]">
                <div class="text-[12px] text-slate-500">人工复核</div>
                <div
                  class="mt-0.5 text-[14px] font-semibold"
                  :class="
                    selectedTicket.human_confirmation_status === 'confirmed'
                      ? 'text-[#047857]'
                      : selectedTicket.human_confirmation_status === 'rejected'
                        ? 'text-[#C8282E]'
                        : 'text-[#B45309]'
                  "
                >
                  {{ reviewBadgeMeta(selectedTicket.human_confirmation_status).label }}
                </div>
              </div>
              <div class="rounded-xl bg-[#F8FAFC] px-3.5 py-2 border border-slate-900/[0.05]">
                <div class="text-[12px] text-slate-500">创建时间</div>
                <div class="mt-0.5 text-[14px] font-semibold text-slate-900 tabular-nums">
                  {{ shortTime(selectedTicket.created_at) }}
                </div>
              </div>
            </div>
          </div>

          <!-- 右侧独立滚动详情区（大字高对比度阅读体验） -->
          <div class="flex-1 overflow-y-auto px-6 py-5 space-y-5 bg-[#FCFDFE]">
            <!-- 1. 问题描述与关联预警 -->
            <div class="space-y-2">
              <div class="flex flex-wrap items-center justify-between gap-2">
                <h3 class="text-[14px] font-semibold text-slate-900">异常与问题描述</h3>
                <button
                  v-if="selectedTicket.alert_id"
                  type="button"
                  @click="jumpToAlert(selectedTicket.alert_id)"
                  class="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-[#0071E3]/[0.09] px-3 py-1 text-[12.5px] font-medium text-[#0071E3] transition hover:bg-[#0071E3] hover:text-white"
                >
                  <BellRing class="h-3.5 w-3.5" />
                  <span>查看触发预警与差评原文 →</span>
                </button>
              </div>
              <div
                class="rounded-2xl border border-slate-900/[0.07] bg-white p-4 text-[14.5px] leading-[1.7] text-slate-800"
              >
                {{ humanizeIssueText(selectedTicket.issue_description) }}
              </div>
            </div>

            <!-- 2. 当前执行整改方案（可随时改写/改派） -->
            <div class="space-y-2">
              <div class="flex items-center justify-between gap-2">
                <div class="flex items-center gap-2">
                  <h3 class="text-[14px] font-semibold text-slate-900">当前执行整改方案</h3>
                  <span
                    v-if="isActionModifiedFromAi(selectedTicket)"
                    class="rounded-full bg-amber-500/[0.14] px-2.5 py-0.5 text-[12px] font-medium text-[#B45309]"
                  >
                    已由运营修订
                  </span>
                </div>
                <button
                  type="button"
                  @click="openEditModal(selectedTicket)"
                  class="inline-flex cursor-pointer items-center gap-1.5 rounded-full px-3 py-1 text-[13px] font-medium text-[#0071E3] transition hover:bg-[#0071E3]/[0.08]"
                >
                  <Pencil class="h-3.5 w-3.5" />
                  <span>改写方案 / 改派团队</span>
                </button>
              </div>
              <div
                class="rounded-2xl border border-slate-900/[0.08] bg-white p-4.5 text-[15px] leading-[1.75] text-slate-900 shadow-2xs"
              >
                {{ selectedTicket.recommended_action }}
              </div>
            </div>

            <!-- 3. AI 原始建议只读溯源区 -->
            <div
              v-if="selectedTicket.agent_suggestion"
              class="rounded-2xl border border-[#0071E3]/20 bg-[#0071E3]/[0.035] p-4.5 space-y-2"
            >
              <div class="flex flex-wrap items-center justify-between gap-2">
                <span class="inline-flex items-center gap-1.5 text-[13.5px] font-semibold text-[#0071E3]">
                  <Sparkles class="h-4 w-4" />
                  AI 原始建议（只读留痕，改写后仍可对比溯源）
                </span>
                <span
                  v-if="selectedTicket.agent_model_version"
                  class="rounded-md bg-white/80 px-2 py-0.5 font-mono text-[12px] text-slate-500"
                >
                  {{ selectedTicket.agent_model_version }}
                </span>
              </div>
              <p class="text-[14px] leading-[1.68] text-slate-700">
                {{ selectedTicket.agent_suggestion }}
              </p>
            </div>

            <!-- 4. 人工复核状态与审计意见 -->
            <div
              v-if="selectedTicket.human_confirmation_status === 'unreviewed'"
              class="rounded-2xl border border-amber-300/60 bg-amber-50/75 p-4 flex flex-wrap items-center justify-between gap-3"
            >
              <div class="space-y-0.5">
                <div class="text-[14px] font-semibold text-amber-950">
                  此工单尚未完成人工复核
                </div>
                <p class="text-[13px] text-amber-900/80">
                  建议先核对差评/库存数据，确认整改方案可执行或填写理由驳回，以便留存团队审计记录。
                </p>
              </div>
              <div class="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  @click="openReviewModal(selectedTicket, 'confirmed')"
                  class="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-[#059669] px-4 py-2 text-[13px] font-medium text-white shadow-xs transition hover:bg-emerald-700"
                >
                  <UserCheck class="h-4 w-4" /> 人工确认
                </button>
                <button
                  type="button"
                  @click="openReviewModal(selectedTicket, 'rejected')"
                  class="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-white px-4 py-2 text-[13px] font-medium text-[#C8282E] ring-1 ring-[#E5484D]/30 transition hover:bg-rose-50"
                >
                  <ShieldX class="h-4 w-4" /> 驳回方案
                </button>
              </div>
            </div>

            <div
              v-else
              class="rounded-2xl border p-4.5 space-y-2"
              :class="
                selectedTicket.human_confirmation_status === 'rejected'
                  ? 'border-[#E5484D]/25 bg-rose-50/70 text-rose-950'
                  : 'border-emerald-300/60 bg-emerald-50/65 text-emerald-950'
              "
            >
              <div class="flex flex-wrap items-center justify-between gap-2 text-[13px]">
                <span class="inline-flex items-center gap-1.5 font-semibold">
                  <ShieldCheck class="h-4 w-4" />
                  人工复核结论：{{ reviewBadgeMeta(selectedTicket.human_confirmation_status).label }}
                </span>
                <div class="flex items-center gap-3">
                  <span
                    v-if="selectedTicket.human_confirmed_at"
                    class="inline-flex items-center gap-1 text-[12.5px] opacity-80 tabular-nums"
                  >
                    <Clock class="h-3.5 w-3.5" /> {{ shortTime(selectedTicket.human_confirmed_at) }}
                  </span>
                  <button
                    type="button"
                    @click="openReviewModal(selectedTicket, selectedTicket.human_confirmation_status)"
                    class="cursor-pointer text-[12.5px] font-medium underline underline-offset-2 hover:opacity-80"
                  >
                    修改意见
                  </button>
                </div>
              </div>
              <p v-if="selectedTicket.confirmation_note" class="text-[14px] leading-[1.65]">
                {{ selectedTicket.confirmation_note }}
              </p>
            </div>
          </div>

          <!-- 固定右侧底部操作条（始终触手可及） -->
          <div
            class="shrink-0 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 bg-white px-6 py-3.5"
          >
            <div class="flex flex-wrap items-center gap-2">
              <button
                type="button"
                @click="openEditModal(selectedTicket)"
                class="inline-flex h-9.5 cursor-pointer items-center gap-1.5 rounded-full bg-slate-100 px-4 text-[13.5px] font-medium text-slate-700 transition hover:bg-slate-200"
              >
                <Pencil class="h-3.5 w-3.5" />
                改写 / 改派
              </button>

              <template v-if="selectedTicket.human_confirmation_status === 'unreviewed'">
                <button
                  type="button"
                  @click="openReviewModal(selectedTicket, 'confirmed')"
                  class="inline-flex h-9.5 cursor-pointer items-center gap-1.5 rounded-full bg-emerald-500/[0.12] px-4 text-[13.5px] font-medium text-[#047857] transition hover:bg-[#059669] hover:text-white"
                >
                  <UserCheck class="h-4 w-4" /> 人工确认
                </button>
                <button
                  type="button"
                  @click="openReviewModal(selectedTicket, 'rejected')"
                  class="inline-flex h-9.5 cursor-pointer items-center gap-1.5 rounded-full bg-[#E5484D]/[0.1] px-4 text-[13.5px] font-medium text-[#C8282E] transition hover:bg-[#E5484D] hover:text-white"
                >
                  <ShieldX class="h-4 w-4" /> 驳回
                </button>
              </template>
              <button
                v-else
                type="button"
                @click="openReviewModal(selectedTicket, selectedTicket.human_confirmation_status)"
                class="inline-flex h-9.5 cursor-pointer items-center gap-1.5 rounded-full bg-slate-100 px-4 text-[13.5px] font-medium text-slate-700 transition hover:bg-slate-200"
              >
                <ShieldCheck class="h-4 w-4" /> 修改复核
              </button>
            </div>

            <div class="flex items-center gap-2.5">
              <button
                v-if="selectedTicket.status === 'pending'"
                type="button"
                @click="moveStatus(selectedTicket, 'in_progress')"
                class="apple-primary-btn inline-flex h-10 cursor-pointer items-center gap-1.5 rounded-full px-5 text-[14px] font-medium"
              >
                <span>开始处理</span>
                <ArrowRight class="h-4 w-4" />
              </button>

              <button
                v-else-if="selectedTicket.status === 'in_progress'"
                type="button"
                @click="moveStatus(selectedTicket, 'closed')"
                class="inline-flex h-10 cursor-pointer items-center gap-1.5 rounded-full bg-[#059669] px-5 text-[14px] font-medium text-white shadow-xs transition hover:bg-emerald-700"
              >
                <CheckCircle2 class="h-4 w-4" />
                <span>
                  {{
                    selectedTicket.human_confirmation_status === 'unreviewed'
                      ? '确认并标记闭环'
                      : '标记闭环'
                  }}
                </span>
              </button>

              <button
                v-else
                type="button"
                @click="moveStatus(selectedTicket, 'in_progress')"
                class="inline-flex h-9.5 cursor-pointer items-center gap-1.5 rounded-full bg-slate-100 px-4 text-[13.5px] font-medium text-slate-700 transition hover:bg-slate-200"
              >
                <RotateCcw class="h-3.5 w-3.5" />
                <span>重新打开跟进</span>
              </button>
            </div>
          </div>
        </template>

        <div
          v-else
          class="flex flex-1 flex-col items-center justify-center p-10 text-center text-slate-500 space-y-2"
        >
          <LayoutList class="h-9 w-9 text-slate-300" />
          <div class="text-[15px] font-medium text-slate-700">请选择左侧任意工单查看完整处置方案</div>
          <p class="text-[13.5px] text-slate-400">
            支持查看 AI 原始溯源建议、人工复核留痕、一键改写方案与流程推进
          </p>
        </div>
      </section>
    </div>

    <!-- ==================== 模式 2：升级版独立滚动固定列头看板 ==================== -->
    <div v-else class="flex min-h-0 flex-1 gap-5 overflow-x-auto pb-1">
      <div
        v-for="col in kanbanColumns"
        :key="col.key"
        class="flex min-h-0 flex-col rounded-[22px] border border-slate-900/[0.06] bg-white/65 transition-all"
        :class="
          col.key === 'closed' && collapseClosedCol
            ? 'w-[56px] shrink-0 items-center py-4'
            : 'min-w-[340px] flex-1 overflow-hidden'
        "
      >
        <!-- 已闭环列折叠态 -->
        <template v-if="col.key === 'closed' && collapseClosedCol">
          <button
            type="button"
            @click="collapseClosedCol = false"
            title="展开已闭环列"
            class="flex h-full w-full cursor-pointer flex-col items-center gap-3 text-slate-600 hover:text-slate-950"
          >
            <PanelRightOpen class="h-4.5 w-4.5" />
            <span class="rounded-full bg-emerald-500/[0.14] px-2 py-0.5 text-[12px] font-semibold text-[#047857] tabular-nums">
              {{ col.items.length }}
            </span>
            <span class="[writing-mode:vertical-rl] text-[14px] font-semibold tracking-widest">
              已闭环归档
            </span>
          </button>
        </template>

        <!-- 展开态：固定列头 + 独立垂直滚动卡片区 -->
        <template v-else>
          <div
            class="shrink-0 flex items-center justify-between border-b border-slate-900/[0.06] bg-white/95 px-4.5 py-3.5"
          >
            <div class="flex items-center gap-2.5">
              <span class="h-2.5 w-2.5 rounded-full" :class="col.dotCls"></span>
              <h2 class="text-[15.5px] font-semibold text-slate-900">{{ col.title }}</h2>
              <span
                class="rounded-full px-2.5 py-0.5 text-[12.5px] font-semibold tabular-nums"
                :class="col.badgeCls"
              >
                {{ col.items.length }}
              </span>
            </div>

            <button
              v-if="col.key === 'closed'"
              type="button"
              @click="collapseClosedCol = true"
              title="折叠已闭环列，给活跃工单更多视野"
              class="inline-flex cursor-pointer items-center gap-1 rounded-full px-2.5 py-1 text-[12px] font-medium text-slate-500 hover:bg-slate-100 hover:text-slate-900"
            >
              <PanelRightClose class="h-3.5 w-3.5" />
              收起
            </button>
          </div>

          <div class="flex-1 overflow-y-auto p-3.5 space-y-3">
            <article
              v-for="t in col.items"
              :key="t.ticket_id"
              :data-ticket-id="t.ticket_id"
              @click="kanbanDrawerTicketId = t.ticket_id"
              class="relative cursor-pointer overflow-hidden rounded-2xl border border-slate-900/[0.07] bg-white p-4 pl-5 shadow-2xs transition hover:-translate-y-0.5 hover:border-[#0071E3]/45 hover:shadow-md"
              :class="highlightedTicketId === t.ticket_id ? 'ticket-jump-highlight' : ''"
            >
              <span
                class="absolute inset-y-0 left-0 w-1"
                :class="priorityMeta(t.priority).stripe"
              ></span>

              <div class="flex items-start justify-between gap-2">
                <div class="flex flex-wrap items-baseline gap-2 min-w-0">
                  <span class="text-[15px] font-semibold text-slate-950 truncate">
                    {{ cleanSkuTitle(t.sku_title) }}
                  </span>
                  <span class="font-mono text-[12.5px] text-slate-500 tabular-nums">
                    {{ t.sku_id }}
                  </span>
                </div>
                <span
                  class="shrink-0 rounded-full px-2.5 py-0.5 text-[12px] font-medium"
                  :class="reviewBadgeMeta(t.human_confirmation_status).cls"
                >
                  {{ reviewBadgeMeta(t.human_confirmation_status).short }}
                </span>
              </div>

              <p class="mt-2 text-[14px] leading-[1.55] text-slate-700 line-clamp-2">
                {{ humanizeIssueText(t.issue_description) }}
              </p>

              <div
                class="mt-3 flex items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-[12.5px]"
              >
                <div class="flex items-center gap-1.5 text-slate-500">
                  <span class="rounded-md px-2 py-0.5 text-[12px] font-medium" :class="categoryMeta(t).cls">
                    {{ categoryMeta(t).short }}
                  </span>
                  <span>{{ t.owner_role_zh }}</span>
                </div>

                <div class="flex items-center gap-1.5" @click.stop>
                  <button
                    v-if="t.status === 'pending'"
                    type="button"
                    @click="moveStatus(t, 'in_progress')"
                    class="cursor-pointer rounded-full bg-[#0071E3]/[0.1] px-3 py-1 text-[12.5px] font-medium text-[#0071E3] transition hover:bg-[#0071E3] hover:text-white"
                  >
                    处理
                  </button>
                  <button
                    v-else-if="t.status === 'in_progress'"
                    type="button"
                    @click="moveStatus(t, 'closed')"
                    class="cursor-pointer rounded-full bg-emerald-500/[0.12] px-3 py-1 text-[12.5px] font-medium text-[#047857] transition hover:bg-[#059669] hover:text-white"
                  >
                    闭环
                  </button>
                </div>
              </div>
            </article>

            <div
              v-if="!col.items.length && !loading"
              class="flex h-36 items-center justify-center rounded-2xl border border-dashed border-slate-900/[0.08] text-[14px] text-slate-400"
            >
              暂无{{ col.title }}工单
            </div>
          </div>
        </template>
      </div>
    </div>

    <!-- 看板点击卡片后的右侧滑出详情抽屉（告别窄列手风琴展开） -->
    <transition name="backdrop-fade">
      <div
        v-if="kanbanDrawerTicket"
        @click="kanbanDrawerTicketId = null"
        class="fixed inset-0 z-40 bg-slate-950/20 backdrop-blur-[2px]"
      ></div>
    </transition>
    <transition name="drawer-slide">
      <div
        v-if="kanbanDrawerTicket"
        class="fixed top-4 right-4 bottom-4 z-50 flex w-[calc(100vw-32px)] max-w-[580px] flex-col overflow-hidden rounded-[24px] bg-white shadow-2xl ring-1 ring-slate-900/[0.08]"
      >
        <div class="shrink-0 flex items-start justify-between border-b border-slate-100 px-6 py-4">
          <div>
            <div class="flex items-center gap-2">
              <h3 class="text-[18px] font-semibold text-slate-950">
                {{ cleanSkuTitle(kanbanDrawerTicket.sku_title) }}
              </h3>
              <span class="font-mono text-[13px] text-slate-500">{{ kanbanDrawerTicket.sku_id }}</span>
            </div>
            <div class="mt-1 font-mono text-[12.5px] text-slate-500">
              {{ kanbanDrawerTicket.ticket_id }} · {{ kanbanDrawerTicket.owner_role_zh }}
            </div>
          </div>
          <button
            type="button"
            @click="kanbanDrawerTicketId = null"
            class="flex h-8 w-8 cursor-pointer items-center justify-center rounded-full bg-slate-100 text-slate-600 hover:bg-slate-200"
          >
            <X class="h-4 w-4" />
          </button>
        </div>

        <div class="flex-1 overflow-y-auto px-6 py-5 space-y-4">
          <div>
            <div class="mb-1.5 text-[13px] font-semibold text-slate-500">问题描述</div>
            <div class="rounded-2xl bg-[#F8FAFC] p-4 text-[14.5px] leading-[1.68] text-slate-800">
              {{ humanizeIssueText(kanbanDrawerTicket.issue_description) }}
            </div>
          </div>

          <div>
            <div class="mb-1.5 flex items-center justify-between">
              <span class="text-[13px] font-semibold text-slate-500">当前执行整改方案</span>
              <button
                type="button"
                @click="openEditModal(kanbanDrawerTicket)"
                class="cursor-pointer text-[13px] font-medium text-[#0071E3] hover:underline"
              >
                改写方案
              </button>
            </div>
            <div class="rounded-2xl border border-slate-900/[0.08] p-4 text-[14.5px] leading-[1.7] text-slate-900">
              {{ kanbanDrawerTicket.recommended_action }}
            </div>
          </div>

          <div
            v-if="kanbanDrawerTicket.agent_suggestion"
            class="rounded-2xl border border-[#0071E3]/20 bg-[#0071E3]/[0.04] p-4 space-y-1.5"
          >
            <div class="text-[13px] font-semibold text-[#0071E3]">AI 原始建议（只读溯源）</div>
            <div class="text-[14px] leading-[1.65] text-slate-700">
              {{ kanbanDrawerTicket.agent_suggestion }}
            </div>
          </div>
        </div>

        <div class="shrink-0 flex items-center justify-between border-t border-slate-100 px-6 py-4">
          <div class="flex items-center gap-2">
            <button
              type="button"
              @click="openReviewModal(kanbanDrawerTicket, 'confirmed')"
              class="cursor-pointer rounded-full bg-emerald-500/[0.12] px-4 py-2 text-[13.5px] font-medium text-[#047857] hover:bg-[#059669] hover:text-white transition"
            >
              人工确认
            </button>
            <button
              type="button"
              @click="openReviewModal(kanbanDrawerTicket, 'rejected')"
              class="cursor-pointer rounded-full bg-[#E5484D]/[0.1] px-4 py-2 text-[13.5px] font-medium text-[#C8282E] hover:bg-[#E5484D] hover:text-white transition"
            >
              驳回
            </button>
          </div>
          <button
            v-if="kanbanDrawerTicket.status === 'pending'"
            type="button"
            @click="moveStatus(kanbanDrawerTicket, 'in_progress')"
            class="apple-primary-btn cursor-pointer rounded-full px-5 py-2 text-[14px] font-medium"
          >
            开始处理 →
          </button>
          <button
            v-else-if="kanbanDrawerTicket.status === 'in_progress'"
            type="button"
            @click="moveStatus(kanbanDrawerTicket, 'closed')"
            class="cursor-pointer rounded-full bg-[#059669] px-5 py-2 text-[14px] font-medium text-white hover:bg-emerald-700"
          >
            标记闭环 ✓
          </button>
        </div>
      </div>
    </transition>

    <!-- 弹窗 1：人工确认 / 驳回审核弹窗 -->
    <transition name="backdrop-fade">
      <div
        v-if="reviewModalTicket"
        @click.self="closeReviewModal"
        class="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/30 p-4 backdrop-blur-xs"
      >
        <div class="liquid-glass w-full max-w-lg rounded-[24px] p-6 space-y-5">
          <div class="flex items-start justify-between gap-3">
            <div>
              <h3 class="text-[18px] font-semibold text-slate-950">
                {{ alsoCloseAfterReview ? '确认整改方案并闭环' : '人工复核与审计意见' }}
              </h3>
              <p class="mt-1 font-mono text-[13px] text-slate-500">
                {{ cleanSkuTitle(reviewModalTicket.sku_title) }} · {{ reviewModalTicket.sku_id }} ·
                {{ shortTicketCode(reviewModalTicket.ticket_id) }}
              </p>
            </div>
            <button
              type="button"
              @click="closeReviewModal"
              class="flex h-8 w-8 cursor-pointer items-center justify-center rounded-full bg-slate-900/[0.06] text-slate-600 hover:text-slate-950"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <div class="rounded-2xl bg-white/90 p-4 text-[14px] leading-relaxed text-slate-700 ring-1 ring-slate-900/[0.07]">
            <div class="mb-1 text-[12.5px] font-semibold text-slate-500">待复核执行方案</div>
            {{ reviewModalTicket.recommended_action }}
          </div>

          <form @submit.prevent="submitReview" class="space-y-4 text-[14px]">
            <div class="grid grid-cols-2 gap-3">
              <button
                type="button"
                @click="reviewDecision = 'confirmed'"
                class="flex cursor-pointer items-center justify-center gap-2 rounded-2xl border px-4 py-2.5 text-[14px] font-medium transition"
                :class="
                  reviewDecision === 'confirmed'
                    ? 'border-[#059669] bg-emerald-500/[0.12] text-[#047857]'
                    : 'border-slate-900/[0.09] bg-white/80 text-slate-600 hover:bg-white'
                "
              >
                <UserCheck class="h-4 w-4" /> 确认执行方案
              </button>
              <button
                type="button"
                @click="reviewDecision = 'rejected'"
                class="flex cursor-pointer items-center justify-center gap-2 rounded-2xl border px-4 py-2.5 text-[14px] font-medium transition"
                :class="
                  reviewDecision === 'rejected'
                    ? 'border-[#E5484D] bg-[#E5484D]/[0.12] text-[#C8282E]'
                    : 'border-slate-900/[0.09] bg-white/80 text-slate-600 hover:bg-white'
                "
              >
                <ShieldX class="h-4 w-4" /> 驳回该方案
              </button>
            </div>

            <div class="space-y-2">
              <span class="text-[13px] font-medium text-slate-600">一键填入常用复核理由：</span>
              <div class="flex flex-wrap gap-1.5">
                <button
                  v-for="preset in quickReviewNotes[reviewDecision]"
                  :key="preset"
                  type="button"
                  @click="reviewNote = preset"
                  class="cursor-pointer rounded-full bg-white px-3 py-1.5 text-[12.5px] text-slate-700 ring-1 ring-slate-900/[0.08] transition hover:text-[#0071E3] hover:ring-[#0071E3]/35"
                >
                  {{ preset }}
                </button>
              </div>
            </div>

            <div>
              <label class="mb-1.5 block text-[13.5px] font-medium text-slate-700">
                复核备注（自动留存至团队审计记录）
              </label>
              <textarea
                v-model="reviewNote"
                required
                maxlength="512"
                rows="3"
                placeholder="例如：已核对入库批次，同意立即执行抽检并加厚外箱缓冲。"
                class="w-full rounded-xl border border-slate-900/[0.12] bg-white px-3.5 py-2.5 text-[14px] leading-relaxed outline-none focus:border-[#0071E3] focus:ring-3 focus:ring-[#0071E3]/15"
              ></textarea>
            </div>

            <div v-if="reviewError" class="text-[13px] font-medium text-[#C8282E]">
              {{ reviewError }}
            </div>

            <div class="flex flex-wrap items-center justify-between gap-2 pt-1">
              <button
                v-if="alsoCloseAfterReview"
                type="button"
                @click="forceCloseWithoutReview(reviewModalTicket)"
                class="cursor-pointer text-[13px] text-slate-500 underline underline-offset-2 hover:text-slate-800"
              >
                跳过复核直接闭环
              </button>
              <div class="ml-auto flex gap-2.5">
                <button
                  type="button"
                  @click="closeReviewModal"
                  class="cursor-pointer rounded-full bg-white px-4 py-2 text-[13.5px] font-medium text-slate-600 ring-1 ring-slate-900/[0.1] hover:bg-slate-50"
                >
                  取消
                </button>
                <button
                  type="submit"
                  :disabled="submitting"
                  class="cursor-pointer rounded-full px-5 py-2 text-[13.5px] font-medium text-white shadow-xs transition disabled:opacity-50"
                  :class="
                    reviewDecision === 'rejected'
                      ? 'bg-[#E5484D] hover:bg-rose-600'
                      : 'bg-[#059669] hover:bg-emerald-700'
                  "
                >
                  {{
                    submitting
                      ? '提交中...'
                      : reviewDecision === 'rejected'
                        ? '确认驳回'
                        : alsoCloseAfterReview
                          ? '确认并标记闭环'
                          : '确认通过'
                  }}
                </button>
              </div>
            </div>
          </form>
        </div>
      </div>
    </transition>

    <!-- 弹窗 2：改写整改方案与改派弹窗 -->
    <transition name="backdrop-fade">
      <div
        v-if="editModalTicket"
        @click.self="closeEditModal"
        class="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/30 p-4 backdrop-blur-xs"
      >
        <div class="liquid-glass w-full max-w-lg rounded-[24px] p-6 space-y-5">
          <div class="flex items-start justify-between">
            <div>
              <h3 class="text-[18px] font-semibold text-slate-950">改写整改方案与改派</h3>
              <p class="mt-1 font-mono text-[13px] text-slate-500">
                {{ cleanSkuTitle(editModalTicket.sku_title) }} · {{ editModalTicket.sku_id }}
              </p>
            </div>
            <button
              type="button"
              @click="closeEditModal"
              class="flex h-8 w-8 cursor-pointer items-center justify-center rounded-full bg-slate-900/[0.06] text-slate-600 hover:text-slate-950"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <div
            v-if="editModalTicket.agent_suggestion"
            class="rounded-2xl border border-[#0071E3]/20 bg-[#0071E3]/[0.05] p-3.5 text-[13.5px] leading-relaxed text-slate-700"
          >
            <div class="mb-1 inline-flex items-center gap-1 font-semibold text-[#0071E3]">
              <Sparkles class="h-3.5 w-3.5" /> AI 原始建议（只读保留，不会被覆盖）
            </div>
            <div>{{ editModalTicket.agent_suggestion }}</div>
          </div>

          <form @submit.prevent="submitEdit" class="space-y-4 text-[14px]">
            <div class="grid grid-cols-2 gap-3.5">
              <div>
                <label class="mb-1.5 block text-[13.5px] font-medium text-slate-700">优先级</label>
                <select
                  v-model="editForm.priority"
                  class="w-full rounded-xl border border-slate-900/[0.12] bg-white px-3.5 py-2.5 text-[14px] outline-none focus:border-[#0071E3]"
                >
                  <option value="high">高危</option>
                  <option value="medium">中危</option>
                  <option value="low">低危</option>
                </select>
              </div>
              <div>
                <label class="mb-1.5 block text-[13.5px] font-medium text-slate-700">责任团队</label>
                <select
                  v-model="editForm.owner_role"
                  class="w-full rounded-xl border border-slate-900/[0.12] bg-white px-3.5 py-2.5 text-[14px] outline-none focus:border-[#0071E3]"
                >
                  <option value="supply_chain">供应链团队</option>
                  <option value="operations">跨境运营</option>
                  <option value="quality_assurance">品控质检</option>
                  <option value="customer_support">客服售后</option>
                </select>
              </div>
            </div>

            <div>
              <label class="mb-1.5 block text-[13.5px] font-medium text-slate-700">
                修订后的整改执行方案
              </label>
              <textarea
                v-model="editForm.recommended_action"
                required
                rows="4"
                placeholder="输入运营修订后的具体落地措施"
                class="w-full rounded-xl border border-slate-900/[0.12] bg-white px-3.5 py-2.5 text-[14px] leading-relaxed outline-none focus:border-[#0071E3] focus:ring-3 focus:ring-[#0071E3]/15"
              ></textarea>
            </div>

            <div v-if="editError" class="text-[13px] font-medium text-[#C8282E]">
              {{ editError }}
            </div>

            <div class="flex justify-end gap-2.5 pt-1">
              <button
                type="button"
                @click="closeEditModal"
                class="cursor-pointer rounded-full bg-white px-4 py-2 text-[13.5px] font-medium text-slate-600 ring-1 ring-slate-900/[0.1] hover:bg-slate-50"
              >
                取消
              </button>
              <button
                type="submit"
                :disabled="submitting"
                class="apple-primary-btn cursor-pointer rounded-full px-5 py-2 text-[13.5px] font-medium disabled:opacity-50"
              >
                {{ submitting ? '保存中...' : '保存修改' }}
              </button>
            </div>
          </form>
        </div>
      </div>
    </transition>

    <!-- 弹窗 3：新建工单弹窗 -->
    <transition name="backdrop-fade">
      <div
        v-if="showCreateModal"
        @click.self="showCreateModal = false"
        class="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/30 p-4 backdrop-blur-xs"
      >
        <div class="liquid-glass w-full max-w-lg rounded-[24px] p-6 space-y-5">
          <div class="flex items-center justify-between">
            <h3 class="text-[18px] font-semibold text-slate-950">新建整改工单</h3>
            <button
              type="button"
              @click="showCreateModal = false"
              class="flex h-8 w-8 cursor-pointer items-center justify-center rounded-full bg-slate-900/[0.06] text-slate-600 hover:text-slate-950"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <form @submit.prevent="submitCreate" class="space-y-4 text-[14px]">
            <div class="grid grid-cols-2 gap-3.5">
              <div>
                <label class="mb-1.5 block text-[13.5px] font-medium text-slate-700">商品 SKU</label>
                <input
                  v-model="form.sku_id"
                  required
                  placeholder="例如 SIM-002"
                  class="w-full rounded-xl border border-slate-900/[0.12] bg-white px-3.5 py-2.5 text-[14px] outline-none focus:border-[#0071E3] focus:ring-3 focus:ring-[#0071E3]/15"
                />
              </div>
              <div>
                <label class="mb-1.5 block text-[13.5px] font-medium text-slate-700">优先级</label>
                <select
                  v-model="form.priority"
                  class="w-full rounded-xl border border-slate-900/[0.12] bg-white px-3.5 py-2.5 text-[14px] outline-none focus:border-[#0071E3]"
                >
                  <option value="high">高危</option>
                  <option value="medium">中危</option>
                  <option value="low">低危</option>
                </select>
              </div>
            </div>

            <div>
              <label class="mb-1.5 block text-[13.5px] font-medium text-slate-700">责任团队</label>
              <select
                v-model="form.owner_role"
                class="w-full rounded-xl border border-slate-900/[0.12] bg-white px-3.5 py-2.5 text-[14px] outline-none focus:border-[#0071E3]"
              >
                <option value="supply_chain">供应链团队</option>
                <option value="operations">跨境运营</option>
                <option value="quality_assurance">品控质检</option>
                <option value="customer_support">客服售后</option>
              </select>
            </div>

            <div>
              <label class="mb-1.5 block text-[13.5px] font-medium text-slate-700">问题描述</label>
              <textarea
                v-model="form.issue_description"
                required
                rows="3"
                placeholder="例如：SIM-002 近期集中出现运输外箱压损差评，需核查包装批次"
                class="w-full rounded-xl border border-slate-900/[0.12] bg-white px-3.5 py-2.5 text-[14px] leading-relaxed outline-none focus:border-[#0071E3] focus:ring-3 focus:ring-[#0071E3]/15"
              ></textarea>
            </div>

            <div>
              <label class="mb-1.5 block text-[13.5px] font-medium text-slate-700">整改执行方案</label>
              <textarea
                v-model="form.recommended_action"
                required
                rows="3"
                placeholder="例如：48 小时内抽检海外仓在库外箱，并升级双层加厚气泡膜"
                class="w-full rounded-xl border border-slate-900/[0.12] bg-white px-3.5 py-2.5 text-[14px] leading-relaxed outline-none focus:border-[#0071E3] focus:ring-3 focus:ring-[#0071E3]/15"
              ></textarea>
            </div>

            <div class="flex justify-end gap-2.5 pt-1">
              <button
                type="button"
                @click="showCreateModal = false"
                class="cursor-pointer rounded-full bg-white px-4 py-2 text-[13.5px] font-medium text-slate-600 ring-1 ring-slate-900/[0.1] hover:bg-slate-50"
              >
                取消
              </button>
              <button
                type="submit"
                :disabled="submitting"
                class="apple-primary-btn cursor-pointer rounded-full px-5 py-2 text-[13.5px] font-medium disabled:opacity-50"
              >
                {{ submitting ? '提交中...' : '创建工单' }}
              </button>
            </div>
          </form>
        </div>
      </div>
    </transition>
  </div>
</template>
