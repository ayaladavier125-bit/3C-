<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  AlertTriangle,
  ArrowUpRight,
  HelpCircle,
  RefreshCw,
  Sparkles,
  Tags,
} from 'lucide-vue-next'
import { api } from '@/api/client'
import ForecastChart from '@/components/ForecastChart.vue'
import DefectBarChart from '@/components/DefectBarChart.vue'
import NumberTicker from '@/components/NumberTicker.vue'
import { useCopilotStore } from '@/stores/copilot'
import { cleanSkuTitle, shortDefectLabel, shortTime } from '@/utils/format'
import type {
  CompetitorSummary,
  DashboardOverviewResponse,
  SkuForecastDetailResponse,
} from '@/types/api'

const router = useRouter()
const copilot = useCopilotStore()
const loading = ref(true)
const errorMsg = ref('')
const overview = ref<DashboardOverviewResponse | null>(null)
const forecastDetail = ref<SkuForecastDetailResponse | null>(null)
const competitorSummary = ref<CompetitorSummary | null>(null)
const rankingTab = ref<'black' | 'red'>('black')

async function loadData() {
  loading.value = true
  errorMsg.value = ''
  try {
    const [ov, fc, compSum] = await Promise.all([
      api.getDashboardOverview(),
      api.getSkuForecast('SIM-001').catch(() => null),
      api.getCompetitorSummary().catch(() => null),
    ])
    overview.value = ov
    forecastDetail.value = fc
    competitorSummary.value = compSum
    copilot.activeAlertCount = ov.kpi.open_or_active_alerts
  } catch (e: unknown) {
    errorMsg.value =
      e instanceof Error
        ? e.message
        : '无法连接后端服务，请确认后端与数据库已启动。'
  } finally {
    loading.value = false
  }
}

function fmtPct(v: number | null | undefined) {
  if (v === null || v === undefined) return '—'
  return `${(v * 100).toFixed(1)}%`
}

function providerLabel(provider: string | undefined) {
  if (!provider) return '独立站兜底'
  if (provider === 'serpapi') return 'SerpAPI 实时通道'
  if (provider === 'rainforest') return 'Rainforest 实时通道'
  return '3C 独立站公开接口'
}

onMounted(loadData)
watch(() => copilot.dataVersion, loadData)
</script>

