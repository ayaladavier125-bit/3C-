<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Download,
  FileSpreadsheet,
  HelpCircle,
  PackagePlus,
  RefreshCw,
  Upload,
  X,
} from 'lucide-vue-next'
import { api } from '@/api/client'
import ForecastChart from '@/components/ForecastChart.vue'
import NumberTicker from '@/components/NumberTicker.vue'
import { useCopilotStore } from '@/stores/copilot'
import { cleanSkuTitle } from '@/utils/format'
import type {
  CsvIngestResponse,
  ForecastRetrainResponse,
  ReplenishmentItem,
  SkuForecastDetailResponse,
} from '@/types/api'

const copilot = useCopilotStore()
const items = ref<ReplenishmentItem[]>([])
const onlyWithData = ref(true)
const selectedSkuId = ref('')
const detail = ref<SkuForecastDetailResponse | null>(null)
const creatingTicket = ref(false)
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
      issue_description: `${rep.sku_id} 可用库存 ${rep.available_units ?? '-'} 件，预计可售 ${rep.days_of_supply ?? '-'} 天，存在断货风险`,
      recommended_action: `建议立即下达 ${rep.suggested_replenishment_units ?? 0} 件补货单，并跟进在途 ${rep.inbound_units ?? 0} 件。`,
      priority: rep.stock_status === 'critical' ? 'high' : 'medium',
      owner_role: 'supply_chain',
      agent_suggestion: rep.calculation_note,
      agent_model_version: rep.model_version || 'replenishment-calculator-v1.0',
      data_source: 'manual_action',
    })
    ticketCreatedMsg.value = `已派发补货工单 ${t.ticket_id}`
    copilot.bumpDataVersion()
  } finally {
    creatingTicket.value = false
  }
}

function statusBadge(status: ReplenishmentItem['stock_status']) {
  if (status === 'critical') return { text: '断货高危', cls: 'bg-[#E5484D]/[0.1] text-[#E5484D]' }
  if (status === 'warning') return { text: '需补货', cls: 'bg-amber-500/[0.12] text-[#B45309]' }
  if (status === 'healthy') return { text: '健康', cls: 'bg-emerald-500/[0.1] text-[#059669]' }
  return { text: '待补充', cls: 'bg-slate-100 text-slate-500' }
}

function targetTypeBadge(targetType: string | null) {
  if (targetType === 'actual_sales_units') {
    return { text: 'BYOD 真实销量预测', cls: 'bg-emerald-500/[0.12] text-[#059669]' }
  }
  if (targetType === 'simulated_sales_units') {
    return { text: '模拟种子预测', cls: 'bg-slate-900/[0.06] text-slate-500' }
  }
  if (targetType === 'review_demand_proxy') {
    return { text: '评论热度代理', cls: 'bg-amber-500/[0.12] text-[#B45309]' }
  }
  return null
}

onMounted(loadList)
</script>

