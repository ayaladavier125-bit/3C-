<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowUp,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Maximize2,
  Minimize2,
  RotateCcw,
  Sparkles,
  Wrench,
  Zap,
} from 'lucide-vue-next'
import { useCopilotStore } from '@/stores/copilot'
import { renderMarkdown } from '@/utils/markdown'

defineProps<{
  fullMode?: boolean
}>()

const router = useRouter()
const store = useCopilotStore()

function jumpToDispatchedTicket(ticketId: string) {
  store.toggleDrawer(false)
  router.push({ path: '/tickets', query: { id: ticketId } })
}
const inputText = ref('')
const scrollBox = ref<HTMLDivElement | null>(null)
const copiedMsgId = ref<string | null>(null)
const expandedSections = ref<Record<string, boolean>>({})
const expandedTools = ref<Record<string, boolean>>({})

const starterPrompts = [
  {
    title: '高危退货风险排查',
    prompt: '退货风险最高的 3 款产品主要差评原因是什么？',
  },
  {
    title: '预测与断货补货核查',
    prompt: '检查 SIM-001 的 14 天销量预测与断货补货建议',
  },
  {
    title: '单品危机与竞品联查',
    prompt: '分析 SIM-002 近期差评率飙升原因与竞品价格',
  },
  {
    title: '2026 竞品促销情报',
    prompt: '查询当前正在促销和低于我方参考价的竞品情况',
  },
]

function toggleSection(key: string, defaultOpen = false) {
  const cur = expandedSections.value[key]
  expandedSections.value[key] = cur === undefined ? !defaultOpen : !cur
}

function isSectionOpen(key: string, defaultOpen = false) {
  const cur = expandedSections.value[key]
  return cur === undefined ? defaultOpen : cur
}

function toggleTools(msgId: string) {
  expandedTools.value[msgId] = !expandedTools.value[msgId]
}

async function handleSend(preset?: string) {
  const text = preset ?? inputText.value
  if (!text.trim()) return
  if (!preset) inputText.value = ''
  await store.sendChat(text)
}

async function copyEmail(msgId: string, emailText: string) {
  try {
    await navigator.clipboard.writeText(emailText)
    copiedMsgId.value = msgId
    setTimeout(() => {
      if (copiedMsgId.value === msgId) copiedMsgId.value = null
    }, 1800)
  } catch {
    // 忽略剪贴板受限
  }
}

watch(
  () => [store.messages.length, store.loading],
  async () => {
    await nextTick()
    if (scrollBox.value) {
      scrollBox.value.scrollTop = scrollBox.value.scrollHeight
    }
  },
)
</script>

