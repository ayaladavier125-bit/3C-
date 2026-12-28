<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Filter,
  Flame,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Tags,
  TrendingDown,
} from 'lucide-vue-next'
import { api } from '@/api/client'
import NumberTicker from '@/components/NumberTicker.vue'
import { useCopilotStore } from '@/stores/copilot'
import { cleanSkuTitle, shortTime } from '@/utils/format'
import type {
  CompetitorListResponse,
  CompetitorMonitorItem,
  CompetitorSummary,
  CompetitorSyncResponse,
} from '@/types/api'

const copilot = useCopilotStore()
const loading = ref(true)
const syncing = ref(false)
const errorMsg = ref('')
const syncFeedback = ref<CompetitorSyncResponse | null>(null)
const showWarnings = ref(false)

const summary = ref<CompetitorSummary | null>(null)
const listResp = ref<CompetitorListResponse | null>(null)
const allItems = ref<CompetitorMonitorItem[]>([])

// 筛选条件
const selectedSku = ref<string>('')
const dataSourceFilter = ref<'' | 'collector_fact' | 'mock_seed'>('')
const onlyPromo = ref(false)
const onlyBelowOurPrice = ref(false)

// ECharts 实例
const chartEl = ref<HTMLDivElement | null>(null)
let chartInstance: echarts.ECharts | null = null

const items = computed(() => listResp.value?.items ?? [])

const skuOptions = computed(() => {
  const map = new Map<string, string>()
  for (const it of allItems.value) {
    if (!map.has(it.sku_id)) {
      map.set(it.sku_id, `${it.sku_id} · ${cleanSkuTitle(it.sku_title)}`)
    }
  }
  return Array.from(map.entries())
    .sort((a, b) => a[0].localeCompare(b[0]))
    .map(([value, label]) => ({ value, label }))
})

const chartData = computed(() => {
  const grouped = new Map<
    string,
    { skuId: string; title: string; ourPrice: number | null; compPrices: number[] }
  >()
  for (const it of items.value) {
    const usdPrice =
      it.converted_amount !== null && (it.converted_currency || 'USD') === 'USD'
        ? it.converted_amount
        : it.original_currency === 'USD'
          ? it.price_amount
          : null
    if (usdPrice === null) continue
    let entry = grouped.get(it.sku_id)
    if (!entry) {
      entry = {
        skuId: it.sku_id,
        title: cleanSkuTitle(it.sku_title),
        ourPrice: it.our_reference_price,
        compPrices: [],
      }
      grouped.set(it.sku_id, entry)
    }
    entry.compPrices.push(usdPrice)
  }

  return Array.from(grouped.values())
    .sort((a, b) => a.skuId.localeCompare(b.skuId))
    .map((g) => {
      const minComp = Math.min(...g.compPrices)
      const avgComp = g.compPrices.reduce((s, v) => s + v, 0) / g.compPrices.length
      return {
        label: `${g.skuId}\n${g.title.slice(0, 8)}`,
        skuId: g.skuId,
        title: g.title,
        ourPrice: g.ourPrice !== null ? Number(g.ourPrice.toFixed(2)) : null,
        minComp: Number(minComp.toFixed(2)),
        avgComp: Number(avgComp.toFixed(2)),
        count: g.compPrices.length,
      }
    })
})

async function loadData(refreshOptions = false) {
  loading.value = true
  errorMsg.value = ''
  try {
    const params: {
      sku_id?: string
      only_promo?: boolean
      data_source?: 'collector_fact' | 'mock_seed'
      only_below_our_price?: boolean
    } = {}
    if (selectedSku.value) params.sku_id = selectedSku.value
    if (onlyPromo.value) params.only_promo = true
    if (dataSourceFilter.value) params.data_source = dataSourceFilter.value
    if (onlyBelowOurPrice.value) params.only_below_our_price = true

    const reqs: [
      Promise<CompetitorSummary>,
      Promise<CompetitorListResponse>,
      Promise<CompetitorListResponse | null>,
    ] = [
      api.getCompetitorSummary(),
      api.getCompetitors(params),
      refreshOptions ? api.getCompetitors() : Promise.resolve(null),
    ]
    const [sumRes, listRes, fullRes] = await Promise.all(reqs)
    summary.value = sumRes
    listResp.value = listRes
    if (fullRes) {
      allItems.value = fullRes.items
    } else if (!allItems.value.length) {
      allItems.value = listRes.items
    }
    await nextTick()
    renderChart()
  } catch (e: unknown) {
    errorMsg.value =
      e instanceof Error ? e.message : '加载竞品数据失败，请检查后端服务状态。'
  } finally {
    loading.value = false
  }
}

