import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '@/api/client'
import type {
  AlertDiagnosisResponse,
  CitationCard,
  TicketCreateRequest,
  TicketItem,
} from '@/types/api'

export interface CopilotMessage {
  id: string
  role: 'user' | 'assistant'
  text: string
  timestamp: string
  mode?: string
  toolsInvoked?: string[]
  citations?: CitationCard[]
  diagnosis?: AlertDiagnosisResponse
  suggestedTicket?: TicketCreateRequest | null
  dispatchedTicket?: TicketItem | null
}

export const useCopilotStore = defineStore('copilot', () => {
  // 方案 1A：默认收起为液态玻璃悬浮抽屉，解放主驾驶舱完整宽屏视野
  const drawerOpen = ref(false)
  const drawerWide = ref(false)
  const loading = ref(false)
  const dispatchingId = ref<string | null>(null)
  const activeAlertCount = ref(0)
  const openTicketCount = ref(0)
  const dataVersion = ref(0)

  const messages = ref<CopilotMessage[]>([])

  function bumpDataVersion() {
    dataVersion.value += 1
  }

  function toggleDrawer(force?: boolean) {
    drawerOpen.value = force !== undefined ? force : !drawerOpen.value
  }

  function toggleDrawerWide(force?: boolean) {
    drawerWide.value = force !== undefined ? force : !drawerWide.value
  }

  function clearConversation() {
    messages.value = []
  }

  function nowTime() {
    return new Date().toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
  }

  async function runAlertDiagnosis(alertId: string, skuLabel: string) {
    drawerOpen.value = true
    loading.value = true
    messages.value.push({
      id: `u-${Date.now()}`,
      role: 'user',
      text: `请对 **${skuLabel}** 的实时差评危机执行根因诊断，并生成英文安抚邮件与止损整改方案。`,
      timestamp: nowTime(),
    })

    try {
      const diag = await api.diagnoseAlert(alertId)
      messages.value.push({
        id: `a-${Date.now()}`,
        role: 'assistant',
        text: `已完成对 **${diag.sku_id} · ${diag.sku_title}** 的受控工具链全量核查：`,
        timestamp: nowTime(),
        mode: diag.mode,
        toolsInvoked: diag.tools_invoked,
        citations: diag.citations,
        diagnosis: diag,
        suggestedTicket: diag.suggested_ticket_payload,
      })
    } catch (err: unknown) {
      messages.value.push({
        id: `e-${Date.now()}`,
        role: 'assistant',
        text: `诊断调用失败：${err instanceof Error ? err.message : '请确认后端 FastAPI 服务与 MySQL 已启动。'}`,
        timestamp: nowTime(),
      })
    } finally {
      loading.value = false
    }
  }

  async function sendChat(text: string, skuId?: string) {
    const trimmed = text.trim()
    if (!trimmed || loading.value) return
    drawerOpen.value = true
    loading.value = true
    messages.value.push({
      id: `u-${Date.now()}`,
      role: 'user',
      text: trimmed,
      timestamp: nowTime(),
    })

    try {
      const res = await api.chatCopilot({ message: trimmed, sku_id: skuId })
      messages.value.push({
        id: `a-${Date.now()}`,
        role: 'assistant',
        text: res.reply_markdown,
        timestamp: nowTime(),
        mode: res.mode,
        toolsInvoked: res.tools_invoked,
        citations: res.citations,
        suggestedTicket: res.suggested_ticket_payload ?? null,
      })
    } catch (err: unknown) {
      messages.value.push({
        id: `e-${Date.now()}`,
        role: 'assistant',
        text: `请求失败：${err instanceof Error ? err.message : '无法连接后端 API，请先启动 uvicorn。'}`,
        timestamp: nowTime(),
      })
    } finally {
      loading.value = false
    }
  }

  async function dispatchTicketFromMessage(msgId: string) {
    const msg = messages.value.find((m) => m.id === msgId)
    if (!msg || !msg.suggestedTicket || msg.dispatchedTicket) return
    dispatchingId.value = msgId
    try {
      const created = await api.createTicket(msg.suggestedTicket)
      msg.dispatchedTicket = created
      bumpDataVersion()
    } finally {
      dispatchingId.value = null
    }
  }

  return {
    drawerOpen,
    drawerWide,
    loading,
    dispatchingId,
    activeAlertCount,
    openTicketCount,
    dataVersion,
    messages,
    bumpDataVersion,
    toggleDrawer,
    toggleDrawerWide,
    clearConversation,
    runAlertDiagnosis,
    sendChat,
    dispatchTicketFromMessage,
  }
})