<template>
  <div class="space-y-7">
    <!-- 极简清爽顶栏 -->
    <header class="flex flex-wrap items-center justify-between gap-4">
      <div class="flex items-baseline gap-4">
        <h1 class="page-heading">经营总览</h1>
        <span v-if="overview?.kpi.reference_date" class="text-[13px] text-slate-400 tabular-nums">
          {{ overview.kpi.reference_date }}
        </span>
      </div>

      <div class="flex items-center gap-3">
        <button
          type="button"
          @click="loadData"
          :disabled="loading"
          title="刷新数据"
          class="flex h-10 w-10 cursor-pointer items-center justify-center rounded-full bg-white/90 text-slate-600 ring-1 ring-slate-900/[0.07] shadow-2xs transition hover:bg-white hover:text-slate-950 disabled:opacity-50"
        >
          <RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" />
        </button>

        <button
          type="button"
          @click="copilot.toggleDrawer(true)"
          class="apple-primary-btn inline-flex h-10 cursor-pointer items-center gap-2 rounded-full px-5 text-[14px] font-medium"
        >
          <Sparkles class="h-4 w-4" />
          <span>AI 副驾驶</span>
        </button>
      </div>
    </header>

    <!-- 异常连接提示 -->
    <div
      v-if="errorMsg"
      class="surface-card flex items-center justify-between gap-3 border-[#E5484D]/25 bg-rose-50/70 px-6 py-4 text-[14px] text-rose-700"
    >
      <div class="flex items-center gap-2.5">
        <AlertTriangle class="h-4 w-4 shrink-0" />
        <span>{{ errorMsg }}</span>
      </div>
      <button
        type="button"
        @click="loadData"
        class="cursor-pointer rounded-full bg-[#E5484D] px-4 py-1.5 text-[13px] font-medium text-white"
      >
        重试
      </button>
    </div>

    <template v-if="overview">
      <!-- Row 1: 4 张 Mercury 轻字重大留白 KPI 卡片 -->
      <section class="grid grid-cols-1 gap-6 sm:grid-cols-2 xl:grid-cols-4">
        <!-- KPI 1 -->
        <div class="surface-card surface-card-interactive p-6">
          <div class="flex items-center justify-between">
            <span class="text-[14px] text-slate-500">可挽回损失</span>
            <div class="group relative">
              <HelpCircle class="h-4 w-4 text-slate-300 transition group-hover:text-slate-600 cursor-help" />
              <div
                class="pointer-events-none absolute right-0 top-6 z-30 w-64 rounded-2xl bg-[#0F172A]/94 p-3.5 text-[12px] leading-relaxed text-slate-100 opacity-0 shadow-xl backdrop-blur-md transition-opacity group-hover:opacity-100"
              >
                {{ overview.kpi.roi_assumption.basis_note }}
              </div>
            </div>
          </div>

          <div class="kpi-figure mt-4">
            <NumberTicker
              :value="overview.kpi.recoverable_return_loss_usd"
              prefix="$"
              :decimals="2"
            />
          </div>

          <div class="mt-4 flex items-center justify-between text-[13px]">
            <span
              v-if="overview.kpi.roi_calculable && overview.kpi.estimated_roi !== null"
              class="font-medium text-[#059669] tabular-nums"
            >
              +{{ (overview.kpi.estimated_roi * 100).toFixed(0) }}%
            </span>
          </div>
        </div>

        <!-- KPI 2 -->
        <div class="surface-card surface-card-interactive p-6">
          <div class="flex items-center justify-between">
            <span class="text-[14px] text-slate-500">高危商品</span>
            <router-link
              to="/alerts"
              class="inline-flex items-center text-[13px] text-slate-400 transition hover:text-[#0071E3]"
            >
              <ArrowUpRight class="h-4 w-4" />
            </router-link>
          </div>

          <div class="kpi-figure mt-4">
            <NumberTicker :value="overview.kpi.high_risk_sku_count" />
          </div>

          <div class="mt-4 flex items-center gap-2 text-[13px] text-[#E5484D]">
            <span class="h-2 w-2 rounded-full bg-[#E5484D] pulse-danger-dot"></span>
            <span class="tabular-nums">{{ overview.kpi.open_or_active_alerts }} 条告警</span>
          </div>
        </div>

        <!-- KPI 3 -->
        <div class="surface-card surface-card-interactive p-6">
          <div class="flex items-center justify-between">
            <span class="text-[14px] text-slate-500">待补货</span>
            <router-link
              to="/forecasts"
              class="inline-flex items-center text-[13px] text-slate-400 transition hover:text-[#0071E3]"
            >
              <ArrowUpRight class="h-4 w-4" />
            </router-link>
          </div>

          <div class="kpi-figure mt-4">
            <NumberTicker :value="overview.kpi.stockout_risk_sku_count" />
          </div>

          <div class="mt-4 text-[13px] text-slate-500 tabular-nums">
            {{ overview.kpi.open_ticket_count }} 个待办工单
          </div>
        </div>

        <!-- KPI 4 -->
        <div class="surface-card surface-card-interactive p-6">
          <div class="flex items-center justify-between">
            <span class="text-[14px] text-slate-500">当日差评率</span>
            <div class="group relative">
              <HelpCircle class="h-4 w-4 text-slate-300 transition group-hover:text-slate-600 cursor-help" />
              <div
                class="pointer-events-none absolute right-0 top-6 z-30 w-56 rounded-2xl bg-[#0F172A]/94 p-3.5 text-[12px] leading-relaxed text-slate-100 opacity-0 shadow-xl backdrop-blur-md transition-opacity group-hover:opacity-100"
              >
                差评 {{ overview.kpi.negative_reviews_window }} / 有效评论 {{ overview.kpi.total_reviews_window }}
              </div>
            </div>
          </div>

          <div class="kpi-figure mt-4">
            <NumberTicker
              :value="
                overview.kpi.overall_negative_rate !== null
                  ? overview.kpi.overall_negative_rate * 100
                  : null
              "
              :decimals="1"
              suffix="%"
            />
          </div>

          <div class="mt-4 text-[13px] text-slate-500 tabular-nums">
            ★ {{ overview.kpi.overall_avg_rating ?? '—' }}
          </div>
        </div>
      </section>

      <!-- Row 1.5: Phase 1 实时竞品价格与促销监控摘要卡片（整卡可点击跳转 /competitors） -->
      <section v-if="competitorSummary">
        <div
          role="button"
          tabindex="0"
          @click="router.push('/competitors')"
          @keydown.enter="router.push('/competitors')"
          class="surface-card surface-card-interactive group cursor-pointer px-6 py-5"
        >
          <div class="flex flex-wrap items-center justify-between gap-5">
            <div class="flex items-center gap-3.5">
              <div
                class="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-[#0071E3]/[0.09] text-[#0071E3] transition group-hover:bg-[#0071E3] group-hover:text-white"
              >
                <Tags class="h-5 w-5" />
              </div>
              <div>
                <div class="flex flex-wrap items-center gap-2.5">
                  <h2 class="card-heading">竞品价格与促销监控</h2>
                  <span
                    class="rounded-full bg-slate-900/[0.05] px-2.5 py-0.5 text-[11.5px] font-medium text-slate-500"
                  >
                    {{ providerLabel(competitorSummary.active_provider) }}
                  </span>
                </div>
                <p class="mt-0.5 text-[12.5px] text-slate-400 tabular-nums">
                  最近采集：{{
                    competitorSummary.latest_collected_at
                      ? shortTime(competitorSummary.latest_collected_at) + ' UTC'
                      : '待首次同步'
                  }}
                  · 覆盖 {{ competitorSummary.covered_sku_count }} 个重点 SKU
                </p>
              </div>
            </div>

            <div class="flex flex-wrap items-center gap-6 sm:gap-8">
              <div class="text-right tabular-nums">
                <div class="text-[12px] text-slate-400">监控竞品</div>
                <div class="mt-0.5 text-[20px] font-semibold text-slate-900">
                  {{ competitorSummary.monitored_competitor_count }}
                  <span class="text-[12px] font-normal text-[#059669]">
                    ({{ competitorSummary.live_fact_count }} 实时)
                  </span>
                </div>
              </div>

              <div class="text-right tabular-nums">
                <div class="text-[12px] text-slate-400">低价威胁</div>
                <div
                  class="mt-0.5 text-[20px] font-semibold"
                  :class="
                    competitorSummary.below_our_price_count > 0
                      ? 'text-[#E5484D]'
                      : 'text-[#059669]'
                  "
                >
                  {{ competitorSummary.below_our_price_count }}
                </div>
              </div>

              <div class="text-right tabular-nums">
                <div class="text-[12px] text-slate-400">促销异动</div>
                <div class="mt-0.5 text-[20px] font-semibold text-[#D97706]">
                  {{ competitorSummary.promo_competitor_count }}
                </div>
              </div>

              <span
                class="inline-flex items-center gap-1 rounded-full bg-[#0071E3]/[0.09] px-4 py-2 text-[13px] font-medium text-[#0071E3] transition group-hover:bg-[#0071E3] group-hover:text-white"
              >
                <span>查看竞品台</span>
                <ArrowUpRight class="h-4 w-4" />
              </span>
            </div>
          </div>
        </div>
      </section>

      <!-- Row 2: 黄金首屏 C 位（8:4 视觉主辅双栏） -->
      <section class="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <!-- 主视觉（占 8 列）：14 天销量预测主图 -->
        <div
          v-if="forecastDetail"
          class="surface-card p-6 xl:col-span-8 flex flex-col justify-between"
        >
          <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div class="flex items-baseline gap-2.5">
              <h2 class="card-heading">{{ cleanSkuTitle(forecastDetail.title) }}</h2>
              <span class="font-mono text-[12.5px] text-slate-400 tabular-nums">
                {{ forecastDetail.sku_id }}
              </span>
              <div class="group relative">
                <HelpCircle class="h-4 w-4 text-slate-300 transition group-hover:text-slate-600 cursor-help" />
                <div
                  class="pointer-events-none absolute left-0 top-6 z-30 w-72 rounded-2xl bg-[#0F172A]/94 p-3.5 text-[12px] leading-relaxed text-slate-100 opacity-0 shadow-xl backdrop-blur-md transition-opacity group-hover:opacity-100"
                >
                  {{ forecastDetail.replenishment.calculation_note }}
                </div>
              </div>
            </div>

            <div class="flex items-center gap-4">
              <span
                v-if="forecastDetail.replenishment.suggested_replenishment_units"
                class="rounded-full bg-[#E5484D]/[0.09] px-3 py-1 text-[13px] font-medium text-[#E5484D] tabular-nums"
              >
                +{{ forecastDetail.replenishment.suggested_replenishment_units }} 件
              </span>
              <router-link
                to="/forecasts"
                class="inline-flex items-center gap-0.5 text-[13px] font-medium text-[#0071E3] hover:underline"
              >
                详细 <ArrowUpRight class="h-3.5 w-3.5" />
              </router-link>
            </div>
          </div>

          <ForecastChart
            :history-points="forecastDetail.history_points"
            :forecast-points="forecastDetail.forecast_points"
            :safety-stock="forecastDetail.replenishment.safety_stock_units"
            height="310px"
          />
        </div>

        <!-- 辅助行动区（占 4 列）：极简实时预警 -->
        <div class="surface-card p-6 xl:col-span-4 flex flex-col">
          <div class="mb-5 flex items-center justify-between">
            <h2 class="card-heading">实时预警</h2>
            <router-link
              to="/alerts"
              class="inline-flex items-center gap-0.5 text-[13px] text-slate-400 transition hover:text-[#0071E3]"
            >
              全部 <ArrowUpRight class="h-3.5 w-3.5" />
            </router-link>
          </div>

          <div v-if="overview.recent_alerts.length" class="space-y-3.5 flex-1">
            <div
              v-for="alert in overview.recent_alerts"
              :key="alert.alert_id"
              class="rounded-2xl border border-slate-900/[0.05] bg-[#F8F9FB] p-4 transition hover:bg-white hover:shadow-[0_10px_24px_-12px_rgba(15,23,42,0.12)]"
            >
              <div class="flex items-center justify-between gap-2">
                <div class="flex items-center gap-2 min-w-0">
                  <span
                    class="h-2 w-2 rounded-full shrink-0"
                    :class="
                      alert.severity === 'high'
                        ? 'bg-[#E5484D] pulse-danger-dot'
                        : 'bg-[#D97706]'
                    "
                  ></span>
                  <span class="text-[14px] font-medium text-slate-900 truncate">
                    {{ cleanSkuTitle(alert.sku_title) }}
                  </span>
                  <span class="font-mono text-[12px] text-slate-400 shrink-0 tabular-nums">
                    {{ alert.sku_id }}
                  </span>
                </div>
                <span
                  class="text-[15px] font-medium tabular-nums shrink-0"
                  :class="alert.severity === 'high' ? 'text-[#E5484D]' : 'text-[#D97706]'"
                >
                  {{ (alert.metric_value * 100).toFixed(1) }}%
                </span>
              </div>

              <div class="mt-3 flex items-center justify-between gap-2">
                <span
                  class="text-[13px] text-slate-500 truncate"
                  :title="alert.top_defect_name_zh || ''"
                >
                  {{ shortDefectLabel(alert.top_defect_name_zh) }}
                </span>
                <button
                  type="button"
                  @click="
                    copilot.runAlertDiagnosis(
                      alert.alert_id,
                      `${alert.sku_id} ${cleanSkuTitle(alert.sku_title)}`,
                    )
                  "
                  class="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-full bg-[#0071E3]/[0.09] px-3.5 py-1 text-[12.5px] font-medium text-[#0071E3] transition hover:bg-[#0071E3] hover:text-white"
                >
                  <Sparkles class="h-3.5 w-3.5" />
                  诊断
                </button>
              </div>
            </div>
          </div>

          <div
            v-else
            class="flex flex-1 items-center justify-center py-10 text-[14px] text-slate-400"
          >
            当前商情平稳
          </div>
        </div>
      </section>

      <!-- Row 3: 下方双栏（7:5 精简 3 列榜单 + 缺陷分布） -->
      <section class="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div class="surface-card p-6 xl:col-span-7 space-y-5">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <h2 class="card-heading">口碑榜单</h2>

            <div class="inline-flex rounded-full bg-slate-900/[0.045] p-1 text-[13px]">
              <button
                type="button"
                @click="rankingTab = 'black'"
                class="cursor-pointer rounded-full px-4 py-1 font-medium transition-all"
                :class="
                  rankingTab === 'black'
                    ? 'bg-white text-slate-950 shadow-xs'
                    : 'text-slate-500 hover:text-slate-900'
                "
              >
                风险黑榜
              </button>
              <button
                type="button"
                @click="rankingTab = 'red'"
                class="cursor-pointer rounded-full px-4 py-1 font-medium transition-all"
                :class="
                  rankingTab === 'red'
                    ? 'bg-white text-slate-950 shadow-xs'
                    : 'text-slate-500 hover:text-slate-900'
                "
              >
                稳健红榜
              </button>
            </div>
          </div>

          <div class="overflow-x-auto">
            <table class="w-full text-left">
              <thead>
                <tr class="border-b border-slate-100 text-[12.5px] font-medium text-slate-400">
                  <th class="pb-3.5">商品</th>
                  <th class="pb-3.5 text-right">差评率</th>
                  <th class="pb-3.5 pl-6">主因</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100/80 text-[14px]">
                <tr
                  v-for="item in rankingTab === 'black'
                    ? overview.black_list_skus
                    : overview.red_list_skus"
                  :key="item.sku_id"
                  class="transition hover:bg-slate-50/70"
                >
                  <td class="py-4 pr-4">
                    <div class="flex items-baseline gap-2.5">
                      <span class="font-medium text-slate-900">
                        {{ cleanSkuTitle(item.title) }}
                      </span>
                      <span class="font-mono text-[12px] text-slate-400 tabular-nums">
                        {{ item.sku_id }}
                      </span>
                    </div>
                  </td>
                  <td class="py-4 text-right tabular-nums font-medium">
                    <span
                      :class="
                        (item.negative_rate ?? 0) >= 0.5
                          ? 'text-[#E5484D]'
                          : (item.negative_rate ?? 0) > 0
                            ? 'text-[#D97706]'
                            : 'text-[#10B981]'
                      "
                    >
                      {{ fmtPct(item.negative_rate) }}
                    </span>
                  </td>
                  <td
                    class="py-4 pl-6 text-slate-600"
                    :title="item.primary_defect_zh || '无缺陷'"
                  >
                    {{ shortDefectLabel(item.primary_defect_zh) }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div class="surface-card p-6 xl:col-span-5 space-y-5">
          <h2 class="card-heading">缺陷归因分布</h2>
          <DefectBarChart :items="overview.defect_breakdown" />
        </div>
      </section>
    </template>
  </div>
</template>
