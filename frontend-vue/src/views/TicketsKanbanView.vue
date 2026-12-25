<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ChevronsDownUp,
  ChevronsUpDown,
  Clock,
  Pencil,
  Plus,
  ShieldCheck,
  ShieldX,
  Sparkles,
  User,
  UserCheck,
  X,
} from 'lucide-vue-next'
import { api } from '@/api/client'
import { useCopilotStore } from '@/stores/copilot'
import { cleanSkuTitle, shortTime } from '@/utils/format'
import type { TicketCreateRequest, TicketItem } from '@/types/api'

const copilot = useCopilotStore()
const tickets = ref<TicketItem[]>([])
const loading = ref(false)
const errorMsg = ref('')
const submitting = ref(false)
const expandedMap = ref<Record<string, boolean>>({})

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

const quickReviewNotes = {
  confirmed: [
    '已核实差评证据与批次信息，同意立即抽检外箱并加厚缓冲',
    '已复核库存与预测数据，批准按建议量发起加急补货',
    '方案可执行，已同步责任团队跟进落实',
  ],
  rejected: [
    '核实为恶意差评攻击，无需抽检外箱',
    '该批次已在库完成整改，驳回重复派单',
    '方案需结合最新竞品促销节奏调整后再议',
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

const columns = computed(() => [
  {
    key: 'pending' as const,
    title: '待处理',
    dotCls: 'bg-[#E5484D]',
    items: tickets.value.filter((t) => t.status === 'pending'),
  },
  {
    key: 'in_progress' as const,
    title: '处理中',
    dotCls: 'bg-[#D97706]',
    items: tickets.value.filter((t) => t.status === 'in_progress'),
  },
  {
    key: 'closed' as const,
    title: '已闭环',
    dotCls: 'bg-[#10B981]',
    items: tickets.value.filter((t) => t.status === 'closed'),
  },
])

const allExpanded = computed(
  () => tickets.value.length > 0 && tickets.value.every((t) => Boolean(expandedMap.value[t.ticket_id])),
)

function isExpanded(ticketId: string): boolean {
  return Boolean(expandedMap.value[ticketId])
}

function toggleCard(ticketId: string) {
  expandedMap.value[ticketId] = !expandedMap.value[ticketId]
}

function toggleAll() {
  const next = !allExpanded.value
  const map: Record<string, boolean> = {}
  for (const t of tickets.value) {
    map[t.ticket_id] = next
  }
  expandedMap.value = map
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
      cls: 'bg-slate-900/[0.06] text-slate-600',
      isAi: false,
    }
  }
  return {
    label: t.agent_suggestion ? '演示种子 · AI' : '演示种子',
    cls: 'bg-slate-900/[0.05] text-slate-500',
    isAi: Boolean(t.agent_suggestion),
  }
}

async function loadTickets() {
  loading.value = true
  errorMsg.value = ''
  try {
    tickets.value = await api.getTickets()
  } catch (e: unknown) {
    errorMsg.value = e instanceof Error ? e.message : '加载整改工单失败，请检查后端服务。'
  } finally {
    loading.value = false
  }
}

