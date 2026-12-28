<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  AlertTriangle,
  ArrowUpRight,
  HelpCircle,
  RefreshCw,
  ShieldCheck,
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
  if (!provider) return '3C 独立站公开接口'
  if (provider === 'serpapi') return 'SerpAPI 实时通道'
  if (provider === 'rainforest') return 'Rainforest 实时通道'
  return '3C 独立站公开接口'
}

onMounted(loadData)
watch(() => copilot.dataVersion, loadData)
</script>

<template>
  <div class="space-y-6">
    <!-- 吸顶清爽顶栏 -->
    <header
      class="sticky top-0 z-20 -mx-2 flex flex-wrap items-center justify-between gap-4 rounded-b-2xl px-2 py-2.5 sticky-glass-bar"
    >
      <div class="flex items-baseline gap-3.5">
        <h1 class="page-heading">经营总览</h1>
        <span
          v-if="overview?.kpi.reference_date"
          class="rounded-full bg-white/90 px-3 py-0.5 text-[13px] font-medium text-slate-600 ring-1 ring-slate-900/[0.07] tabular-nums"
        >
          数据基准日 {{ overview.kpi.reference_date }}
        </span>
      </div>

      <div class="flex items-center gap-2.5">
        <button
          type="button"
          @click="loadData"
          :disabled="loading"
          title="刷新数据"
          class="flex h-10 w-10 cursor-pointer items-center justify-center rounded-full bg-white/95 text-slate-600 ring-1 ring-slate-900/[0.08] shadow-2xs transition hover:bg-white hover:text-slate-950 disabled:opacity-50"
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
      class="surface-card flex items-center justify-between gap-3 border-[#E5484D]/25 bg-rose-50/75 px-6 py-4 text-[14px] text-rose-700"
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
      <!-- Row 1: 4 张清晰 KPI 卡片 -->
      <section class="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-4">
        <!-- KPI 1 -->
        <div class="surface-card surface-card-interactive p-5.5">
          <div class="flex items-center justify-between">
            <span class="text-[14px] font-medium text-slate-600">可挽回退货损失</span>
            <div class="group relative">
              <HelpCircle class="h-4 w-4 text-slate-400 transition group-hover:text-slate-700 cursor-help" />
              <div
                class="pointer-events-none absolute right-0 top-6 z-30 w-68 rounded-2xl bg-[#0F172A]/95 p-3.5 text-[12.5px] leading-relaxed text-slate-100 opacity-0 shadow-xl backdrop-blur-md transition-opacity group-hover:opacity-100"
              >
                {{ overview.kpi.roi_assumption.basis_note }}
              </div>
            </div>
          </div>

          <div class="kpi-figure mt-3.5">
            <NumberTicker
              :value="overview.kpi.recoverable_return_loss_usd"
              prefix="$"
              :decimals="2"
            />
          </div>

          <div class="mt-3.5 flex items-center justify-between text-[13.5px]">
            <span
              v-if="overview.kpi.roi_calculable && overview.kpi.estimated_roi !== null"
              class="inline-flex items-center rounded-full bg-emerald-500/[0.11] px-2.5 py-0.5 font-semibold text-[#047857] tabular-nums"
            >
              预估 ROI +{{ (overview.kpi.estimated_roi * 100).toFixed(0) }}%
            </span>
            <span v-else class="text-slate-500">基于当前退货止损测算</span>
          </div>
        </div>

        <!-- KPI 2 -->
        <div
          role="button"
          tabindex="0"
          @click="router.push('/alerts')"
          @keydown.enter="router.push('/alerts')"
          class="surface-card surface-card-interactive cursor-pointer p-5.5"
        >
          <div class="flex items-center justify-between">
            <span class="text-[14px] font-medium text-slate-600">高危商品</span>
            <ArrowUpRight class="h-4 w-4 text-slate-400" />
          </div>

          <div class="kpi-figure mt-3.5">
            <NumberTicker :value="overview.kpi.high_risk_sku_count" />
          </div>

          <div class="mt-3.5 flex items-center gap-2 text-[13.5px] font-medium">
            <template v-if="overview.kpi.open_or_active_alerts > 0">
              <span class="h-2 w-2 rounded-full bg-[#E5484D] pulse-danger-dot"></span>
              <span class="text-[#C8282E] tabular-nums">
                {{ overview.kpi.open_or_active_alerts }} 条待处理告警
              </span>
            </template>
            <template v-else>
              <span class="h-2 w-2 rounded-full bg-[#10B981]"></span>
              <span class="text-[#047857]">当前告警均已响应</span>
            </template>
          </div>
        </div>

        <!-- KPI 3 -->
        <div
          role="button"
          tabindex="0"
          @click="router.push('/forecasts')"
          @keydown.enter="router.push('/forecasts')"
          class="surface-card surface-card-interactive cursor-pointer p-5.5"
        >
          <div class="flex items-center justify-between">
            <span class="text-[14px] font-medium text-slate-600">待补货 SKU</span>
            <ArrowUpRight class="h-4 w-4 text-slate-400" />
          </div>

          <div class="kpi-figure mt-3.5">
            <NumberTicker :value="overview.kpi.stockout_risk_sku_count" />
          </div>

          <div class="mt-3.5 text-[13.5px] text-slate-600 tabular-nums">
            {{ overview.kpi.open_ticket_count }} 张待处理工单 ·
            {{ overview.kpi.in_progress_ticket_count }} 张处理中
          </div>
        </div>

        <!-- KPI 4 -->
        <div class="surface-card surface-card-interactive p-5.5">
          <div class="flex items-center justify-between">
            <span class="text-[14px] font-medium text-slate-600">窗口综合差评率</span>
            <div class="group relative">
              <HelpCircle class="h-4 w-4 text-slate-400 transition group-hover:text-slate-700 cursor-help" />
              <div
                class="pointer-events-none absolute right-0 top-6 z-30 w-56 rounded-2xl bg-[#0F172A]/95 p-3.5 text-[12.5px] leading-relaxed text-slate-100 opacity-0 shadow-xl backdrop-blur-md transition-opacity group-hover:opacity-100"
              >
                差评 {{ overview.kpi.negative_reviews_window }} 条 / 有效评论
                {{ overview.kpi.total_reviews_window }} 条
              </div>
            </div>
          </div>

          <div class="kpi-figure mt-3.5">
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

          <div class="mt-3.5 flex items-center gap-2 text-[13.5px] text-slate-600 tabular-nums">
            <span class="font-medium text-amber-600">★ {{ overview.kpi.overall_avg_rating ?? '—' }}</span>
            <span class="text-slate-400">·</span>
            <span>{{ overview.kpi.negative_reviews_window }}/{{ overview.kpi.total_reviews_window }} 评</span>
          </div>
        </div>
      </section>

      <!-- Row 1.5: 实时竞品价格与促销监控摘要条 -->
      <section v-if="competitorSummary">
        <div
          role="button"
          tabindex="0"
          @click="router.push('/competitors')"
          @keydown.enter="router.push('/competitors')"
          class="surface-card surface-card-interactive group cursor-pointer px-6 py-4.5"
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
                    class="rounded-full bg-slate-900/[0.055] px-2.5 py-0.5 text-[12px] font-medium text-slate-600"
                  >
                    {{ providerLabel(competitorSummary.active_provider) }}
                  </span>
                </div>
                <p class="mt-0.5 text-[13px] text-slate-500 tabular-nums">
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
                <div class="text-[12.5px] text-slate-500">监控竞品</div>
                <div class="mt-0.5 text-[20px] font-semibold text-slate-900">
                  {{ competitorSummary.monitored_competitor_count }}
                  <span class="text-[12.5px] font-medium text-[#047857]">
                    ({{ competitorSummary.live_fact_count }} 实时)
                  </span>
                </div>
              </div>

              <div class="text-right tabular-nums">
                <div class="text-[12.5px] text-slate-500">低价威胁</div>
                <div
                  class="mt-0.5 text-[20px] font-semibold"
                  :class="
                    competitorSummary.below_our_price_count > 0
                      ? 'text-[#E5484D]'
                      : 'text-[#047857]'
                  "
                >
                  {{ competitorSummary.below_our_price_count }}
                </div>
              </div>

              <div class="text-right tabular-nums">
                <div class="text-[12.5px] text-slate-500">促销异动</div>
                <div class="mt-0.5 text-[20px] font-semibold text-[#D97706]">
                  {{ competitorSummary.promo_competitor_count }}
                </div>
              </div>

              <span
                class="inline-flex items-center gap-1 rounded-full bg-[#0071E3]/[0.1] px-4 py-2 text-[13.5px] font-medium text-[#0071E3] transition group-hover:bg-[#0071E3] group-hover:text-white"
              >
                <span>进入竞品台</span>
                <ArrowUpRight class="h-4 w-4" />
              </span>
            </div>
          </div>
        </div>
      </section>

      <!-- Row 2: 8:4 视觉主辅双栏（等高对齐） -->
      <section class="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <!-- 主视觉（占 8 列）：14 天销量预测主图 -->
        <div
          v-if="forecastDetail"
          class="surface-card p-6 xl:col-span-8 flex flex-col justify-between"
        >
          <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div class="flex flex-wrap items-baseline gap-2.5">
              <h2 class="card-heading">{{ cleanSkuTitle(forecastDetail.title) }}</h2>
              <span class="font-mono text-[13px] text-slate-500 tabular-nums">
                {{ forecastDetail.sku_id }}
              </span>
              <span
                v-if="forecastDetail.replenishment.days_of_supply !== null"
                class="rounded-full bg-amber-500/[0.12] px-2.5 py-0.5 text-[12.5px] font-medium text-[#B45309] tabular-nums"
              >
                预计可售 {{ forecastDetail.replenishment.days_of_supply }} 天
              </span>
              <div class="group relative">
                <HelpCircle class="h-4 w-4 text-slate-400 transition group-hover:text-slate-700 cursor-help" />
                <div
                  class="pointer-events-none absolute left-0 top-6 z-30 w-72 rounded-2xl bg-[#0F172A]/95 p-3.5 text-[12.5px] leading-relaxed text-slate-100 opacity-0 shadow-xl backdrop-blur-md transition-opacity group-hover:opacity-100"
                >
                  {{ forecastDetail.replenishment.calculation_note }}
                </div>
              </div>
            </div>

            <div class="flex items-center gap-3.5">
              <span
                v-if="forecastDetail.replenishment.suggested_replenishment_units"
                class="rounded-full bg-[#E5484D]/[0.1] px-3 py-1 text-[13px] font-semibold text-[#C8282E] tabular-nums"
              >
                建议补货 +{{ forecastDetail.replenishment.suggested_replenishment_units }} 件
              </span>
              <router-link
                to="/forecasts"
                class="inline-flex items-center gap-0.5 text-[13.5px] font-medium text-[#0071E3] hover:underline"
              >
                详细测算 <ArrowUpRight class="h-4 w-4" />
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

        <!-- 辅助行动区（占 4 列）：实时预警 + 底部状态平衡栏 -->
        <div class="surface-card p-6 xl:col-span-4 flex flex-col justify-between gap-4">
          <div class="space-y-4">
            <div class="flex items-center justify-between">
              <h2 class="card-heading">实时预警动态</h2>
              <router-link
                to="/alerts"
                class="inline-flex items-center gap-0.5 text-[13.5px] font-medium text-[#0071E3] hover:underline"
              >
                全部 <ArrowUpRight class="h-4 w-4" />
              </router-link>
            </div>

            <div v-if="overview.recent_alerts.length" class="space-y-3">
              <div
                v-for="alert in overview.recent_alerts"
                :key="alert.alert_id"
                @click="router.push({ path: '/alerts', query: { alert_id: alert.alert_id } })"
                class="cursor-pointer rounded-2xl border border-slate-900/[0.06] bg-[#F8FAFC] p-4 transition hover:border-[#0071E3]/35 hover:bg-white hover:shadow-xs"
              >
                <div class="flex items-center justify-between gap-2">
                  <div class="flex items-center gap-2 min-w-0">
                    <span
                      class="h-2 w-2 rounded-full shrink-0"
                      :class="
                        alert.status === 'resolved'
                          ? 'bg-[#10B981]'
                          : alert.severity === 'high'
                            ? 'bg-[#E5484D] pulse-danger-dot'
                            : 'bg-[#D97706]'
                      "
                    ></span>
                    <span class="text-[15px] font-semibold text-slate-900 truncate">
                      {{ cleanSkuTitle(alert.sku_title) }}
                    </span>
                    <span class="font-mono text-[12.5px] text-slate-500 shrink-0 tabular-nums">
                      {{ alert.sku_id }}
                    </span>
                  </div>
                  <span
                    class="text-[16px] font-semibold tabular-nums shrink-0"
                    :class="
                      alert.status === 'resolved'
                        ? 'text-slate-700'
                        : alert.severity === 'high'
                          ? 'text-[#E5484D]'
                          : 'text-[#D97706]'
                    "
                  >
                    {{ (alert.metric_value * 100).toFixed(1) }}%
                  </span>
                </div>

                <div class="mt-2.5 flex items-center justify-between gap-2">
                  <div class="flex items-center gap-2 min-w-0 text-[13px] text-slate-600">
                    <span class="truncate" :title="alert.top_defect_name_zh || ''">
                      {{ shortDefectLabel(alert.top_defect_name_zh) }}
                    </span>
                    <span
                      class="shrink-0 rounded-full px-2 py-0.5 text-[11.5px] font-medium"
                      :class="
                        alert.status === 'resolved'
                          ? 'bg-emerald-500/[0.1] text-[#047857]'
                          : 'bg-[#E5484D]/[0.1] text-[#C8282E]'
                      "
                    >
                      {{ alert.status_zh }}
                    </span>
                  </div>

                  <button
                    type="button"
                    @click.stop="
                      copilot.runAlertDiagnosis(
                        alert.alert_id,
                        `${alert.sku_id} ${cleanSkuTitle(alert.sku_title)}`,
                      )
                    "
                    class="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-full bg-[#0071E3]/[0.1] px-3 py-1 text-[12.5px] font-medium text-[#0071E3] transition hover:bg-[#0071E3] hover:text-white"
                  >
                    <Sparkles class="h-3.5 w-3.5" />
                    诊断
                  </button>
                </div>
              </div>
            </div>

            <div
              v-else
              class="flex flex-col items-center justify-center py-10 text-center text-[14px] text-slate-500 space-y-1.5"
            >
              <ShieldCheck class="h-7 w-7 text-emerald-500" />
              <span>当前商情平稳，无异常告警</span>
            </div>
          </div>

          <!-- 底部平衡脚栏：让左右两栏视觉稳健对齐 -->
          <div
            class="flex items-center justify-between rounded-xl bg-[#F8FAFC] px-4 py-3 text-[13px] text-slate-600 border border-slate-900/[0.05]"
          >
            <span>
              工单闭环：<strong>{{ overview.kpi.closed_ticket_count }}</strong> 已结 /
              <strong>{{ overview.kpi.open_ticket_count + overview.kpi.in_progress_ticket_count }}</strong> 跟进中
            </span>
            <router-link to="/tickets" class="font-medium text-[#0071E3] hover:underline">
              去工单台 →
            </router-link>
          </div>
        </div>
      </section>

      <!-- Row 3: 下方双栏（7:5 口碑榜单 + 缺陷分布） -->
      <section class="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <div class="surface-card p-6 xl:col-span-7 space-y-5">
          <div class="flex flex-wrap items-center justify-between gap-3">
            <h2 class="card-heading">口碑红黑榜</h2>

            <div class="inline-flex rounded-full bg-slate-900/[0.05] p-1 text-[13.5px]">
              <button
                type="button"
                @click="rankingTab = 'black'"
                class="cursor-pointer rounded-full px-4 py-1 font-medium transition-all"
                :class="
                  rankingTab === 'black'
                    ? 'bg-white text-slate-950 shadow-xs'
                    : 'text-slate-600 hover:text-slate-950'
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
                    : 'text-slate-600 hover:text-slate-950'
                "
              >
                稳健红榜
              </button>
            </div>
          </div>

          <div
            v-if="
              (rankingTab === 'black' ? overview.black_list_skus : overview.red_list_skus).length
            "
            class="overflow-x-auto"
          >
            <table class="w-full text-left">
              <thead>
                <tr class="border-b border-slate-100 text-[13px] font-semibold text-slate-500">
                  <th class="pb-3.5">商品</th>
                  <th class="pb-3.5 text-right">差评率</th>
                  <th class="pb-3.5 pl-6">核心归因</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100/80 text-[14.5px]">
                <tr
                  v-for="item in rankingTab === 'black'
                    ? overview.black_list_skus
                    : overview.red_list_skus"
                  :key="item.sku_id"
                  class="transition hover:bg-slate-50/80"
                >
                  <td class="py-3.5 pr-4">
                    <div class="flex items-baseline gap-2.5">
                      <span class="font-semibold text-slate-900">
                        {{ cleanSkuTitle(item.title) }}
                      </span>
                      <span class="font-mono text-[12.5px] text-slate-500 tabular-nums">
                        {{ item.sku_id }}
                      </span>
                    </div>
                  </td>
                  <td class="py-3.5 text-right tabular-nums font-semibold">
                    <span
                      :class="
                        (item.negative_rate ?? 0) >= 0.5
                          ? 'text-[#E5484D]'
                          : (item.negative_rate ?? 0) > 0
                            ? 'text-[#D97706]'
                            : 'text-[#047857]'
                      "
                    >
                      {{ fmtPct(item.negative_rate) }}
                    </span>
                  </td>
                  <td
                    class="py-3.5 pl-6 text-slate-700"
                    :title="item.primary_defect_zh || '无缺陷'"
                  >
                    {{ shortDefectLabel(item.primary_defect_zh) }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <div
            v-else
            class="flex flex-col items-center justify-center rounded-2xl border border-dashed border-slate-900/[0.08] bg-[#FAFBFD] py-12 text-center space-y-1.5"
          >
            <ShieldCheck class="h-7 w-7 text-emerald-500/80" />
            <div class="text-[14.5px] font-medium text-slate-700">
              {{
                rankingTab === 'black'
                  ? '当前基准日暂无高危风险黑榜商品'
                  : '当前基准日暂无稳健红榜商品记录'
              }}
            </div>
            <p class="text-[13px] text-slate-500">
              新评论批次入库分析后将自动更新 SKU 口碑排名
            </p>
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