async function handleSync() {
  if (syncing.value) return
  syncing.value = true
  errorMsg.value = ''
  showWarnings.value = false
  try {
    const res = await api.syncCompetitors({
      sku_ids: selectedSku.value ? [selectedSku.value] : undefined,
      provider: 'auto',
      max_items_per_sku: 3,
      async_mode: false,
    })
    syncFeedback.value = res
    await loadData(true)
  } catch (e: unknown) {
    errorMsg.value =
      e instanceof Error
        ? `同步请求异常：${e.message}（历史快照未受影响）`
        : '同步请求异常，现有历史快照已保留。'
  } finally {
    syncing.value = false
  }
}

function renderChart() {
  if (!chartEl.value) return
  if (!chartInstance) {
    chartInstance = echarts.init(chartEl.value)
  }

  const rows = chartData.value
  if (!rows.length) {
    chartInstance.clear()
    return
  }

  const option: echarts.EChartsOption = {
    animationDuration: 550,
    animationEasing: 'cubicOut',
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      backgroundColor: 'rgba(255, 255, 255, 0.94)',
      borderColor: 'rgba(15, 23, 42, 0.08)',
      borderWidth: 1,
      padding: [10, 14],
      extraCssText:
        'backdrop-filter: blur(16px); border-radius: 14px; box-shadow: 0 14px 32px -8px rgba(15, 23, 42, 0.16);',
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : []
        if (!list.length) return ''
        const idx = list[0].dataIndex as number
        const row = rows[idx]
        if (!row) return ''
        const diff =
          row.ourPrice !== null ? Number((row.minComp - row.ourPrice).toFixed(2)) : null
        const diffHtml =
          diff !== null
            ? `<div style="margin-top:6px;padding-top:6px;border-top:1px solid rgba(15,23,42,0.06);display:flex;justify-content:space-between;gap:14px;font-size:12px;color:${diff < 0 ? '#e5484d' : '#047857'};">
                <span>最低竞品价差</span>
                <strong>${diff > 0 ? '+' : ''}$${diff.toFixed(2)}</strong>
              </div>`
            : ''
        return `
          <div style="font-size:13px;font-weight:600;color:#0f172a;margin-bottom:6px;">${row.skuId} · ${row.title} <span style="color:#64748b;font-weight:400;">(${row.count}个竞品)</span></div>
          <div style="display:flex;justify-content:space-between;gap:16px;font-size:12.5px;color:#0f172a;">
            <span>我方参考价</span><strong>${row.ourPrice !== null ? '$' + row.ourPrice.toFixed(2) : '—'}</strong>
          </div>
          <div style="display:flex;justify-content:space-between;gap:16px;font-size:12.5px;color:#0f172a;margin-top:3px;">
            <span>竞品最低价 (USD)</span><strong style="color:#e5484d;">$${row.minComp.toFixed(2)}</strong>
          </div>
          <div style="display:flex;justify-content:space-between;gap:16px;font-size:12.5px;color:#0f172a;margin-top:3px;">
            <span>竞品均价 (USD)</span><strong style="color:#0071e3;">$${row.avgComp.toFixed(2)}</strong>
          </div>
          ${diffHtml}
        `
      },
    },
    legend: {
      top: 0,
      right: 4,
      itemWidth: 10,
      itemHeight: 10,
      itemGap: 18,
      icon: 'roundRect',
      textStyle: { color: '#475569', fontSize: 12.5 },
      data: ['我方参考价 (USD)', '竞品最低折算价 (USD)', '竞品平均折算价 (USD)'],
    },
    grid: { left: 52, right: 20, top: 42, bottom: 44 },
    xAxis: {
      type: 'category',
      data: rows.map((r) => r.label),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#475569', fontSize: 12, lineHeight: 17, interval: 0 },
    },
    yAxis: {
      type: 'value',
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: '#eef1f5', width: 1 } },
      axisLabel: { color: '#64748b', fontSize: 12, formatter: '${value}' },
    },
    series: [
      {
        name: '我方参考价 (USD)',
        type: 'bar',
        barMaxWidth: 26,
        barGap: '18%',
        itemStyle: { color: '#0f172a', borderRadius: [8, 8, 2, 2] },
        data: rows.map((r) => r.ourPrice),
      },
      {
        name: '竞品最低折算价 (USD)',
        type: 'bar',
        barMaxWidth: 26,
        itemStyle: { color: '#e5484d', borderRadius: [8, 8, 2, 2] },
        data: rows.map((r) => r.minComp),
      },
      {
        name: '竞品平均折算价 (USD)',
        type: 'bar',
        barMaxWidth: 26,
        itemStyle: { color: '#0071e3', borderRadius: [8, 8, 2, 2] },
        data: rows.map((r) => r.avgComp),
      },
    ],
  }

  chartInstance.setOption(option, true)
}