<template>
  <div
    class="flex h-full flex-col"
    :class="fullMode ? 'surface-card overflow-hidden' : 'bg-transparent'"
  >
    <!-- 极简清爽顶栏 -->
    <div
      class="flex shrink-0 items-center justify-between border-b border-slate-900/[0.06] px-6 py-4"
      :class="fullMode ? '' : 'pr-14'"
    >
      <div class="flex items-center gap-3">
        <div
          class="flex h-9 w-9 items-center justify-center rounded-[12px] bg-gradient-to-b from-[#0A84FF] to-[#0071E3] text-white shadow-[0_6px_16px_-4px_rgba(0,113,227,0.42)]"
        >
          <Sparkles class="h-4 w-4" />
        </div>
        <div class="flex items-center gap-2">
          <h2 class="text-[15px] font-medium text-slate-950">AI 副驾驶</h2>
          <span class="h-2 w-2 rounded-full bg-[#10B981]" title="在线"></span>
        </div>
      </div>

      <div class="flex items-center gap-1.5">
        <button
          v-if="store.messages.length > 0"
          type="button"
          @click="store.clearConversation()"
          title="清空当前对话"
          class="inline-flex cursor-pointer items-center gap-1 rounded-full px-3 py-1 text-[12px] font-medium text-slate-500 transition hover:bg-slate-900/[0.05] hover:text-slate-900"
        >
          <RotateCcw class="h-3.5 w-3.5" /> 新对话
        </button>

        <button
          v-if="!fullMode"
          type="button"
          @click="store.toggleDrawerWide()"
          :title="store.drawerWide ? '切回标准宽度' : '加宽面板以便阅读宽表格'"
          class="hidden sm:inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-full text-slate-500 transition hover:bg-slate-900/[0.06] hover:text-slate-900"
        >
          <Minimize2 v-if="store.drawerWide" class="h-3.5 w-3.5" />
          <Maximize2 v-else class="h-3.5 w-3.5" />
        </button>
      </div>
    </div>

    <!-- 对话主区域 -->
    <div ref="scrollBox" class="flex-1 overflow-y-auto px-6 py-5 space-y-5">
      <!-- 空状态引导 -->
      <div
        v-if="store.messages.length === 0 && !store.loading"
        class="flex h-full flex-col justify-center py-6 space-y-6"
      >
        <div class="space-y-2 text-center px-4">
          <div
            class="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[#0071E3]/[0.08] text-[#0071E3]"
          >
            <Sparkles class="h-6 w-6" />
          </div>
          <h3 class="text-[16px] font-medium text-slate-950">
            智能经营诊断与派单助手
          </h3>
          <p class="text-[13px] leading-relaxed text-slate-500">
            实时核查库存、预测与差评证据，一键生成安抚邮件与整改工单。
          </p>
        </div>

        <div class="space-y-2.5">
          <button
            v-for="item in starterPrompts"
            :key="item.title"
            type="button"
            @click="handleSend(item.prompt)"
            class="w-full cursor-pointer rounded-2xl border border-slate-900/[0.06] bg-white/85 px-4 py-3.5 text-left transition hover:-translate-y-0.5 hover:border-[#0071E3]/30 hover:bg-white hover:shadow-[0_10px_22px_-10px_rgba(0,113,227,0.18)]"
          >
            <div class="text-[14px] font-medium text-slate-900">{{ item.title }}</div>
            <div class="mt-1 text-[13px] text-slate-500">{{ item.prompt }}</div>
          </button>
        </div>
      </div>

      <!-- 消息列表 -->
      <div v-for="msg in store.messages" :key="msg.id" class="space-y-3.5">
        <!-- 用户气泡 -->
        <div v-if="msg.role === 'user'" class="flex justify-end">
          <div
            class="max-w-[85%] rounded-2xl rounded-tr-md bg-[#0F172A] px-4 py-3 text-[14px] leading-relaxed text-white shadow-[0_6px_16px_-6px_rgba(15,23,42,0.28)] md-prose [&_strong]:!text-white"
            v-html="renderMarkdown(msg.text)"
          ></div>
        </div>

        <!-- AI 响应 -->
        <div v-else class="space-y-3.5">
          <!-- 单行可展开工具核验胶囊 + 引擎运行模式透明标识 -->
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex flex-wrap items-center gap-1.5">
              <button
                v-if="msg.toolsInvoked?.length"
                type="button"
                @click="toggleTools(msg.id)"
                class="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-slate-900/[0.07] bg-white/85 px-3 py-1 text-[12px] font-medium text-slate-600 transition hover:border-[#0071E3]/30 hover:text-[#0071E3]"
              >
                <CheckCircle2 class="h-3.5 w-3.5 text-[#10B981]" />
                <span>已核查 {{ msg.toolsInvoked.length }} 项数据</span>
                <ChevronUp v-if="expandedTools[msg.id]" class="h-3.5 w-3.5 text-slate-400" />
                <ChevronDown v-else class="h-3.5 w-3.5 text-slate-400" />
              </button>

              <span
                v-if="msg.mode"
                :title="`后端响应模式: ${msg.mode}`"
                class="inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium"
                :class="
                  msg.mode === 'llm_tool_grounded'
                    ? 'bg-[#0071E3]/[0.1] text-[#0071E3]'
                    : 'bg-slate-900/[0.05] text-slate-500'
                "
              >
                {{
                  msg.mode === 'llm_tool_grounded'
                    ? 'LLM 多轮工具调用'
                    : '规则工具引擎（降级）'
                }}
              </span>
            </div>
            <span class="text-[12px] text-slate-400 ml-auto tabular-nums">{{ msg.timestamp }}</span>
          </div>

          <div
            v-if="expandedTools[msg.id] && msg.toolsInvoked?.length"
            class="flex flex-wrap gap-1.5 rounded-xl bg-slate-900/[0.03] px-3 py-2"
          >
            <span
              v-for="tool in msg.toolsInvoked"
              :key="tool"
              class="inline-flex items-center gap-1 rounded-md bg-white px-2.5 py-0.5 font-mono text-[12px] text-slate-600 shadow-2xs ring-1 ring-slate-900/[0.06]"
            >
              <Wrench class="h-3 w-3 text-[#0071E3]" /> {{ tool }}
            </span>
          </div>

          <!-- 实证引用数据卡片（去掉英文表名，移入悬停提示） -->
          <div v-if="msg.citations?.length" class="grid grid-cols-2 gap-3">
            <div
              v-for="(cite, idx) in msg.citations"
              :key="idx"
              :title="`数据来源：${cite.source_table}${cite.detail ? ' · ' + cite.detail : ''}`"
              class="rounded-2xl border border-slate-900/[0.06] bg-white/95 p-3.5 shadow-[0_2px_10px_-4px_rgba(15,23,42,0.05)]"
            >
              <div class="text-[12px] text-slate-500">{{ cite.label }}</div>
              <div class="mt-1.5 text-[16px] font-medium tracking-tight text-slate-950 tabular-nums">
                {{ cite.value }}
              </div>
            </div>
          </div>

          <!-- 3 段式折叠诊断卡片 -->
          <div v-if="msg.diagnosis" class="space-y-2.5">
            <div class="overflow-hidden rounded-2xl border border-slate-900/[0.06] bg-white/95">
              <button
                type="button"
                @click="toggleSection(`${msg.id}-root`, true)"
                class="flex w-full cursor-pointer items-center justify-between px-4 py-3.5 text-[14px] font-medium text-slate-900 transition hover:bg-slate-50/70"
              >
                <span>1. 根因定性报告</span>
                <ChevronUp v-if="isSectionOpen(`${msg.id}-root`, true)" class="h-4 w-4 text-slate-400" />
                <ChevronDown v-else class="h-4 w-4 text-slate-400" />
              </button>
              <div
                v-if="isSectionOpen(`${msg.id}-root`, true)"
                class="border-t border-slate-100 px-4 py-3.5 text-[13.5px] text-slate-600 md-prose"
                v-html="renderMarkdown(msg.diagnosis.root_cause_report)"
              ></div>
            </div>

            <div class="overflow-hidden rounded-2xl border border-slate-900/[0.06] bg-white/95">
              <button
                type="button"
                @click="toggleSection(`${msg.id}-mail`, false)"
                class="flex w-full cursor-pointer items-center justify-between px-4 py-3.5 text-[14px] font-medium text-slate-900 transition hover:bg-slate-50/70"
              >
                <span>2. 英文安抚邮件</span>
                <ChevronUp v-if="isSectionOpen(`${msg.id}-mail`, false)" class="h-4 w-4 text-slate-400" />
                <ChevronDown v-else class="h-4 w-4 text-slate-400" />
              </button>
              <div
                v-if="isSectionOpen(`${msg.id}-mail`, false)"
                class="space-y-3 border-t border-slate-100 px-4 py-3.5"
              >
                <pre
                  class="rounded-xl bg-[#F5F6F8] p-3.5 font-sans text-[13px] leading-relaxed text-slate-700 whitespace-pre-wrap"
                >{{ msg.diagnosis.apology_email_en }}</pre>
                <button
                  type="button"
                  @click="copyEmail(msg.id, msg.diagnosis.apology_email_en)"
                  class="inline-flex cursor-pointer items-center gap-1.5 text-[13px] font-medium text-[#0071E3] hover:underline"
                >
                  <Copy class="h-3.5 w-3.5" />
                  {{ copiedMsgId === msg.id ? '已复制' : '复制邮件模板' }}
                </button>
              </div>
            </div>

            <div class="overflow-hidden rounded-2xl border border-slate-900/[0.06] bg-white/95">
              <button
                type="button"
                @click="toggleSection(`${msg.id}-plan`, true)"
                class="flex w-full cursor-pointer items-center justify-between px-4 py-3.5 text-[14px] font-medium text-slate-900 transition hover:bg-slate-50/70"
              >
                <span>3. 止损与补货建议</span>
                <ChevronUp v-if="isSectionOpen(`${msg.id}-plan`, true)" class="h-4 w-4 text-slate-400" />
                <ChevronDown v-else class="h-4 w-4 text-slate-400" />
              </button>
              <div
                v-if="isSectionOpen(`${msg.id}-plan`, true)"
                class="border-t border-slate-100 px-4 py-3.5 text-[13.5px] text-slate-600 md-prose"
                v-html="renderMarkdown(msg.diagnosis.restock_and_loss_stop_plan)"
              ></div>
            </div>
          </div>

          <!-- 普通 Markdown 回答 -->
          <div
            v-else
            class="rounded-2xl border border-slate-900/[0.06] bg-white/95 px-4 py-3.5 text-[14px] text-slate-700 md-prose shadow-[0_2px_10px_-4px_rgba(15,23,42,0.05)] overflow-hidden"
            v-html="renderMarkdown(msg.text)"
          ></div>

          <!-- 一键派发整改工单 -->
          <div v-if="msg.suggestedTicket" class="pt-0.5">
            <button
              v-if="msg.dispatchedTicket"
              type="button"
              @click="jumpToDispatchedTicket(msg.dispatchedTicket.ticket_id)"
              class="flex w-full cursor-pointer items-center justify-between gap-2 rounded-2xl border border-emerald-200/80 bg-emerald-50/90 px-4 py-3 text-[13.5px] text-emerald-800 transition hover:bg-emerald-100/80"
            >
              <span class="flex items-center gap-2">
                <CheckCircle2 class="h-4 w-4 shrink-0 text-[#10B981]" />
                <span>
                  已派发工单 <span class="font-mono font-medium">{{ msg.dispatchedTicket.ticket_id }}</span>
                </span>
              </span>
              <span class="text-[12.5px] font-medium text-[#047857]">查看高亮 →</span>
            </button>
            <button
              v-else
              type="button"
              @click="store.dispatchTicketFromMessage(msg.id)"
              :disabled="store.dispatchingId === msg.id"
              class="apple-primary-btn flex w-full cursor-pointer items-center justify-center gap-2 rounded-2xl px-4 py-3 text-[14px] font-medium disabled:opacity-60"
            >
              <Zap class="h-4 w-4" />
              {{ store.dispatchingId === msg.id ? '派发中...' : '一键派发整改工单' }}
            </button>
          </div>
        </div>
      </div>

      <!-- AI 诊断流光加载卡片 -->
      <div v-if="store.loading" class="ai-beam-wrapper">
        <div
          class="relative z-10 flex items-center gap-3 rounded-[16.5px] bg-white/95 px-4 py-3.5 text-[13.5px] text-slate-700"
        >
          <span class="h-2.5 w-2.5 rounded-full bg-[#0071E3] animate-pulse"></span>
          <span>正在核查实时数据并生成结论...</span>
        </div>
      </div>
    </div>

    <!-- 悬浮液态玻璃输入栏 -->
    <form @submit.prevent="handleSend()" class="shrink-0 p-5 pt-2">
      <div
        class="flex items-center gap-2 rounded-2xl border border-slate-900/[0.09] bg-white/90 py-2.5 pl-4 pr-2.5 shadow-[0_6px_20px_-8px_rgba(15,23,42,0.12)] transition focus-within:border-[#0071E3]/60 focus-within:ring-4 focus-within:ring-[#0071E3]/10"
      >
        <input
          v-model="inputText"
          type="text"
          placeholder="输入问题，如：SIM-002 为何差评激增？"
          class="flex-1 bg-transparent text-[14px] text-slate-900 outline-none placeholder:text-slate-400"
          :disabled="store.loading"
        />
        <button
          type="submit"
          :disabled="store.loading || !inputText.trim()"
          aria-label="发送"
          class="flex h-9 w-9 shrink-0 cursor-pointer items-center justify-center rounded-xl bg-[#0071E3] text-white transition hover:bg-[#0077ED] disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400"
        >
          <ArrowUp class="h-4 w-4 stroke-[2.2]" />
        </button>
      </div>
    </form>
  </div>
</template>