async function moveStatus(ticket: TicketItem, nextStatus: 'pending' | 'in_progress' | 'closed') {
  errorMsg.value = ''
  try {
    await api.updateTicket(ticket.ticket_id, { status: nextStatus })
    await loadTickets()
    copilot.bumpDataVersion()
  } catch (e: unknown) {
    errorMsg.value = e instanceof Error ? e.message : '更新工单状态失败。'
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
}

async function submitReview() {
  if (!reviewModalTicket.value) return
  const note = reviewNote.value.trim()
  if (!note) {
    reviewError.value = '请填写具体人工复核理由，便于后续审计追责。'
    return
  }
  submitting.value = true
  reviewError.value = ''
  try {
    await api.updateTicket(reviewModalTicket.value.ticket_id, {
      human_confirmation_status: reviewDecision.value,
      confirmation_note: note,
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
    await api.createTicket(form.value)
    showCreateModal.value = false
    form.value.issue_description = ''
    form.value.recommended_action = ''
    await loadTickets()
    copilot.bumpDataVersion()
  } catch (e: unknown) {
    errorMsg.value = e instanceof Error ? e.message : '新建工单失败，请检查 SKU 是否存在。'
  } finally {
    submitting.value = false
  }
}

onMounted(loadTickets)
watch(() => copilot.dataVersion, loadTickets)
</script>

<template>
  <div class="space-y-7">
    <header class="flex flex-wrap items-center justify-between gap-4">
      <div class="space-y-1">
        <div class="flex items-baseline gap-3.5">
          <h1 class="page-heading">整改工单</h1>
          <span class="text-[14px] text-slate-400 tabular-nums">{{ tickets.length }}</span>
        </div>
        <p class="text-[13px] text-slate-500">
          支持 Human-in-the-Loop 人工复核确认、填写理由驳回与直接改写 AI 建议方案（保留 AI 原始建议只读溯源）
        </p>
      </div>

      <div class="flex items-center gap-3">
        <button
          v-if="tickets.length > 0"
          type="button"
          @click="toggleAll"
          class="inline-flex h-10 cursor-pointer items-center gap-1.5 rounded-full bg-white/90 px-4 text-[13px] font-medium text-slate-600 ring-1 ring-slate-900/[0.07] transition hover:bg-white hover:text-slate-950"
        >
          <ChevronsDownUp v-if="allExpanded" class="h-4 w-4" />
          <ChevronsUpDown v-else class="h-4 w-4" />
          <span>{{ allExpanded ? '全部收起' : '全部展开' }}</span>
        </button>

        <button
          type="button"
          @click="showCreateModal = true"
          class="apple-primary-btn inline-flex h-10 cursor-pointer items-center gap-1.5 rounded-full px-5 text-[14px] font-medium"
        >
          <Plus class="h-4 w-4" />
          <span>新建工单</span>
        </button>
      </div>
    </header>

    <!-- 异常提示条 -->
    <div
      v-if="errorMsg"
      class="surface-card flex items-center justify-between gap-3 border-[#E5484D]/25 bg-rose-50/75 px-5 py-3.5 text-[13.5px] text-rose-700"
    >
      <div class="flex items-center gap-2">
        <AlertTriangle class="h-4 w-4 shrink-0" />
        <span>{{ errorMsg }}</span>
      </div>
      <button
        type="button"
        @click="errorMsg = ''"
        class="cursor-pointer text-[12px] font-medium underline"
      >
        关闭
      </button>
    </div>

    <!-- 三列极简折叠看板 -->
    <div class="grid grid-cols-1 items-start gap-6 lg:grid-cols-3">
      <div
        v-for="col in columns"
        :key="col.key"
        class="rounded-[24px] border border-slate-900/[0.05] bg-slate-900/[0.025] p-5 space-y-3.5 min-h-[520px]"
      >
        <div class="flex items-center justify-between px-1">
          <div class="flex items-center gap-2.5">
            <span class="h-2 w-2 rounded-full" :class="col.dotCls"></span>
            <h2 class="text-[15px] font-medium text-slate-900">{{ col.title }}</h2>
          </div>
          <span class="text-[13px] font-medium text-slate-400 tabular-nums">
            {{ col.items.length }}
          </span>
        </div>

        <div class="space-y-3">
          <article
            v-for="t in col.items"
            :key="t.ticket_id"
            class="surface-card overflow-hidden transition-all"
          >
            <!-- 默认折叠摘要头部 -->
            <div
              @click="toggleCard(t.ticket_id)"
              class="cursor-pointer p-4 transition hover:bg-slate-50/60"
            >
              <div class="flex items-center justify-between gap-2">
                <div class="flex flex-wrap items-center gap-1.5 min-w-0">
                  <span
                    class="h-2 w-2 shrink-0 rounded-full"
                    :class="
                      t.priority === 'high'
                        ? 'bg-[#E5484D]'
                        : t.priority === 'medium'
                          ? 'bg-[#D97706]'
                          : 'bg-slate-300'
                    "
                    :title="t.priority === 'high' ? '高优先级' : t.priority === 'medium' ? '中优先级' : '低优先级'"
                  ></span>
                  <span class="font-mono text-[12.5px] font-medium text-slate-900 tabular-nums">
                    {{ t.ticket_id }}
                  </span>
                  <span
                    class="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium"
                    :class="sourceBadgeMeta(t).cls"
                  >
                    <Sparkles v-if="sourceBadgeMeta(t).isAi" class="h-3 w-3" />
                    <User v-else class="h-3 w-3" />
                    {{ sourceBadgeMeta(t).label }}
                  </span>
                </div>

                <div class="flex items-center gap-1.5 shrink-0">
                  <button
                    v-if="!isExpanded(t.ticket_id) && t.status === 'pending'"
                    type="button"
                    @click.stop="moveStatus(t, 'in_progress')"
                    class="cursor-pointer rounded-full bg-[#0071E3]/[0.09] px-2.5 py-0.5 text-[12px] font-medium text-[#0071E3] transition hover:bg-[#0071E3] hover:text-white"
                  >
                    处理
                  </button>
                  <button
                    v-else-if="!isExpanded(t.ticket_id) && t.status === 'in_progress'"
                    type="button"
                    @click.stop="moveStatus(t, 'closed')"
                    class="cursor-pointer rounded-full bg-emerald-500/[0.1] px-2.5 py-0.5 text-[12px] font-medium text-[#059669] transition hover:bg-[#10B981] hover:text-white"
                  >
                    闭环
                  </button>
                  <ChevronUp v-if="isExpanded(t.ticket_id)" class="h-4 w-4 text-slate-400" />
                  <ChevronDown v-else class="h-4 w-4 text-slate-400" />
                </div>
              </div>

              <div class="mt-2.5 flex items-baseline justify-between gap-2">
                <div class="flex items-baseline gap-2 min-w-0">
                  <span class="text-[14px] font-medium text-slate-900 truncate">
                    {{ cleanSkuTitle(t.sku_title) }}
                  </span>
                  <span class="font-mono text-[12px] text-slate-400 shrink-0 tabular-nums">
                    {{ t.sku_id }}
                  </span>
                </div>
                <span
                  class="shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium"
                  :class="
                    t.human_confirmation_status === 'confirmed'
                      ? 'bg-emerald-500/[0.1] text-[#059669]'
                      : t.human_confirmation_status === 'rejected'
                        ? 'bg-[#E5484D]/[0.1] text-[#E5484D]'
                        : 'bg-slate-100 text-slate-500'
                  "
                >
                  {{ t.human_confirmation_status_zh }}
                </span>
              </div>

              <p
                v-if="!isExpanded(t.ticket_id)"
                class="mt-1.5 text-[13px] text-slate-500 line-clamp-1"
              >
                {{ t.issue_description }}
              </p>
            </div>

            <!-- 展开后的完整详情与 HITL 操作区 -->
            <transition name="expand-fade">
              <div
                v-if="isExpanded(t.ticket_id)"
                class="border-t border-slate-100 px-4 pb-4 pt-3.5 space-y-3.5"
              >
                <p class="text-[13.5px] leading-relaxed text-slate-700">
                  {{ t.issue_description }}
                </p>

                <!-- 当前执行整改方案（支持编辑改写） -->
                <div class="rounded-2xl bg-[#F5F6F8] p-3.5 space-y-1.5">
                  <div class="flex items-center justify-between text-[11.5px] text-slate-400">
                    <span class="font-medium text-slate-500">当前整改方案</span>
                    <button
                      type="button"
                      @click="openEditModal(t)"
                      class="inline-flex cursor-pointer items-center gap-1 text-[#0071E3] hover:underline"
                    >
                      <Pencil class="h-3 w-3" /> 改写方案 / 改派
                    </button>
                  </div>
                  <div class="text-[13px] leading-relaxed text-slate-700">
                    {{ t.recommended_action }}
                  </div>
                </div>

                <!-- AI 原始建议只读对比区块（仅 agent_action 或含 agent_suggestion 时显示） -->
                <div
                  v-if="t.agent_suggestion"
                  class="rounded-2xl border border-[#0071E3]/15 bg-[#0071E3]/[0.04] p-3.5 space-y-1.5"
                >
                  <div class="flex flex-wrap items-center justify-between gap-2 text-[11.5px]">
                    <span class="inline-flex items-center gap-1 font-medium text-[#0071E3]">
                      <Sparkles class="h-3 w-3" /> AI 原始建议（只读溯源）
                    </span>
                    <span
                      v-if="t.agent_model_version"
                      class="font-mono text-[11px] text-slate-400"
                    >
                      {{ t.agent_model_version }}
                    </span>
                  </div>
                  <div class="text-[12.5px] leading-relaxed text-slate-600">
                    {{ t.agent_suggestion }}
                  </div>
                </div>

                <!-- 人工复核审计记录 -->
                <div
                  v-if="t.confirmation_note || t.human_confirmed_at"
                  class="rounded-2xl border px-3.5 py-2.5 text-[12.5px] space-y-1"
                  :class="
                    t.human_confirmation_status === 'rejected'
                      ? 'border-[#E5484D]/20 bg-rose-50/60 text-rose-800'
                      : 'border-emerald-200/80 bg-emerald-50/55 text-emerald-900'
                  "
                >
                  <div class="flex items-center justify-between gap-2 text-[11.5px] opacity-80">
                    <span class="font-medium">人工复核意见（{{ t.human_confirmation_status_zh }}）</span>
                    <span v-if="t.human_confirmed_at" class="inline-flex items-center gap-1 tabular-nums">
                      <Clock class="h-3 w-3" /> {{ shortTime(t.human_confirmed_at) }}
                    </span>
                  </div>
                  <div v-if="t.confirmation_note" class="leading-relaxed">
                    {{ t.confirmation_note }}
                  </div>
                </div>

                <!-- 责任角色与优先级元数据 -->
                <div class="flex flex-wrap items-center justify-between gap-2 text-[12.5px] text-slate-500">
                  <div class="flex items-center gap-2">
                    <span class="rounded-md bg-slate-100 px-2 py-0.5 text-slate-700">
                      {{ t.owner_role_zh }}
                    </span>
                    <span
                      class="rounded-md px-2 py-0.5 text-[11.5px] font-medium"
                      :class="
                        t.priority === 'high'
                          ? 'bg-[#E5484D]/[0.1] text-[#E5484D]'
                          : t.priority === 'medium'
                            ? 'bg-[#D97706]/[0.12] text-[#B45309]'
                            : 'bg-slate-100 text-slate-500'
                      "
                    >
                      {{ t.priority === 'high' ? '高危' : t.priority === 'medium' ? '中危' : '低危' }}
                    </span>
                  </div>
                  <span class="text-[11.5px] text-slate-400 tabular-nums">
                    更新 {{ shortTime(t.updated_at) }}
                  </span>
                </div>

                <!-- 操作栏：人工确认 / 驳回 / 改写 / 流程推进 -->
                <div class="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-3">
                  <template v-if="t.human_confirmation_status === 'unreviewed'">
                    <button
                      type="button"
                      @click="openReviewModal(t, 'confirmed')"
                      class="inline-flex cursor-pointer items-center gap-1 rounded-full bg-emerald-500/[0.1] px-3 py-1.5 text-[12px] font-medium text-[#059669] transition hover:bg-[#10B981] hover:text-white"
                    >
                      <UserCheck class="h-3.5 w-3.5" /> 人工确认
                    </button>
                    <button
                      type="button"
                      @click="openReviewModal(t, 'rejected')"
                      class="inline-flex cursor-pointer items-center gap-1 rounded-full bg-[#E5484D]/[0.09] px-3 py-1.5 text-[12px] font-medium text-[#E5484D] transition hover:bg-[#E5484D] hover:text-white"
                    >
                      <ShieldX class="h-3.5 w-3.5" /> 驳回
                    </button>
                  </template>
                  <button
                    v-else
                    type="button"
                    @click="openReviewModal(t, t.human_confirmation_status)"
                    class="inline-flex cursor-pointer items-center gap-1 rounded-full bg-slate-100 px-3 py-1.5 text-[12px] font-medium text-slate-600 transition hover:bg-slate-200"
                  >
                    <ShieldCheck class="h-3.5 w-3.5" /> 修改复核
                  </button>

                  <button
                    v-if="t.status === 'pending'"
                    type="button"
                    @click="moveStatus(t, 'in_progress')"
                    class="apple-primary-btn ml-auto inline-flex cursor-pointer items-center gap-1 rounded-full px-3.5 py-1.5 text-[12px] font-medium"
                  >
                    开始处理 <ArrowRight class="h-3.5 w-3.5" />
                  </button>

                  <button
                    v-if="t.status === 'in_progress'"
                    type="button"
                    @click="moveStatus(t, 'closed')"
                    class="ml-auto inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-[#10B981] px-3.5 py-1.5 text-[12px] font-medium text-white shadow-xs transition hover:bg-[#059669]"
                  >
                    <CheckCircle2 class="h-3.5 w-3.5" /> 标记闭环
                  </button>
                </div>
              </div>
            </transition>
          </article>

          <div
            v-if="!col.items.length && !loading"
            class="py-12 text-center text-[13px] text-slate-400"
          >
            暂无工单
          </div>
        </div>
      </div>
    </div>

    <!-- 弹窗 1：人工确认 / 驳回审核弹窗（可填具体复核理由） -->
    <transition name="backdrop-fade">
      <div
        v-if="reviewModalTicket"
        @click.self="closeReviewModal"
        class="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/25 p-4 backdrop-blur-xs"
      >
        <div class="liquid-glass w-full max-w-lg rounded-[26px] p-6 space-y-5">
          <div class="flex items-center justify-between">
            <div>
              <h3 class="text-[17px] font-medium text-slate-950">人工复核与审计意见</h3>
              <p class="mt-0.5 font-mono text-[12px] text-slate-500">
                {{ reviewModalTicket.ticket_id }} · {{ reviewModalTicket.sku_id }}
                {{ cleanSkuTitle(reviewModalTicket.sku_title) }}
              </p>
            </div>
            <button
              type="button"
              @click="closeReviewModal"
              class="flex h-8 w-8 cursor-pointer items-center justify-center rounded-full bg-slate-900/[0.06] text-slate-500 hover:text-slate-900"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <div class="rounded-2xl bg-white/80 p-3.5 text-[13px] text-slate-600 ring-1 ring-slate-900/[0.06]">
            <div class="text-[11.5px] font-medium text-slate-400 mb-1">待复核整改方案</div>
            {{ reviewModalTicket.recommended_action }}
          </div>

          <form @submit.prevent="submitReview" class="space-y-4 text-[14px]">
            <!-- 复核结论切换 -->
            <div class="grid grid-cols-2 gap-3">
              <button
                type="button"
                @click="reviewDecision = 'confirmed'"
                class="flex cursor-pointer items-center justify-center gap-2 rounded-2xl border px-4 py-2.5 text-[13.5px] font-medium transition"
                :class="
                  reviewDecision === 'confirmed'
                    ? 'border-[#10B981] bg-emerald-500/[0.12] text-[#059669]'
                    : 'border-slate-900/[0.08] bg-white/75 text-slate-500 hover:bg-white'
                "
              >
                <UserCheck class="h-4 w-4" /> 人工确认执行
              </button>
              <button
                type="button"
                @click="reviewDecision = 'rejected'"
                class="flex cursor-pointer items-center justify-center gap-2 rounded-2xl border px-4 py-2.5 text-[13.5px] font-medium transition"
                :class="
                  reviewDecision === 'rejected'
                    ? 'border-[#E5484D] bg-[#E5484D]/[0.12] text-[#E5484D]'
                    : 'border-slate-900/[0.08] bg-white/75 text-slate-500 hover:bg-white'
                "
              >
                <ShieldX class="h-4 w-4" /> 驳回该方案
              </button>
            </div>

            <!-- 快捷常用意见 -->
            <div class="space-y-1.5">
              <span class="text-[12px] text-slate-500">快捷填入常用理由：</span>
              <div class="flex flex-wrap gap-1.5">
                <button
                  v-for="preset in quickReviewNotes[reviewDecision]"
                  :key="preset"
                  type="button"
                  @click="reviewNote = preset"
                  class="cursor-pointer rounded-full bg-white/85 px-3 py-1 text-[12px] text-slate-600 ring-1 ring-slate-900/[0.07] transition hover:bg-white hover:text-[#0071E3]"
                >
                  {{ preset }}
                </button>
              </div>
            </div>

            <!-- 自定义理由输入框 -->
            <div>
              <label class="mb-1.5 block text-[13px] text-slate-600">
                复核意见（将写入审计日志 `confirmation_note`）
              </label>
              <textarea
                v-model="reviewNote"
                required
                maxlength="512"
                rows="3"
                placeholder="例如：核实为恶意差评攻击，无需抽检外箱；或：已核对入库批次，同意立即执行抽检。"
                class="w-full rounded-xl border border-slate-900/[0.1] bg-white/95 px-3.5 py-2.5 text-[13.5px] outline-none focus:border-[#0071E3] focus:ring-3 focus:ring-[#0071E3]/15"
              ></textarea>
            </div>

            <div v-if="reviewError" class="text-[12.5px] text-[#E5484D]">
              {{ reviewError }}
            </div>

            <div class="flex justify-end gap-2.5 pt-1">
              <button
                type="button"
                @click="closeReviewModal"
                class="cursor-pointer rounded-full bg-white/80 px-4 py-2 text-[13px] font-medium text-slate-600 ring-1 ring-slate-900/[0.08] hover:bg-white"
              >
                取消
              </button>
              <button
                type="submit"
                :disabled="submitting"
                class="cursor-pointer rounded-full px-5 py-2 text-[13px] font-medium text-white shadow-xs transition disabled:opacity-50"
                :class="
                  reviewDecision === 'rejected'
                    ? 'bg-[#E5484D] hover:bg-rose-600'
                    : 'bg-[#10B981] hover:bg-[#059669]'
                "
              >
                {{
                  submitting
                    ? '提交中...'
                    : reviewDecision === 'rejected'
                      ? '确认驳回并记录理由'
                      : '确认通过并记录意见'
                }}
              </button>
            </div>
          </form>
        </div>
      </div>
    </transition>

    <!-- 弹窗 2：编辑 / 改写整改方案弹窗 -->
    <transition name="backdrop-fade">
      <div
        v-if="editModalTicket"
        @click.self="closeEditModal"
        class="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/25 p-4 backdrop-blur-xs"
      >
        <div class="liquid-glass w-full max-w-lg rounded-[26px] p-6 space-y-5">
          <div class="flex items-center justify-between">
            <div>
              <h3 class="text-[17px] font-medium text-slate-950">改写整改方案与改派</h3>
              <p class="mt-0.5 font-mono text-[12px] text-slate-500">
                {{ editModalTicket.ticket_id }} · {{ editModalTicket.sku_id }}
              </p>
            </div>
            <button
              type="button"
              @click="closeEditModal"
              class="flex h-8 w-8 cursor-pointer items-center justify-center rounded-full bg-slate-900/[0.06] text-slate-500 hover:text-slate-900"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <div
            v-if="editModalTicket.agent_suggestion"
            class="rounded-2xl border border-[#0071E3]/15 bg-[#0071E3]/[0.05] p-3.5 text-[12.5px] text-slate-600"
          >
            <div class="mb-1 inline-flex items-center gap-1 font-medium text-[#0071E3]">
              <Sparkles class="h-3.5 w-3.5" /> AI 原始建议（只读保留，不会被覆盖）
            </div>
            <div>{{ editModalTicket.agent_suggestion }}</div>
          </div>

          <form @submit.prevent="submitEdit" class="space-y-4 text-[14px]">
            <div class="grid grid-cols-2 gap-3.5">
              <div>
                <label class="mb-1.5 block text-[13px] text-slate-500">优先级</label>
                <select
                  v-model="editForm.priority"
                  class="w-full rounded-xl border border-slate-900/[0.1] bg-white/95 px-3.5 py-2.5 outline-none focus:border-[#0071E3]"
                >
                  <option value="high">高危</option>
                  <option value="medium">中危</option>
                  <option value="low">低危</option>
                </select>
              </div>
              <div>
                <label class="mb-1.5 block text-[13px] text-slate-500">责任团队</label>
                <select
                  v-model="editForm.owner_role"
                  class="w-full rounded-xl border border-slate-900/[0.1] bg-white/95 px-3.5 py-2.5 outline-none focus:border-[#0071E3]"
                >
                  <option value="supply_chain">供应链团队</option>
                  <option value="operations">跨境运营</option>
                  <option value="quality_assurance">品控质检</option>
                  <option value="customer_support">客服售后</option>
                </select>
              </div>
            </div>

            <div>
              <label class="mb-1.5 block text-[13px] text-slate-500">
                整改执行方案（直接改写 `recommended_action`）
              </label>
              <textarea
                v-model="editForm.recommended_action"
                required
                rows="4"
                placeholder="输入运营修订后的具体整改措施"
                class="w-full rounded-xl border border-slate-900/[0.1] bg-white/95 px-3.5 py-2.5 text-[13.5px] outline-none focus:border-[#0071E3] focus:ring-3 focus:ring-[#0071E3]/15"
              ></textarea>
            </div>

            <div v-if="editError" class="text-[12.5px] text-[#E5484D]">
              {{ editError }}
            </div>

            <div class="flex justify-end gap-2.5 pt-1">
              <button
                type="button"
                @click="closeEditModal"
                class="cursor-pointer rounded-full bg-white/80 px-4 py-2 text-[13px] font-medium text-slate-600 ring-1 ring-slate-900/[0.08] hover:bg-white"
              >
                取消
              </button>
              <button
                type="submit"
                :disabled="submitting"
                class="apple-primary-btn cursor-pointer rounded-full px-5 py-2 text-[13px] font-medium disabled:opacity-50"
              >
                {{ submitting ? '保存中...' : '保存修改' }}
              </button>
            </div>
          </form>
        </div>
      </div>
    </transition>

    <!-- 弹窗 3：液态玻璃新建工单弹窗 -->
    <transition name="backdrop-fade">
      <div
        v-if="showCreateModal"
        @click.self="showCreateModal = false"
        class="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/25 p-4 backdrop-blur-xs"
      >
        <div class="liquid-glass w-full max-w-md rounded-[26px] p-6 space-y-5">
          <div class="flex items-center justify-between">
            <h3 class="text-[17px] font-medium text-slate-950">新建整改工单</h3>
            <button
              type="button"
              @click="showCreateModal = false"
              class="flex h-8 w-8 cursor-pointer items-center justify-center rounded-full bg-slate-900/[0.06] text-slate-500 hover:text-slate-900"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <form @submit.prevent="submitCreate" class="space-y-4 text-[14px]">
            <div class="grid grid-cols-2 gap-3.5">
              <div>
                <label class="mb-1.5 block text-[13px] text-slate-500">商品编号</label>
                <input
                  v-model="form.sku_id"
                  required
                  placeholder="SIM-002"
                  class="w-full rounded-xl border border-slate-900/[0.1] bg-white/90 px-3.5 py-2.5 outline-none focus:border-[#0071E3] focus:ring-3 focus:ring-[#0071E3]/15"
                />
              </div>
              <div>
                <label class="mb-1.5 block text-[13px] text-slate-500">优先级</label>
                <select
                  v-model="form.priority"
                  class="w-full rounded-xl border border-slate-900/[0.1] bg-white/90 px-3.5 py-2.5 outline-none focus:border-[#0071E3]"
                >
                  <option value="high">高危</option>
                  <option value="medium">中危</option>
                  <option value="low">低危</option>
                </select>
              </div>
            </div>

            <div>
              <label class="mb-1.5 block text-[13px] text-slate-500">责任团队</label>
              <select
                v-model="form.owner_role"
                class="w-full rounded-xl border border-slate-900/[0.1] bg-white/90 px-3.5 py-2.5 outline-none focus:border-[#0071E3]"
              >
                <option value="supply_chain">供应链团队</option>
                <option value="operations">跨境运营</option>
                <option value="quality_assurance">品控质检</option>
                <option value="customer_support">客服售后</option>
              </select>
            </div>

            <div>
              <label class="mb-1.5 block text-[13px] text-slate-500">问题描述</label>
              <textarea
                v-model="form.issue_description"
                required
                rows="2"
                placeholder="简述异常现象与影响范围"
                class="w-full rounded-xl border border-slate-900/[0.1] bg-white/90 px-3.5 py-2.5 outline-none focus:border-[#0071E3] focus:ring-3 focus:ring-[#0071E3]/15"
              ></textarea>
            </div>

            <div>
              <label class="mb-1.5 block text-[13px] text-slate-500">整改动作</label>
              <textarea
                v-model="form.recommended_action"
                required
                rows="3"
                placeholder="明确的止损、质检或补货执行方案"
                class="w-full rounded-xl border border-slate-900/[0.1] bg-white/90 px-3.5 py-2.5 outline-none focus:border-[#0071E3] focus:ring-3 focus:ring-[#0071E3]/15"
              ></textarea>
            </div>

            <div class="flex justify-end gap-2.5 pt-2">
              <button
                type="button"
                @click="showCreateModal = false"
                class="cursor-pointer rounded-full bg-white/80 px-4 py-2 text-[13px] font-medium text-slate-600 ring-1 ring-slate-900/[0.08] hover:bg-white"
              >
                取消
              </button>
              <button
                type="submit"
                :disabled="submitting"
                class="apple-primary-btn cursor-pointer rounded-full px-5 py-2 text-[13px] font-medium disabled:opacity-50"
              >
                {{ submitting ? '创建中...' : '创建工单' }}
              </button>
            </div>
          </form>
        </div>
      </div>
    </transition>
  </div>
</template>