<template>
  <div class="space-y-7">
    <header class="flex flex-wrap items-center justify-between gap-4">
      <div class="flex items-center gap-3">
        <h1 class="page-heading">预测与补货</h1>
        <div class="group relative">
          <HelpCircle class="h-4 w-4 text-slate-300 transition group-hover:text-slate-600 cursor-help" />
          <div
            class="pointer-events-none absolute left-0 top-6 z-30 w-80 rounded-2xl bg-[#0F172A]/94 p-3.5 text-[12px] leading-relaxed text-slate-100 opacity-0 shadow-xl backdrop-blur-md transition-opacity group-hover:opacity-100"
          >
            目标库存 = 保护期预测需求 + 安全库存；库存位置 = 可用库存 + 在途库存。<br />
            上传卖家自有经营/库存 CSV 后，可点击「重训 14 天预测模型」切换为真实销量分位数预测（actual_sales_units）。
          </div>
        </div>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <label class="inline-flex h-10 cursor-pointer items-center gap-2 rounded-full bg-white/90 px-4 text-[13px] font-medium text-slate-600 ring-1 ring-slate-900/[0.07]">
          <input v-model="onlyWithData" @change="loadList" type="checkbox" class="accent-[#0071E3]" />
          <span>仅看有效预测商品</span>
        </label>

        <button
          type="button"
          @click="showByodModal = true; uploadResult = null; uploadError = ''"
          class="inline-flex h-10 cursor-pointer items-center gap-2 rounded-full bg-white/90 px-4 text-[13px] font-medium text-slate-800 ring-1 ring-slate-900/[0.09] transition hover:bg-white hover:text-[#0071E3]"
        >
          <Upload class="h-4 w-4 text-[#0071E3]" />
          <span>导入经营/库存报表 (BYOD)</span>
        </button>

        <button
          type="button"
          @click="handleRetrain"
          :disabled="retraining"
          class="apple-primary-btn inline-flex h-10 cursor-pointer items-center gap-2 rounded-full px-5 text-[13.5px] font-medium disabled:opacity-60"
        >
          <RefreshCw v-if="retraining" class="h-4 w-4 animate-spin" />
          <Cpu v-else class="h-4 w-4" />
          <span>{{ retraining ? '正在本地 CPU 重训...' : '重训 14 天预测模型' }}</span>
        </button>
      </div>
    </header>

    <!-- 重训结果提示条 -->
    <div
      v-if="retrainResult || retrainError"
      class="surface-card px-6 py-4 text-[13.5px]"
      :class="
        retrainError || retrainResult?.status !== 'completed'
          ? 'border-[#D97706]/30 bg-amber-50/75 text-amber-900'
          : 'border-[#10B981]/25 bg-emerald-50/70 text-emerald-900'
      "
    >
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2.5">
          <AlertTriangle
            v-if="retrainError || retrainResult?.status !== 'completed'"
            class="h-4 w-4 shrink-0 text-[#D97706]"
          />
          <CheckCircle2 v-else class="h-4 w-4 shrink-0 text-[#10B981]" />
          <span class="font-medium">{{ retrainError || retrainResult?.message }}</span>
        </div>

        <div
          v-if="retrainResult?.status === 'completed'"
          class="flex flex-wrap items-center gap-3 text-[12px] tabular-nums opacity-85"
        >
          <span class="font-mono">{{ retrainResult.model_version }}</span>
          <span v-if="retrainResult.train_mae !== null">MAE {{ retrainResult.train_mae }}</span>
          <span v-if="retrainResult.train_smape !== null">
            sMAPE {{ (retrainResult.train_smape * 100).toFixed(1) }}%
          </span>
          <span v-if="retrainResult.train_picp_80 !== null">
            PICP@80% {{ (retrainResult.train_picp_80 * 100).toFixed(1) }}%
          </span>
        </div>
      </div>
    </div>

    <div class="grid grid-cols-1 gap-6 xl:grid-cols-12">
      <!-- 左侧商品列表 -->
      <section class="surface-card xl:col-span-4 p-4 space-y-3 max-h-[720px] overflow-y-auto">
        <div
          v-for="item in items"
          :key="item.sku_id"
          @click="selectSku(item.sku_id)"
          class="cursor-pointer rounded-2xl border p-4 transition"
          :class="
            selectedSkuId === item.sku_id
              ? 'border-[#0071E3]/45 bg-[#0071E3]/[0.04]'
              : 'border-slate-900/[0.05] bg-[#F8F9FB]/70 hover:bg-white'
          "
        >
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-baseline gap-2 min-w-0">
              <span class="text-[14px] font-medium text-slate-950 truncate">
                {{ cleanSkuTitle(item.title) }}
              </span>
              <span class="font-mono text-[12px] text-slate-400 shrink-0 tabular-nums">
                {{ item.sku_id }}
              </span>
            </div>
            <span
              class="shrink-0 rounded-full px-2.5 py-0.5 text-[12px] font-medium"
              :class="statusBadge(item.stock_status).cls"
            >
              {{ statusBadge(item.stock_status).text }}
            </span>
          </div>

          <div class="mt-3.5 grid grid-cols-3 gap-2 text-center tabular-nums">
            <div class="rounded-xl bg-white/90 py-2">
              <div class="text-[12px] text-slate-400">可用</div>
              <div class="mt-0.5 text-[15px] font-medium text-slate-900">
                {{ item.available_units ?? '—' }}
              </div>
            </div>
            <div class="rounded-xl bg-white/90 py-2">
              <div class="text-[12px] text-slate-400">14天预测</div>
              <div class="mt-0.5 text-[15px] font-medium text-slate-900">
                {{ item.forecast_14d_sum !== null ? Math.round(item.forecast_14d_sum) : '—' }}
              </div>
            </div>
            <div class="rounded-xl bg-white/90 py-2">
              <div class="text-[12px] text-slate-400">补货</div>
              <div
                class="mt-0.5 text-[15px] font-medium"
                :class="(item.suggested_replenishment_units ?? 0) > 0 ? 'text-[#E5484D]' : 'text-[#10B981]'"
              >
                {{ item.suggested_replenishment_units !== null ? `+${item.suggested_replenishment_units}` : '—' }}
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- 右侧预测主图与 4 项精简核心指标 -->
      <section v-if="detail" class="xl:col-span-8 space-y-6">
        <div class="surface-card p-6 space-y-5">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <div class="flex flex-wrap items-center gap-2.5">
              <h2 class="text-[18px] font-medium text-slate-950">
                {{ cleanSkuTitle(detail.title) }}
              </h2>
              <span class="font-mono text-[13px] text-slate-400 tabular-nums">
                {{ detail.sku_id }}
              </span>
              <span
                v-if="targetTypeBadge(detail.replenishment.target_type)"
                class="rounded-full px-2.5 py-0.5 text-[11.5px] font-medium"
                :class="targetTypeBadge(detail.replenishment.target_type)!.cls"
              >
                {{ targetTypeBadge(detail.replenishment.target_type)!.text }}
              </span>
              <span
                v-if="detail.replenishment.model_version"
                class="font-mono text-[11.5px] text-slate-400"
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
              class="apple-primary-btn inline-flex h-10 cursor-pointer items-center gap-2 rounded-full px-5 text-[13.5px] font-medium disabled:opacity-50"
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
            class="flex items-center gap-2 rounded-2xl bg-emerald-500/[0.08] px-4 py-3 text-[13px] text-[#059669]"
          >
            <CheckCircle2 class="h-4 w-4 shrink-0" />
            <span>{{ ticketCreatedMsg }}</span>
          </div>

          <!-- 尚未上传内部销量 CSV 时的诚实提示 -->
          <div
            v-if="!detail.replenishment.has_forecast"
            class="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-200/80 bg-amber-50/70 px-4 py-3.5 text-[13px] text-amber-900"
          >
            <div class="flex items-center gap-2">
              <AlertTriangle class="h-4 w-4 shrink-0 text-[#D97706]" />
              <span>待上传卖家销量报表以启用真实补货预测（绝不拿日评论数伪造件数）。</span>
            </div>
            <button
              type="button"
              @click="showByodModal = true"
              class="cursor-pointer rounded-full bg-[#D97706] px-3.5 py-1 text-[12px] font-medium text-white hover:bg-amber-600"
            >
              去导入 CSV
            </button>
          </div>

          <ForecastChart
            v-if="detail.forecast_points.length || detail.history_points.length"
            :history-points="detail.history_points"
            :forecast-points="detail.forecast_points"
            :safety-stock="detail.replenishment.safety_stock_units"
            height="320px"
          />
          <div v-else class="py-16 text-center text-[14px] text-slate-400">
            暂无预测曲线
          </div>
        </div>

        <!-- 4 张极简精算卡 -->
        <div class="grid grid-cols-2 gap-5 sm:grid-cols-4">
          <div
            class="surface-card p-5"
            :title="`在库 ${detail.replenishment.on_hand_units ?? '—'} · 预留 ${detail.replenishment.reserved_units ?? '—'}`"
          >
            <div class="text-[13px] text-slate-500">可用库存</div>
            <div class="mt-3 text-[28px] font-medium tracking-[-0.03em] text-slate-950">
              <NumberTicker :value="detail.replenishment.available_units" />
            </div>
          </div>

          <div
            class="surface-card p-5"
            :title="`在途 ${detail.replenishment.inbound_units ?? 0} 件 · 到仓日 ${detail.replenishment.inbound_eta_date || '无'}`"
          >
            <div class="text-[13px] text-slate-500">库存位置</div>
            <div class="mt-3 text-[28px] font-medium tracking-[-0.03em] text-slate-950">
              <NumberTicker :value="detail.replenishment.inventory_position" />
            </div>
          </div>

          <div
            class="surface-card p-5"
            :title="`保护期 ${detail.replenishment.protection_days ?? '—'} 天 · 安全线 ${detail.replenishment.safety_stock_units ?? '—'} 件`"
          >
            <div class="text-[13px] text-slate-500">目标库存</div>
            <div class="mt-3 text-[28px] font-medium tracking-[-0.03em] text-slate-950">
              <NumberTicker :value="detail.replenishment.target_stock_units" />
            </div>
          </div>

          <div
            class="surface-card p-5"
            :title="`预计可售 ${detail.replenishment.days_of_supply ?? '—'} 天`"
          >
            <div class="text-[13px] text-slate-500">建议补货</div>
            <div
              class="mt-3 text-[28px] font-medium tracking-[-0.03em]"
              :class="
                (detail.replenishment.suggested_replenishment_units ?? 0) > 0
                  ? 'text-[#E5484D]'
                  : 'text-[#10B981]'
              "
            >
              <NumberTicker
                :value="detail.replenishment.suggested_replenishment_units"
                :prefix="(detail.replenishment.suggested_replenishment_units ?? 0) > 0 ? '+' : ''"
              />
            </div>
          </div>
        </div>
      </section>
    </div>

    <!-- BYOD 卖家经营 / 库存 CSV 导入弹窗 -->
    <transition name="backdrop-fade">
      <div
        v-if="showByodModal"
        @click.self="showByodModal = false"
        class="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/25 p-4 backdrop-blur-xs"
      >
        <div class="liquid-glass w-full max-w-xl rounded-[26px] p-6 space-y-5">
          <div class="flex items-center justify-between">
            <div>
              <h3 class="text-[17px] font-medium text-slate-950">导入经营 / 库存报表（BYOD）</h3>
              <p class="mt-0.5 text-[12.5px] text-slate-500">
                支持自动识别表头，严格校验日期与非负约束后幂等写入 MySQL
              </p>
            </div>
            <button
              type="button"
              @click="showByodModal = false"
              class="flex h-8 w-8 cursor-pointer items-center justify-center rounded-full bg-slate-900/[0.06] text-slate-500 hover:text-slate-900"
            >
              <X class="h-4 w-4" />
            </button>
          </div>

          <!-- 模板与 90 天演示数据下载 -->
          <div class="rounded-2xl bg-white/80 p-4 space-y-2.5 ring-1 ring-slate-900/[0.06]">
            <div class="text-[12.5px] font-medium text-slate-600">标准 CSV 模板 / 演示包下载</div>
            <div class="flex flex-wrap gap-2">
              <a
                :href="api.getCsvTemplateUrl('sales')"
                class="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1.5 text-[12px] font-medium text-slate-700 hover:bg-slate-200"
              >
                <Download class="h-3.5 w-3.5" /> 销量模板
              </a>
              <a
                :href="api.getCsvTemplateUrl('inventory')"
                class="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1.5 text-[12px] font-medium text-slate-700 hover:bg-slate-200"
              >
                <Download class="h-3.5 w-3.5" /> 库存模板
              </a>
              <a
                :href="api.getCsvTemplateUrl('demo_sales')"
                class="inline-flex items-center gap-1.5 rounded-full bg-[#0071E3]/[0.1] px-3 py-1.5 text-[12px] font-medium text-[#0071E3] hover:bg-[#0071E3] hover:text-white transition"
              >
                <FileSpreadsheet class="h-3.5 w-3.5" /> 90 天演示销量 CSV
              </a>
              <a
                :href="api.getCsvTemplateUrl('demo_inventory')"
                class="inline-flex items-center gap-1.5 rounded-full bg-[#0071E3]/[0.1] px-3 py-1.5 text-[12px] font-medium text-[#0071E3] hover:bg-[#0071E3] hover:text-white transition"
              >
                <FileSpreadsheet class="h-3.5 w-3.5" /> 演示库存 CSV
              </a>
            </div>
          </div>

          <!-- 类型选择与拖拽上传 -->
          <div class="flex items-center gap-3 text-[13px]">
            <span class="text-slate-500">报表类型：</span>
            <select
              v-model="byodType"
              class="rounded-full border border-slate-900/[0.1] bg-white/95 px-3.5 py-1.5 outline-none focus:border-[#0071E3]"
            >
              <option value="auto">自动识别表头</option>
              <option value="sales">卖家销量报表 (seller_join)</option>
              <option value="inventory">FBA 库存快照 (seller_inventory_fact)</option>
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
                : 'border-slate-900/[0.12] bg-white/75 hover:border-[#0071E3]/50'
            "
          >
            <input type="file" accept=".csv,text/csv" class="hidden" @change="handleFileChange" />
            <Upload class="h-7 w-7 text-[#0071E3] mb-2" />
            <div v-if="selectedFile" class="text-[14px] font-medium text-slate-900">
              {{ selectedFile.name }}
              <span class="ml-1 text-[12px] text-slate-400">
                ({{ (selectedFile.size / 1024).toFixed(1) }} KB)
              </span>
            </div>
            <div v-else class="text-[13.5px] text-slate-600">
              拖拽 CSV 到此处，或点击选择本地文件
            </div>
            <div class="mt-1 text-[11.5px] text-slate-400">
              销量必含：sku_id, metric_date, actual_sales_units ｜ 库存必含：sku_id, snapshot_at, on_hand_units, reserved_units
            </div>
          </label>

          <!-- 导入校验反馈 -->
          <div
            v-if="uploadError"
            class="rounded-2xl border border-[#E5484D]/25 bg-rose-50/75 px-4 py-3 text-[13px] text-rose-700"
          >
            {{ uploadError }}
          </div>

          <div
            v-if="uploadResult"
            class="rounded-2xl border px-4 py-3 text-[13px] space-y-1.5"
            :class="
              uploadResult.status === 'failed'
                ? 'border-[#E5484D]/25 bg-rose-50/75 text-rose-800'
                : 'border-emerald-200/80 bg-emerald-50/70 text-emerald-900'
            "
          >
            <div class="font-medium">{{ uploadResult.message }}</div>
            <div class="text-[12px] opacity-80 tabular-nums">
              收到 {{ uploadResult.rows_received }} 行 · 写入 {{ uploadResult.rows_written }} 行 · 跳过 {{ uploadResult.rows_skipped }} 行
            </div>
            <ul v-if="uploadResult.errors.length" class="list-disc pl-4 text-[12px] text-rose-700">
              <li v-for="(err, i) in uploadResult.errors" :key="i">{{ err }}</li>
            </ul>
          </div>

          <div class="flex justify-end gap-2.5">
            <button
              type="button"
              @click="showByodModal = false"
              class="cursor-pointer rounded-full bg-white/80 px-4 py-2 text-[13px] font-medium text-slate-600 ring-1 ring-slate-900/[0.08] hover:bg-white"
            >
              关闭
            </button>
            <button
              type="button"
              @click="submitByodUpload"
              :disabled="uploading || !selectedFile"
              class="apple-primary-btn cursor-pointer rounded-full px-5 py-2 text-[13px] font-medium disabled:opacity-50"
            >
              {{ uploading ? '校验导入中...' : '确认导入' }}
            </button>
          </div>
        </div>
      </div>
    </transition>
  </div>
</template>
