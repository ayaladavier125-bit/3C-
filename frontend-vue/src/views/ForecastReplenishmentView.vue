<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { CheckCircle2, HelpCircle, PackagePlus } from 'lucide-vue-next'
import { api } from '@/api/client'
import ForecastChart from '@/components/ForecastChart.vue'
import NumberTicker from '@/components/NumberTicker.vue'
import { useCopilotStore } from '@/stores/copilot'
import { cleanSkuTitle } from '@/utils/format'
import type { ReplenishmentItem, SkuForecastDetailResponse } from '@/types/api'

const copilot = useCopilotStore()
const items = ref<ReplenishmentItem[]>([])
const onlyWithData = ref(true)
const selectedSkuId = ref('')
const detail = ref<SkuForecastDetailResponse | null>(null)
const creatingTicket = ref(false)
const ticketCreatedMsg = ref('')

async function loadList() {
  items.value = await api.getReplenishmentList(onlyWithData.value)
  if (
    items.value.length &&
    (!selectedSkuId.value || !items.value.some((x) => x.sku_id === selectedSkuId.value))
  ) {
    await selectSku(items.value[0].sku_id)
  }
}

async function selectSku(skuId: string) {
  selectedSkuId.value = skuId
  ticketCreatedMsg.value = ''
  detail.value = await api.getSkuForecast(skuId)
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
      agent_model_version: 'replenishment-calculator-v1.0',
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
            class="pointer-events-none absolute left-0 top-6 z-30 w-72 rounded-2xl bg-[#0F172A]/94 p-3.5 text-[12px] leading-relaxed text-slate-100 opacity-0 shadow-xl backdrop-blur-md transition-opacity group-hover:opacity-100"
          >
            目标库存 = 保护期预测需求 + 安全库存；库存位置 = 可用库存 + 在途库存。
          </div>
        </div>
      </div>

      <label class="inline-flex h-10 cursor-pointer items-center gap-2 rounded-full bg-white/90 px-4 text-[13px] font-medium text-slate-600 ring-1 ring-slate-900/[0.07]">
        <input v-model="onlyWithData" @change="loadList" type="checkbox" class="accent-[#0071E3]" />
        <span>仅看有效预测商品</span>
      </label>
    </header>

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
            <div class="flex items-baseline gap-2.5">
              <h2 class="text-[18px] font-medium text-slate-950">
                {{ cleanSkuTitle(detail.title) }}
              </h2>
              <span class="font-mono text-[13px] text-slate-400 tabular-nums">
                {{ detail.sku_id }}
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

        <!-- 4 张极简精算卡（次要明细收进悬浮提示） -->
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
  </div>
</template>