function handleResize() {
  chartInstance?.resize()
}

function formatMoney(amount: number | null | undefined, currency = 'USD') {
  if (amount === null || amount === undefined) return '—'
  const sym =
    currency === 'USD'
      ? '$'
      : currency === 'EUR'
        ? '€'
        : currency === 'JPY'
          ? '¥'
          : `${currency} `
  return `${sym}${amount.toFixed(2)}`
}

function siteLabel(site: string) {
  const map: Record<string, string> = {
    amazon_us_serpapi: 'Amazon US · SerpAPI',
    amazon_us_rainforest: 'Amazon US · Rainforest',
    ugreen_dtc: 'UGREEN 官网',
    baseus_dtc: 'Baseus 官网',
    soundcore_dtc: 'Soundcore 官网',
    aukey_dtc: 'AUKEY 官网',
    sharge_dtc: 'SHARGE 官网',
    spigen_dtc: 'Spigen 官网',
    satechi_dtc: 'Satechi 官网',
    demo_shop: '演示基线站',
  }
  return map[site] || site
}

function providerLabel(provider: string | undefined) {
  if (!provider) return '3C 独立站公开接口'
  if (provider === 'serpapi') return 'SerpAPI Amazon'
  if (provider === 'rainforest') return 'Rainforest API'
  return '3C 独立站公开接口'
}

