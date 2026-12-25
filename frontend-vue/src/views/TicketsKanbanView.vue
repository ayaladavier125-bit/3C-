<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ChevronsDownUp,
  ChevronsUpDown,
  Plus,
  Sparkles,
  UserCheck,
  X,
} from 'lucide-vue-next'
import { api } from '@/api/client'
import { useCopilotStore } from '@/stores/copilot'
import { cleanSkuTitle } from '@/utils/format'
import type { TicketCreateRequest, TicketItem } from '@/types/api'

const copilot = useCopilotStore()
const tickets = ref<TicketItem[]>([])
const loading = ref(false)
const showCreateModal = ref(false)
const submitting = ref(false)
const expandedMap = ref<Record<string, boolean>>({})

const form = ref<TicketCreateRequest>({
  sku_id: 'SIM-002',
  issue_description: '',
  recommended_action: '',
  priority: 'high',
  owner_role: 'supply_chain',
  data_source: 'manual_action',
})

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

async function loadTickets() {
  loading.value = true
  try {
    tickets.value = await api.getTickets()
  } finally {
    loading.value = false
  }
}

async function moveStatus(ticket: TicketItem, nextStatus: 'pending' | 'in_progress' | 'closed') {
  await api.updateTicket(ticket.ticket_id, { status: nextStatus })
  await loadTickets()
  copilot.bumpDataVersion()
}

async function confirmTicket(ticket: TicketItem, decision: 'confirmed' | 'rejected') {
  await api.updateTicket(ticket.ticket_id, {
    human_confirmation_status: decision,
    confirmation_note:
      decision === 'confirmed' ? '运营已人工复核确认执行' : '运营复核驳回，待调整方案',
  })
  await loadTickets()
}

async function submitCreate() {
  if (!form.value.issue_description.trim() || !form.value.recommended_action.trim()) return
  submitting.value = true
  try {
    await api.createTicket(form.value)
    showCreateModal.value = false
    form.value.issue_description = ''
    form.value.recommended_action = ''
    await loadTickets()
    copilot.bumpDataVersion()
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
      <div class="flex items-baseline gap-3.5">
        <h1 class="page-heading">整改工单</h1>
        <span class="text-[14px] text-slate-400 tabular-nums">{{ tickets.length }}</span>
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
            <!-- 默认折叠摘要头部：仅保留工单号 + 商品编号/简称 + 单行摘要 + 轻量流转 -->
            <div
              @click="toggleCard(t.ticket_id)"
              class="cursor-pointer p-4 transition hover:bg-slate-50/60"
            >
              <div class="flex items-center justify-between gap-2">
                <div class="flex items-center gap-2 min-w-0">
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
                  <span class="font-mono text-[13px] font-medium text-slate-900 tabular-nums">
                    {{ t.ticket_id }}
                  </span>
                  <Sparkles
                    v-if="t.data_source === 'agent_action' || t.agent_suggestion"
                    class="h-3.5 w-3.5 shrink-0 text-[#0071E3]"
                    title="由 AI 副驾驶建议生成"
                  />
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

              <div class="mt-2.5 flex items-baseline gap-2">
                <span class="text-[14px] font-medium text-slate-900">
                  {{ cleanSkuTitle(t.sku_title) }}
                </span>
                <span class="font-mono text-[12px] text-slate-400 tabular-nums">
                  {{ t.sku_id }}
                </span>
              </div>

              <p
                v-if="!isExpanded(t.ticket_id)"
                class="mt-1.5 text-[13px] text-slate-500 line-clamp-1"
              >
                {{ t.issue_description }}
              </p>
            </div>

            <!-- 展开后的完整详情与操作区 -->
            <transition name="expand-fade">
              <div
                v-if="isExpanded(t.ticket_id)"
                class="border-t border-slate-100 px-4 pb-4 pt-3.5 space-y-3.5"
              >
                <p class="text-[14px] leading-relaxed text-slate-700">
                  {{ t.issue_description }}
                </p>

                <div class="rounded-2xl bg-[#F5F6F8] p-3.5 text-[13px] leading-relaxed text-slate-600">
                  {{ t.recommended_action }}
                </div>

                <div class="flex items-center justify-between text-[12.5px] text-slate-500">
                  <span>{{ t.owner_role_zh }}</span>
                  <span
                    class="rounded-full px-2.5 py-0.5 font-medium"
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

                <div class="flex items-center gap-2 border-t border-slate-100 pt-3">
                  <button
                    v-if="t.human_confirmation_status === 'unreviewed'"
                    type="button"
                    @click="confirmTicket(t, 'confirmed')"
                    class="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-slate-100 px-3.5 py-1.5 text-[12.5px] font-medium text-slate-700 transition hover:bg-slate-200"
                  >
                    <UserCheck class="h-3.5 w-3.5" /> 人工确认
                  </button>

                  <button
                    v-if="t.status === 'pending'"
                    type="button"
                    @click="moveStatus(t, 'in_progress')"
                    class="apple-primary-btn ml-auto inline-flex cursor-pointer items-center gap-1 rounded-full px-4 py-1.5 text-[12.5px] font-medium"
                  >
                    开始处理 <ArrowRight class="h-3.5 w-3.5" />
                  </button>

                  <button
                    v-if="t.status === 'in_progress'"
                    type="button"
                    @click="moveStatus(t, 'closed')"
                    class="ml-auto inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-[#10B981] px-4 py-1.5 text-[12.5px] font-medium text-white shadow-xs transition hover:bg-[#059669]"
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

    <!-- 液态玻璃新建工单弹窗 -->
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
