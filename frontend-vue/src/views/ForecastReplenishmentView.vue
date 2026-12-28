<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  Cpu,
  Download,
  FileSpreadsheet,
  HelpCircle,
  PackagePlus,
  RefreshCw,
  Sparkles,
  Upload,
  X,
} from 'lucide-vue-next'
import { api } from '@/api/client'
import ForecastChart from '@/components/ForecastChart.vue'
import NumberTicker from '@/components/NumberTicker.vue'
import { useCopilotStore } from '@/stores/copilot'
import { cleanSkuTitle, humanizeIssueText } from '@/utils/format'
import type {
  CsvIngestResponse,
  ForecastRetrainResponse,
  ReplenishmentItem,
  SkuForecastDetailResponse,
} from '@/types/api'

const router = useRouter()
const copilot = useCopilotStore()
const items = ref<ReplenishmentItem[]>([])
const onlyWithData = ref(true)
const selectedSkuId = ref('')
const detail = ref<SkuForecastDetailResponse | null>(null)
const creatingTicket = ref(false)
const ticketCreatedId = ref('')
const ticketCreatedMsg = ref('')

// BYOD 上传弹窗
const showByodModal = ref(false)
const byodType = ref<'auto' | 'sales' | 'inventory'>('auto')
const selectedFile = ref<File | null>(null)
const uploading = ref(false)
const uploadResult = ref<CsvIngestResponse | null>(null)
const uploadError = ref('')
const isDragging = ref(false)

// 本地轻量重训状态
const retraining = ref(false)
const retrainResult = ref<ForecastRetrainResponse | null>(null)
const retrainError = ref('')

const criticalCount = computed(
  () => items.value.filter((i) => i.stock_status === 'critical' || i.stock_status === 'warning').length,
)

async function loadList() {
  items.value = await api.getReplenishmentList(onlyWithData.value)
  if (
    items.value.length &&
    (!selectedSkuId.value || !items.value.some((x) => x.sku_id === selectedSkuId.value))
  ) {
    await selectSku(items.value[0].sku_id)
  } else if (selectedSkuId.value) {
    detail.value = await api.getSkuForecast(selectedSkuId.value)
  }
}

async function selectSku(skuId: string) {
  selectedSkuId.value = skuId
  ticketCreatedMsg.value = ''
  ticketCreatedId.value = ''
  detail.value = await api.getSkuForecast(skuId)
}

function handleFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  const f = input.files?.[0] || null
  selectedFile.value = f
  uploadResult.value = null
  uploadError.value = ''
}

function handleDrop(event: DragEvent) {
  isDragging.value = false
  const f = event.dataTransfer?.files?.[0] || null
  if (f) {
    selectedFile.value = f
    uploadResult.value = null
    uploadError.value = ''
  }
}

async function submitByodUpload() {
  if (!selectedFile.value) {
    uploadError.value = '请先选择要上传的 CSV 文件。'
    return
  }
  uploading.value = true
  uploadError.value = ''
  uploadResult.value = null
  try {
    const res = await api.uploadSellerCsv(selectedFile.value, byodType.value)
    uploadResult.value = res
    if (res.rows_written > 0) {
      await loadList()
      copilot.bumpDataVersion()
    }
  } catch (e: unknown) {
    uploadError.value = e instanceof Error ? e.message : '上传失败，请检查 CSV 格式与表头。'
  } finally {
    uploading.value = false
  }
}

async function handleRetrain() {
  if (retraining.value) return
  retraining.value = true
  retrainError.value = ''
  retrainResult.value = null
  try {
    const res = await api.retrainForecast()
    retrainResult.value = res
    if (res.status === 'completed') {
      await loadList()
      copilot.bumpDataVersion()
    }
  } catch (e: unknown) {
    retrainError.value = e instanceof Error ? e.message : '触发重训失败，请检查后端日志。'
  } finally {
    retraining.value = false
  }
}