function isRealExternalUrl(url: string) {
  return Boolean(url && /^https?:\/\//i.test(url) && !url.includes('example.invalid'))
}

watch([selectedSku, dataSourceFilter, onlyPromo, onlyBelowOurPrice], () => {
  loadData(false)
})

onMounted(() => {
  loadData(true)
  window.addEventListener('resize', handleResize)
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  chartInstance?.dispose()
})
</script>

<template>
  <div class="space-y-5">
    <!-- 顶栏：标题 + 最近采集时间 + 立即同步按钮 -->
    <header class="flex flex-wrap items-center justify-between gap-4">
      <div class="space-y-1">
        <div class="flex flex-wrap items-center gap-3">
          <h1 class="page-heading">竞品价格与促销监控</h1>
          <span
            v-if="summary"
            class="inline-flex items-center gap-1.5 rounded-full bg-white/95 px-3 py-1 text-[12.5px] font-medium text-slate-700 ring-1 ring-slate-900/[0.08]"
          >
            <Tags class="h-3.5 w-3.5 text-[#0071E3]" />
            {{ providerLabel(summary.active_provider) }}
          </span>
        </div>
        <p class="text-[13.5px] text-slate-600 tabular-nums">
          最近采集快照：
          <span class="font-semibold text-slate-800">
            {{
              summary?.latest_collected_at
                ? shortTime(summary.latest_collected_at) + ' UTC'
                : '尚无采集记录'
            }}
          </span>
          · 支持多币种自动折算美元（USD）与直达外部商品页核验
        </p>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <button
          type="button"
          @click="loadData(true)"
          :disabled="loading || syncing"
          title="刷新当前快照"
          class="flex h-10 w-10 cursor-pointer items-center justify-center rounded-full bg-white/95 text-slate-600 ring-1 ring-slate-900/[0.08] shadow-2xs transition hover:bg-white hover:text-slate-950 disabled:opacity-50"
        >
          <RefreshCw class="h-4 w-4" :class="{ 'animate-spin': loading }" />
        </button>

        <button
          type="button"
          @click="handleSync"
          :disabled="syncing"
          class="apple-primary-btn inline-flex h-10 cursor-pointer items-center gap-2 rounded-full px-5 text-[14px] font-medium disabled:opacity-60"
        >
          <RefreshCw class="h-4 w-4" :class="{ 'animate-spin': syncing }" />
          <span>{{ syncing ? '正在拉取最新竞品...' : '立即同步最新竞品' }}</span>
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

    <!-- 错误提示 -->
    <div
      v-if="errorMsg"
      class="surface-card flex items-center justify-between gap-3 border-[#E5484D]/25 bg-rose-50/80 px-6 py-4 text-[14px] text-rose-700"
    >
      <div class="flex items-center gap-2.5">
        <AlertTriangle class="h-4 w-4 shrink-0" />
        <span>{{ errorMsg }}</span>
      </div>
      <button
        type="button"
        @click="loadData(true)"
        class="cursor-pointer rounded-full bg-[#E5484D] px-4 py-1.5 text-[13px] font-medium text-white"
      >
        重试
      </button>
    </div>

    <!-- 同步结果提示条 -->
    <div
      v-if="syncFeedback"
      class="surface-card px-6 py-4 text-[13.5px]"
      :class="
        syncFeedback.status === 'failed'
          ? 'border-[#D97706]/30 bg-amber-50/75 text-amber-950'
          : 'border-[#10B981]/25 bg-emerald-50/70 text-emerald-950'
      "
    >
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2.5">
          <AlertTriangle
            v-if="syncFeedback.status === 'failed'"
            class="h-4 w-4 shrink-0 text-[#D97706]"
          />
          <CheckCircle2 v-else class="h-4 w-4 shrink-0 text-[#059669]" />
          <span class="font-medium">{{ syncFeedback.message }}</span>
          <span class="text-[12.5px] opacity-80 tabular-nums">
            （库内总快照 {{ syncFeedback.existing_snapshot_count }} 条）
          </span>
        </div>

        <button
          v-if="syncFeedback.warnings.length"
          type="button"
          @click="showWarnings = !showWarnings"
          class="cursor-pointer text-[13px] font-medium underline underline-offset-2 opacity-85 hover:opacity-100"
        >
          {{ showWarnings ? '收起兜底日志' : `查看 ${syncFeedback.warnings.length} 条兜底日志` }}
        </button>
      </div>

      <ul
        v-if="showWarnings && syncFeedback.warnings.length"
        class="mt-3 space-y-1 border-t border-slate-900/[0.08] pt-2.5 text-[12.5px] opacity-85"
      >
        <li v-for="(w, i) in syncFeedback.warnings" :key="i">• {{ w }}</li>
      </ul>
    </div>

    <!-- KPI 摘要卡片行 -->
    <section v-if="summary" class="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-4">
      <div class="surface-card p-5">
        <span class="text-[14px] font-medium text-slate-600">监控竞品数</span>
        <div class="kpi-figure mt-3">
          <NumberTicker :value="summary.monitored_competitor_count" />
        </div>
        <div class="mt-3 text-[13px] text-slate-500 tabular-nums">
          覆盖 {{ summary.covered_sku_count }} 个重点 SKU
        </div>
      </div>

      <div class="surface-card p-5">
        <div class="flex items-center justify-between">
          <span class="text-[14px] font-medium text-slate-600">低价威胁竞品</span>
          <ShieldAlert class="h-4.5 w-4.5 text-[#E5484D]" />
        </div>
        <div class="kpi-figure mt-3 text-[#E5484D]">
          <NumberTicker :value="summary.below_our_price_count" />
        </div>
        <div class="mt-3 text-[13px] text-slate-500">折算美元低于我方参考价</div>
      </div>

      <div class="surface-card p-5">
        <div class="flex items-center justify-between">
          <span class="text-[14px] font-medium text-slate-600">含促销 / 折扣活动</span>
          <Flame class="h-4.5 w-4.5 text-[#D97706]" />
        </div>
        <div class="kpi-figure mt-3">
          <NumberTicker :value="summary.promo_competitor_count" />
        </div>
        <div class="mt-3 text-[13px] text-slate-500">含划线折扣或 Coupon / Deal 标识</div>
      </div>

      <div class="surface-card p-5">
        <div class="flex items-center justify-between">
          <span class="text-[14px] font-medium text-slate-600">实时采集条目</span>
          <TrendingDown class="h-4.5 w-4.5 text-[#059669]" />
        </div>
        <div class="kpi-figure mt-3 text-[#047857]">
          <NumberTicker :value="summary.live_fact_count" />
        </div>
        <div class="mt-3 text-[13px] text-slate-500 tabular-nums">
          基线对照样本 {{ summary.mock_seed_count }} 条
        </div>
      </div>
    </section>

    <!-- 吸顶筛选栏（页面向下浏览百条竞品时保持固定！） -->
    <section
      class="sticky top-2 z-20 flex flex-wrap items-center justify-between gap-3.5 rounded-[20px] border border-slate-900/[0.08] bg-white/92 px-5 py-3.5 shadow-[0_10px_28px_-14px_rgba(15,23,42,0.12)] backdrop-blur-xl"
    >
      <div class="flex flex-wrap items-center gap-3">
        <span class="inline-flex items-center gap-1.5 text-[13.5px] font-medium text-slate-600">
          <Filter class="h-4 w-4" />
          筛选
        </span>

        <select
          v-model="selectedSku"
          class="h-9 rounded-full border border-slate-900/[0.1] bg-[#F8FAFC] px-3.5 text-[13.5px] font-medium text-slate-800 outline-none focus:border-[#0071E3]"
        >
          <option value="">全部关联 SKU</option>
          <option v-for="opt in skuOptions" :key="opt.value" :value="opt.value">
            {{ opt.label }}
          </option>
        </select>

        <div class="inline-flex rounded-full bg-slate-900/[0.05] p-0.5 text-[13px]">
          <button
            type="button"
            @click="dataSourceFilter = ''"
            class="cursor-pointer rounded-full px-3.5 py-1 font-medium transition-all"
            :class="
              dataSourceFilter === ''
                ? 'bg-white text-slate-950 shadow-2xs'
                : 'text-slate-600 hover:text-slate-950'
            "
          >
            全部来源
          </button>
          <button
            type="button"
            @click="dataSourceFilter = 'collector_fact'"
            class="cursor-pointer rounded-full px-3.5 py-1 font-medium transition-all"
            :class="
              dataSourceFilter === 'collector_fact'
                ? 'bg-white text-[#047857] shadow-2xs'
                : 'text-slate-600 hover:text-slate-950'
            "
          >
            实时采集
          </button>
          <button
            type="button"
            @click="dataSourceFilter = 'mock_seed'"
            class="cursor-pointer rounded-full px-3.5 py-1 font-medium transition-all"
            :class="
              dataSourceFilter === 'mock_seed'
                ? 'bg-white text-slate-950 shadow-2xs'
                : 'text-slate-600 hover:text-slate-950'
            "
          >
            基线数据
          </button>
        </div>
      </div>

      <div class="flex flex-wrap items-center gap-2.5">
        <button
          type="button"
          @click="onlyPromo = !onlyPromo"
          class="cursor-pointer rounded-full px-3.5 py-1.5 text-[13px] font-medium transition"
          :class="
            onlyPromo
              ? 'bg-[#D97706] text-white shadow-xs'
              : 'bg-slate-900/[0.05] text-slate-700 hover:bg-slate-900/[0.09]'
          "
        >
          仅看促销活动
        </button>

        <button
          type="button"
          @click="onlyBelowOurPrice = !onlyBelowOurPrice"
          class="cursor-pointer rounded-full px-3.5 py-1.5 text-[13px] font-medium transition"
          :class="
            onlyBelowOurPrice
              ? 'bg-[#E5484D] text-white shadow-xs'
              : 'bg-slate-900/[0.05] text-slate-700 hover:bg-slate-900/[0.09]'
          "
        >
          仅看低价威胁
        </button>
      </div>
    </section>

    <!-- 中部：我方参考价 vs 竞品 USD 折算价对比柱状图 -->
    <section class="surface-card p-6">
      <div class="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 class="card-heading">我方参考价 vs 竞品 USD 折算价对比</h2>
          <p class="mt-0.5 text-[13px] text-slate-500">
            基于当前筛选范围内各 SKU 的最新竞品折算价（USD），快速识别价格倒挂风险
          </p>
        </div>
        <span class="text-[13px] font-medium text-slate-500 tabular-nums">
          展示 {{ chartData.length }} 个 SKU 对比组
        </span>
      </div>

      <div
        v-show="chartData.length > 0"
        ref="chartEl"
        class="w-full"
        style="height: 290px"
      ></div>
      <div
        v-if="!chartData.length && !loading"
        class="flex h-[200px] items-center justify-center text-[14.5px] text-slate-500"
      >
        当前筛选条件下暂无可对比的 USD 折算价格数据
      </div>
    </section>

    <!-- 下部：表头吸顶竞品明细表 -->
    <section class="surface-card overflow-hidden">
      <div
        class="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-6 py-4"
      >
        <h2 class="card-heading">竞品价格与促销明细</h2>
        <span class="text-[13.5px] font-medium text-slate-500 tabular-nums">
          共 {{ items.length }} 条最新快照
        </span>
      </div>

      <div class="max-h-[640px] overflow-auto">
        <table class="w-full min-w-[980px] text-left border-collapse">
          <thead class="sticky top-0 z-10 bg-[#F8FAFC]/95 backdrop-blur-md">
            <tr class="border-b border-slate-200/80 text-[13px] font-semibold text-slate-600">
              <th class="py-3.5 pl-6 pr-4">关联 SKU</th>
              <th class="py-3.5 pr-4">竞品名称与站点</th>
              <th class="py-3.5 pr-4 text-right">现价 / 折算 USD</th>
              <th class="py-3.5 pr-4 text-right">划线原价与折扣</th>
              <th class="py-3.5 pr-4">营销标签</th>
              <th class="py-3.5 pr-4">来源</th>
              <th class="py-3.5 pr-6 text-right">核验直达</th>
            </tr>
          </thead>

          <tbody class="divide-y divide-slate-100 text-[14px]">
            <tr
              v-for="it in items"
              :key="`${it.sku_id}-${it.source_site}-${it.competitor_id}-${it.data_source}`"
              class="transition hover:bg-slate-50/85"
              :class="it.is_below_our_price ? 'bg-rose-50/[0.28]' : ''"
            >
              <!-- 关联 SKU -->
              <td
                class="py-4 pl-6 pr-4 align-top border-l-3"
                :class="it.is_below_our_price ? 'border-l-[#E5484D]' : 'border-l-transparent'"
              >
                <div class="text-[14.5px] font-semibold text-slate-950">
                  {{ cleanSkuTitle(it.sku_title) }}
                </div>
                <div class="mt-0.5 flex items-center gap-2 text-[12.5px] text-slate-500 tabular-nums">
                  <span class="font-mono font-medium">{{ it.sku_id }}</span>
                  <span v-if="it.our_reference_price !== null">
                    · 我方 ${{ it.our_reference_price.toFixed(2) }}
                  </span>
                </div>
              </td>

              <!-- 竞品名称与站点 -->
              <td class="py-4 pr-4 align-top max-w-[320px]">
                <div class="font-medium text-slate-900 leading-snug" :title="it.competitor_name">
                  {{ it.competitor_name }}
                </div>
                <div class="mt-1.5 flex flex-wrap items-center gap-2 text-[12.5px] text-slate-500">
                  <span class="rounded-md bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
                    {{ siteLabel(it.source_site) }}
                  </span>
                  <span class="tabular-nums">{{ shortTime(it.collected_at) }}</span>
                </div>
              </td>

              <!-- 现价与 USD 折算 -->
              <td class="py-4 pr-4 text-right align-top tabular-nums">
                <div class="text-[15.5px] font-semibold text-slate-950">
                  {{ formatMoney(it.price_amount, it.original_currency) }}
                  <span
                    v-if="it.original_currency !== 'USD'"
                    class="ml-0.5 text-[12px] font-normal text-slate-500"
                  >
                    {{ it.original_currency }}
                  </span>
                </div>
                <div class="mt-0.5 text-[12.5px] text-slate-600">
                  <template v-if="it.converted_amount !== null">
                    ≈ ${{ it.converted_amount.toFixed(2) }} {{ it.converted_currency || 'USD' }}
                  </template>
                  <template v-else>未换算</template>
                </div>
                <div
                  v-if="it.price_diff_usd !== null"
                  class="mt-1 inline-flex rounded-full px-2 py-0.5 text-[12px] font-semibold"
                  :class="
                    it.is_below_our_price
                      ? 'bg-[#E5484D]/[0.11] text-[#C8282E]'
                      : 'bg-emerald-500/[0.1] text-[#047857]'
                  "
                >
                  {{ it.price_diff_usd > 0 ? '+' : '' }}${{ it.price_diff_usd.toFixed(2) }}
                  ({{ it.is_below_our_price ? '低于我方' : '高于我方' }})
                </div>
                <div
                  v-if="it.recent_price_change_usd !== null && it.recent_price_change_usd !== 0"
                  class="mt-1 text-[12px]"
                  :class="it.recent_price_change_usd < 0 ? 'text-[#B45309] font-medium' : 'text-slate-500'"
                >
                  较上次 {{ it.recent_price_change_usd > 0 ? '+' : '' }}${{
                    it.recent_price_change_usd.toFixed(2)
                  }}
                </div>
              </td>

              <!-- 划线原价与折扣率 -->
              <td class="py-4 pr-4 text-right align-top tabular-nums">
                <div
                  v-if="it.list_price_amount !== null"
                  class="text-[13px] text-slate-500 line-through"
                >
                  {{ formatMoney(it.list_price_amount, it.original_currency) }}
                </div>
                <div v-else class="text-[13px] text-slate-300">—</div>

                <span
                  v-if="it.discount_rate !== null && it.discount_rate > 0"
                  class="mt-1 inline-flex items-center rounded-full bg-[#E5484D]/[0.11] px-2.5 py-0.5 text-[12.5px] font-semibold text-[#C8282E]"
                >
                  -{{ (it.discount_rate * 100).toFixed(0) }}%
                </span>
              </td>

              <!-- 营销标签 -->
              <td class="py-4 pr-4 align-top">
                <span
                  v-if="it.promo_tag"
                  class="inline-flex max-w-[180px] truncate rounded-full bg-amber-500/[0.14] px-2.5 py-0.5 text-[12.5px] font-medium text-[#B45309]"
                  :title="it.promo_tag"
                >
                  {{ it.promo_tag }}
                </span>
                <span v-else class="text-[13px] text-slate-300">—</span>
              </td>

              <!-- 数据来源标签（卖家化中文表述） -->
              <td class="py-4 pr-4 align-top">
                <span
                  class="inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[12.5px] font-medium"
                  :class="
                    it.data_source === 'collector_fact'
                      ? 'bg-emerald-500/[0.12] text-[#047857]'
                      : 'bg-slate-900/[0.06] text-slate-600'
                  "
                >
                  <span
                    class="h-1.5 w-1.5 rounded-full"
                    :class="it.data_source === 'collector_fact' ? 'bg-[#10B981]' : 'bg-slate-400'"
                  ></span>
                  {{ it.data_source === 'collector_fact' ? '实时采集' : '基线数据' }}
                </span>
              </td>

              <!-- 可点击直达链接 -->
              <td class="py-4 pr-6 text-right align-top">
                <a
                  v-if="isRealExternalUrl(it.product_url)"
                  :href="it.product_url"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="inline-flex items-center gap-1 rounded-full bg-[#0071E3]/[0.1] px-3.5 py-1.5 text-[13px] font-medium text-[#0071E3] transition hover:bg-[#0071E3] hover:text-white"
                >
                  <span>直达核验</span>
                  <ExternalLink class="h-3.5 w-3.5" />
                </a>
                <a
                  v-else
                  :href="it.product_url"
                  target="_blank"
                  rel="noopener noreferrer"
                  title="演示基线占位链接"
                  class="inline-flex items-center gap-1 rounded-full bg-slate-900/[0.05] px-3 py-1 text-[12.5px] text-slate-500 transition hover:text-slate-700"
                >
                  <span>基线占位</span>
                  <ExternalLink class="h-3 w-3" />
                </a>
              </td>
            </tr>
          </tbody>
        </table>

        <div
          v-if="!items.length && !loading"
          class="py-14 text-center text-[14.5px] text-slate-500"
        >
          暂无匹配的竞品监控记录，可点击右上角「立即同步最新竞品」拉取最新在售商品。
        </div>
      </div>
    </section>
  </div>
</template>