async function createReplenishmentTicket() {
  if (!detail.value) return
  const rep = detail.value.replenishment
  creatingTicket.value = true
  try {
    const t = await api.createTicket({
      sku_id: rep.sku_id,
      issue_description: `${rep.sku_id} 可用库存 ${rep.available_units ?? '-'} 件（安全库存 ${rep.safety_stock_units ?? '-'} 件），预计可售 ${rep.days_of_supply ?? '-'} 天，存在断货风险`,
      recommended_action: `建议立即下达 ${rep.suggested_replenishment_units ?? 0} 件补货单，并跟进在途 ${rep.inbound_units ?? 0} 件。`,
      priority: rep.stock_status === 'critical' ? 'high' : 'medium',
      owner_role: 'supply_chain',
      agent_suggestion: rep.calculation_note,
      agent_model_version: rep.model_version || 'replenishment-calculator-v1.0',
      data_source: 'manual_action',
    })
    ticketCreatedId.value = t.ticket_id
    ticketCreatedMsg.value = `已派发补货工单 ${t.ticket_id}`
    copilot.bumpDataVersion()
  } finally {
    creatingTicket.value = false
  }
}

function statusBadge(status: ReplenishmentItem['stock_status']) {
  if (status === 'critical') return { text: '断货高危', cls: 'bg-[#E5484D]/[0.11] text-[#C8282E]', stripe: 'bg-[#E5484D]' }
  if (status === 'warning') return { text: '需补货', cls: 'bg-amber-500/[0.14] text-[#B45309]', stripe: 'bg-[#D97706]' }
  if (status === 'healthy') return { text: '库存健康', cls: 'bg-emerald-500/[0.11] text-[#047857]', stripe: 'bg-[#10B981]' }
  return { text: '待补充', cls: 'bg-slate-100 text-slate-600', stripe: 'bg-slate-300' }
}

function targetTypeBadge(targetType: string | null) {
  if (targetType === 'actual_sales_units') {
    return { text: '真实销量预测', cls: 'bg-emerald-500/[0.12] text-[#047857]' }
  }
  if (targetType === 'simulated_sales_units') {
    return { text: '模拟基线预测', cls: 'bg-slate-900/[0.06] text-slate-600' }
  }
  if (targetType === 'review_demand_proxy') {
    return { text: '评论热度代理', cls: 'bg-amber-500/[0.14] text-[#B45309]' }
  }
  return null
}

onMounted(loadList)
</script>

<template>
  <div class="workspace-shell">
    <!-- 固定顶栏 -->
    <header class="shrink-0 flex flex-wrap items-center justify-between gap-3.5">
      <div class="flex items-center gap-3">
        <h1 class="page-heading">预测与补货</h1>
        <span class="text-[14px] font-medium text-slate-500 tabular-nums">
          {{ items.length }} 个 SKU
        </span>
        <div class="group relative">
          <HelpCircle class="h-4 w-4 text-slate-400 transition group-hover:text-slate-700 cursor-help" />
          <div
            class="pointer-events-none absolute left-0 top-6 z-30 w-80 rounded-2xl bg-[#0F172A]/95 p-4 text-[12.5px] leading-relaxed text-slate-100 opacity-0 shadow-xl backdrop-blur-md transition-opacity group-hover:opacity-100"
          >
            目标库存 = 保护期预测需求 + 安全库存；库存位置 = 可用库存 + 在途库存。<br />
            上传卖家自有销量/库存 CSV 后，可点击「重训 14 天预测模型」切换为真实销量分位数预测。
          </div>
        </div>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <label
          class="inline-flex h-10 cursor-pointer items-center gap-2 rounded-full bg-white/95 px-4 text-[13.5px] font-medium text-slate-700 ring-1 ring-slate-900/[0.08]"
        >
          <input v-model="onlyWithData" @change="loadList" type="checkbox" class="accent-[#0071E3]" />
          <span>仅看有效预测</span>
        </label>

        <button
          type="button"
          @click="showByodModal = true; uploadResult = null; uploadError = ''"
          class="inline-flex h-10 cursor-pointer items-center gap-2 rounded-full bg-white/95 px-4 text-[13.5px] font-medium text-slate-800 ring-1 ring-slate-900/[0.09] transition hover:bg-white hover:text-[#0071E3]"
        >
          <Upload class="h-4 w-4 text-[#0071E3]" />
          <span>导入销量/库存报表</span>
        </button>

        <button
          type="button"
          @click="handleRetrain"
          :disabled="retraining"
          class="apple-primary-btn inline-flex h-10 cursor-pointer items-center gap-2 rounded-full px-4.5 text-[13.5px] font-medium disabled:opacity-60"
        >
          <RefreshCw v-if="retraining" class="h-4 w-4 animate-spin" />
          <Cpu v-else class="h-4 w-4" />
          <span>{{ retraining ? '模型重训中...' : '重训 14 天预测' }}</span>
        </button>

        <button
          type="button"
          @click="copilot.toggleDrawer(true)"
          class="inline-flex h-10 cursor-pointer items-center gap-1.5 rounded-full bg-white/95 px-3.5 text-[13.5px] font-medium text-slate-700 ring-1 ring-slate-900/[0.08] transition hover:text-[#0071E3]"
        >
          <Sparkles class="h-4 w-4 text-[#0071E3]" />
          <span>AI 副驾驶</span>
        </button>
      </div>
    </header>

    <!-- 重训结果提示条 -->
    <div
      v-if="retrainResult || retrainError"
      class="surface-card shrink-0 px-5 py-3 text-[13.5px]"
      :class="
        retrainError || retrainResult?.status !== 'completed'
          ? 'border-[#D97706]/30 bg-amber-50/80 text-amber-950'
          : 'border-[#10B981]/25 bg-emerald-50/75 text-emerald-950'
      "
    >
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2.5">
          <AlertTriangle
            v-if="retrainError || retrainResult?.status !== 'completed'"
            class="h-4 w-4 shrink-0 text-[#D97706]"
          />
          <CheckCircle2 v-else class="h-4 w-4 shrink-0 text-[#059669]" />
          <span class="font-medium">{{ retrainError || retrainResult?.message }}</span>
        </div>

        <div
          v-if="retrainResult?.status === 'completed'"
          class="flex flex-wrap items-center gap-3 text-[12.5px] tabular-nums opacity-85"
        >
          <span class="font-mono">{{ retrainResult.model_version }}</span>
          <span v-if="retrainResult.train_mae !== null">MAE {{ retrainResult.train_mae }}</span>
          <span v-if="retrainResult.train_smape !== null">
            sMAPE {{ (retrainResult.train_smape * 100).toFixed(1) }}%
          </span>
          <span v-if="retrainResult.train_picp_80 !== null">
            区间覆盖 {{ (retrainResult.train_picp_80 * 100).toFixed(1) }}%
          </span>
        </div>
      </div>
    </div>

    <!-- 主从全高双栏：左 SKU 补货清单（独立滚动） + 右 14 天趋势图与 4 项精算卡 -->
    <div class="grid min-h-0 flex-1 grid-cols-1 gap-5 lg:grid-cols-12">
      <!-- 左侧商品列表 -->
      <section class="surface-card flex min-h-0 flex-col overflow-hidden lg:col-span-4">
        <div
          class="shrink-0 flex items-center justify-between border-b border-slate-100 bg-white px-4.5 py-3 text-[13.5px]"
        >
          <span class="font-medium text-slate-700">SKU 库存健康队列</span>
          <span
            v-if="criticalCount > 0"
            class="rounded-full bg-[#E5484D]/[0.1] px-2.5 py-0.5 text-[12px] font-semibold text-[#C8282E] tabular-nums"
          >
            {{ criticalCount }} 款需补货
          </span>
          <span
            v-else
            class="rounded-full bg-emerald-500/[0.1] px-2.5 py-0.5 text-[12px] font-medium text-[#047857]"
          >
            库存平稳
          </span>
        </div>

        <div class="flex-1 overflow-y-auto bg-[#FAFBFD] p-3.5 space-y-3">
          <div
            v-for="item in items"
            :key="item.sku_id"
            @click="selectSku(item.sku_id)"
            class="relative cursor-pointer overflow-hidden rounded-2xl border bg-white p-4 pl-5 transition-all"
            :class="
              selectedSkuId === item.sku_id
                ? 'border-[#0071E3]/60 ring-3 ring-[#0071E3]/[0.1] shadow-sm'
                : 'border-slate-900/[0.07] hover:border-slate-900/[0.16] hover:shadow-xs'
            "
          >
            <span
              class="absolute inset-y-0 left-0 w-1"
              :class="statusBadge(item.stock_status).stripe"
            ></span>

            <div class="flex items-start justify-between gap-2">
              <div class="flex flex-wrap items-baseline gap-2 min-w-0">
                <span class="text-[15.5px] font-semibold text-slate-950 truncate">
                  {{ cleanSkuTitle(item.title) }}
                </span>
                <span class="font-mono text-[12.5px] text-slate-500 shrink-0 tabular-nums">
                  {{ item.sku_id }}
                </span>
              </div>
              <span
                class="shrink-0 rounded-full px-2.5 py-0.5 text-[12.5px] font-medium"
                :class="statusBadge(item.stock_status).cls"
              >
                {{ statusBadge(item.stock_status).text }}
              </span>
            </div>

            <!-- 卖家最关心的“可售天数”直观外露 -->
            <div class="mt-2 flex items-center justify-between text-[13px] tabular-nums">
              <span class="text-slate-600">
                预计可售
                <strong
                  class="mx-0.5 text-[14.5px]"
                  :class="
                    (item.days_of_supply ?? 99) <= 7
                      ? 'text-[#E5484D]'
                      : (item.days_of_supply ?? 99) <= 14
                        ? 'text-[#D97706]'
                        : 'text-[#047857]'
                  "
                >
                  {{ item.days_of_supply !== null ? `${item.days_of_supply} 天` : '—' }}
                </strong>
              </span>
              <span v-if="item.lead_time_days" class="text-[12.5px] text-slate-500">
                补货提前期 {{ item.lead_time_days }} 天
              </span>
            </div>

            <div class="mt-3 grid grid-cols-3 gap-2 text-center tabular-nums">
              <div class="rounded-xl bg-[#F8FAFC] py-2 border border-slate-900/[0.04]">
                <div class="text-[12px] text-slate-500">可用库存</div>
                <div class="mt-0.5 text-[15.5px] font-semibold text-slate-900">
                  {{ item.available_units ?? '—' }}
                </div>
              </div>
              <div class="rounded-xl bg-[#F8FAFC] py-2 border border-slate-900/[0.04]">
                <div class="text-[12px] text-slate-500">14天预测</div>
                <div class="mt-0.5 text-[15.5px] font-semibold text-slate-900">
                  {{ item.forecast_14d_sum !== null ? Math.round(item.forecast_14d_sum) : '—' }}
                </div>
              </div>
              <div class="rounded-xl bg-[#F8FAFC] py-2 border border-slate-900/[0.04]">
                <div class="text-[12px] text-slate-500">建议补货</div>
                <div
                  class="mt-0.5 text-[15.5px] font-semibold"
                  :class="(item.suggested_replenishment_units ?? 0) > 0 ? 'text-[#E5484D]' : 'text-[#047857]'"
                >
                  {{
                    item.suggested_replenishment_units !== null
                      ? item.suggested_replenishment_units > 0
                        ? `+${item.suggested_replenishment_units}`
                        : '0'
                      : '—'
                  }}
                </div>
              </div>
            </div>
          </div>
        </div>

        <div
          class="shrink-0 border-t border-slate-100 bg-white px-4.5 py-3 text-[12.5px] text-slate-500"
        >
          提示：点击任意 SKU 可核查未来 14 天置信区间趋势，并一键派发供应链补货工单。
        </div>
      </section>

      <!-- 右侧预测主图与 4 项精算核心指标（独立滚动） -->
      <section v-if="detail" class="min-h-0 overflow-y-auto pr-0.5 lg:col-span-8 space-y-5">
        <div class="surface-card p-6 space-y-4">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div class="flex flex-wrap items-center gap-2.5">
              <h2 class="text-[19px] font-semibold text-slate-950">
                {{ cleanSkuTitle(detail.title) }}
              </h2>
              <span
                class="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[13px] font-medium text-slate-700 tabular-nums"
              >
                {{ detail.sku_id }}
              </span>
              <span
                v-if="targetTypeBadge(detail.replenishment.target_type)"
                class="rounded-full px-2.5 py-0.5 text-[12.5px] font-medium"
                :class="targetTypeBadge(detail.replenishment.target_type)!.cls"
              >
                {{ targetTypeBadge(detail.replenishment.target_type)!.text }}
              </span>
              <span
                v-if="detail.replenishment.model_version"
                class="font-mono text-[12px] text-slate-500"
              >
                {{ detail.replenishment.model_version }}
              </span>
            </div>

            <button
              v-if="
                detail.replenishment.suggested_replenishment_units &&
                detail.replenishment.suggested_replenishment_units > 0
              "
              type="button"
              @click="createReplenishmentTicket"
              :disabled="creatingTicket"
              class="apple-primary-btn inline-flex h-10 cursor-pointer items-center gap-2 rounded-full px-5 text-[14px] font-medium disabled:opacity-50"
            >
              <PackagePlus class="h-4 w-4" />
              <span>
                {{
                  creatingTicket
                    ? '生成中...'
                    : `派发 +${detail.replenishment.suggested_replenishment_units} 件补货单`
                }}
              </span>
            </button>
          </div>

          <div
            v-if="ticketCreatedMsg"
            class="flex flex-wrap items-center justify-between gap-2 rounded-2xl bg-emerald-500/[0.09] px-4 py-3 text-[13.5px] text-[#047857]"
          >
            <div class="flex items-center gap-2 font-medium">
              <CheckCircle2 class="h-4 w-4 shrink-0" />
              <span>{{ ticketCreatedMsg }}</span>
            </div>
            <button
              v-if="ticketCreatedId"
              type="button"
              @click="router.push({ path: '/tickets', query: { id: ticketCreatedId } })"
              class="inline-flex cursor-pointer items-center gap-1 font-medium underline underline-offset-2 hover:opacity-80"
            >
              前往工单台查看 <ArrowUpRight class="h-3.5 w-3.5" />
            </button>
          </div>

          <div
            v-if="!detail.replenishment.has_forecast"
            class="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-200/80 bg-amber-50/75 px-4 py-3.5 text-[13.5px] text-amber-950"
          >
            <div class="flex items-center gap-2">
              <AlertTriangle class="h-4 w-4 shrink-0 text-[#D97706]" />
              <span>尚未导入该商品真实销量报表，导入 CSV 后可启用精准分位数补货预测。</span>
            </div>
            <button
              type="button"
              @click="showByodModal = true"
              class="cursor-pointer rounded-full bg-[#D97706] px-4 py-1.5 text-[13px] font-medium text-white hover:bg-amber-600"
            >
              立即导入 CSV
            </button>
          </div>

          <ForecastChart
            v-if="detail.forecast_points.length || detail.history_points.length"
            :history-points="detail.history_points"
            :forecast-points="detail.forecast_points"
            :safety-stock="detail.replenishment.safety_stock_units"
            height="330px"
          />
          <div v-else class="py-16 text-center text-[14.5px] text-slate-500">
            暂无预测曲线
          </div>
        </div>

        <!-- 4 张精算卡：把原本藏在 hover title 的在途/安全线/可售天数全部清晰展示 -->
        <div class="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <div class="surface-card p-5">
            <div class="text-[13.5px] font-medium text-slate-600">可用库存</div>
            <div class="mt-2.5 text-[30px] font-semibold tracking-[-0.03em] text-slate-950 tabular-nums">
              <NumberTicker :value="detail.replenishment.available_units" />
            </div>
            <div class="mt-2 text-[12.5px] text-slate-500 tabular-nums">
              在库 {{ detail.replenishment.on_hand_units ?? '—' }} · 预留
              {{ detail.replenishment.reserved_units ?? '—' }}
            </div>
          </div>

          <div class="surface-card p-5">
            <div class="text-[13.5px] font-medium text-slate-600">库存位置（含在途）</div>
            <div class="mt-2.5 text-[30px] font-semibold tracking-[-0.03em] text-slate-950 tabular-nums">
              <NumberTicker :value="detail.replenishment.inventory_position" />
            </div>
            <div class="mt-2 text-[12.5px] text-slate-500 tabular-nums">
              在途 {{ detail.replenishment.inbound_units ?? 0 }} 件
              <template v-if="detail.replenishment.inbound_eta_date">
                · {{ detail.replenishment.inbound_eta_date.slice(5) }} 到仓
              </template>
            </div>
          </div>

          <div class="surface-card p-5">
            <div class="text-[13.5px] font-medium text-slate-600">目标库存</div>
            <div class="mt-2.5 text-[30px] font-semibold tracking-[-0.03em] text-slate-950 tabular-nums">
              <NumberTicker :value="detail.replenishment.target_stock_units" />
            </div>
            <div class="mt-2 text-[12.5px] text-slate-500 tabular-nums">
              保护期 {{ detail.replenishment.protection_days ?? '—' }} 天 · 安全线
              {{ detail.replenishment.safety_stock_units ?? '—' }} 件
            </div>
          </div>

          <div class="surface-card p-5">
            <div class="text-[13.5px] font-medium text-slate-600">建议补货量</div>
            <div
              class="mt-2.5 text-[30px] font-semibold tracking-[-0.03em] tabular-nums"
              :class="
                (detail.replenishment.suggested_replenishment_units ?? 0) > 0
                  ? 'text-[#E5484D]'
                  : 'text-[#047857]'
              "
            >
              <NumberTicker
                :value="detail.replenishment.suggested_replenishment_units"
                :prefix="(detail.replenishment.suggested_replenishment_units ?? 0) > 0 ? '+' : ''"
              />
            </div>
            <div class="mt-2 text-[12.5px] font-medium tabular-nums" :class="(detail.replenishment.days_of_supply ?? 99) <= 7 ? 'text-[#C8282E]' : 'text-slate-600'">
              预计可售 {{ detail.replenishment.days_of_supply ?? '—' }} 天
            </div>
          </div>
        </div>

        <!-- 补货测算说明条 -->
        <div
          v-if="detail.replenishment.calculation_note"
          class="surface-card px-5 py-4 text-[13.5px] leading-relaxed text-slate-600"
        >
          <span class="font-semibold text-slate-900">补货精算依据：</span>
          {{ humanizeIssueText(detail.replenishment.calculation_note) }}
        </div>
      </section>
    </div>

    <!-- BYOD 卖家经营 / 库存 CSV 导入弹窗 -->
    <transition name="backdrop-fade">
      <div
        v-if="showByodModal"
        @click.self="showByodModal = false"
        class="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/30 p-4 backdrop-blur-xs"
      >
        <div class="liquid-glass w-full max-w-xl rounded-[24px] p-6 space-y-5">
          <div class="flex items-start justify-between">
            <div>
              <h3 class="text-[18px] font-semibold text-slate-950">导入卖家销量 / 库存报表</h3>
              <p class="mt-1 text-[13px] text-slate-600">
                支持自动识别表头，校验日期与库存非负约束后自动同步入库
              </p>
            </div>
            <button
              type="button"
              @click="showByodModal = false"
              class="flex h-8 w-8 cursor-pointer items-center justify-center rounded-full bg-slate-900/[0.06] text-slate-600 hover:text-slate-950"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <div class="rounded-2xl bg-white/90 p-4 space-y-2.5 ring-1 ring-slate-900/[0.07]">
            <div class="text-[13px] font-semibold text-slate-700">标准 CSV 模板与演示包</div>
            <div class="flex flex-wrap gap-2">
              <a
                :href="api.getCsvTemplateUrl('sales')"
                class="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3.5 py-1.5 text-[12.5px] font-medium text-slate-700 hover:bg-slate-200"
              >
                <Download class="h-3.5 w-3.5" /> 销量模板
              </a>
              <a
                :href="api.getCsvTemplateUrl('inventory')"
                class="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3.5 py-1.5 text-[12.5px] font-medium text-slate-700 hover:bg-slate-200"
              >
                <Download class="h-3.5 w-3.5" /> 库存模板
              </a>
              <a
                :href="api.getCsvTemplateUrl('demo_sales')"
                class="inline-flex items-center gap-1.5 rounded-full bg-[#0071E3]/[0.1] px-3.5 py-1.5 text-[12.5px] font-medium text-[#0071E3] hover:bg-[#0071E3] hover:text-white transition"
              >
                <FileSpreadsheet class="h-3.5 w-3.5" /> 90 天演示销量 CSV
              </a>
              <a
                :href="api.getCsvTemplateUrl('demo_inventory')"
                class="inline-flex items-center gap-1.5 rounded-full bg-[#0071E3]/[0.1] px-3.5 py-1.5 text-[12.5px] font-medium text-[#0071E3] hover:bg-[#0071E3] hover:text-white transition"
              >
                <FileSpreadsheet class="h-3.5 w-3.5" /> 演示库存 CSV
              </a>
            </div>
          </div>

          <div class="flex items-center gap-3 text-[13.5px]">
            <span class="font-medium text-slate-700">报表类型：</span>
            <select
              v-model="byodType"
              class="rounded-full border border-slate-900/[0.12] bg-white px-4 py-1.5 outline-none focus:border-[#0071E3]"
            >
              <option value="auto">自动识别表头</option>
              <option value="sales">卖家日销量明细表</option>
              <option value="inventory">FBA 库存快照表</option>
            </select>
          </div>

          <label
            @dragover.prevent="isDragging = true"
            @dragleave.prevent="isDragging = false"
            @drop.prevent="handleDrop"
            class="flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed p-7 text-center transition"
            :class="
              isDragging
                ? 'border-[#0071E3] bg-[#0071E3]/[0.06]'
                : 'border-slate-900/[0.14] bg-white/85 hover:border-[#0071E3]/55'
            "
          >
            <input type="file" accept=".csv,text/csv" class="hidden" @change="handleFileChange" />
            <Upload class="h-7 w-7 text-[#0071E3] mb-2" />
            <div v-if="selectedFile" class="text-[14.5px] font-semibold text-slate-900">
              {{ selectedFile.name }}
              <span class="ml-1 text-[12.5px] font-normal text-slate-500">
                ({{ (selectedFile.size / 1024).toFixed(1) }} KB)
              </span>
            </div>
            <div v-else class="text-[14px] font-medium text-slate-700">
              拖拽 CSV 文件到此处，或点击选择本地文件
            </div>
            <div class="mt-1.5 text-[12.5px] text-slate-500">
              销量必含：SKU、日期、销量 ｜ 库存必含：SKU、快照时间、在库数、预留数
            </div>
          </label>

          <div
            v-if="uploadError"
            class="rounded-2xl border border-[#E5484D]/25 bg-rose-50/80 px-4 py-3 text-[13.5px] text-rose-700"
          >
            {{ uploadError }}
          </div>

          <div
            v-if="uploadResult"
            class="rounded-2xl border px-4 py-3 text-[13.5px] space-y-1.5"
            :class="
              uploadResult.status === 'failed'
                ? 'border-[#E5484D]/25 bg-rose-50/80 text-rose-800'
                : 'border-emerald-200/80 bg-emerald-50/75 text-emerald-950'
            "
          >
            <div class="font-semibold">{{ uploadResult.message }}</div>
            <div class="text-[12.5px] opacity-85 tabular-nums">
              收到 {{ uploadResult.rows_received }} 行 · 写入 {{ uploadResult.rows_written }} 行 · 跳过 {{ uploadResult.rows_skipped }} 行
            </div>
            <ul v-if="uploadResult.errors.length" class="list-disc pl-4 text-[12.5px] text-rose-700">
              <li v-for="(err, i) in uploadResult.errors" :key="i">{{ err }}</li>
            </ul>
          </div>

          <div class="flex justify-end gap-2.5">
            <button
              type="button"
              @click="showByodModal = false"
              class="cursor-pointer rounded-full bg-white px-4 py-2 text-[13.5px] font-medium text-slate-600 ring-1 ring-slate-900/[0.1] hover:bg-slate-50"
            >
              关闭
            </button>
            <button
              type="button"
              @click="submitByodUpload"
              :disabled="uploading || !selectedFile"
              class="apple-primary-btn cursor-pointer rounded-full px-5 py-2 text-[13.5px] font-medium disabled:opacity-50"
            >
              {{ uploading ? '校验导入中...' : '确认导入' }}
            </button>
          </div>
        </div>
      </div>
    </transition>
  </div>
</template>
