<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts'
import type { DailyMetricPoint, ForecastPoint } from '@/types/api'

const props = defineProps<{
  historyPoints: DailyMetricPoint[]
  forecastPoints: ForecastPoint[]
  safetyStock?: number | null
  height?: string
}>()

const chartEl = ref<HTMLDivElement | null>(null)
let chartInstance: echarts.ECharts | null = null

function renderChart() {
  if (!chartEl.value) return
  if (!chartInstance) {
    chartInstance = echarts.init(chartEl.value)
  }

  const recentHist = props.historyPoints.slice(-14)
  const useSales = recentHist.some((p) => p.sales_units !== null)

  const dates = [
    ...recentHist.map((p) => p.metric_date.slice(5)),
    ...props.forecastPoints.map((p) => p.forecast_date.slice(5)),
  ]

  const histLen = recentHist.length
  const histSeries: (number | null)[] = [
    ...recentHist.map((p) => (useSales ? p.sales_units : p.review_count)),
    ...props.forecastPoints.map(() => null),
  ]

  const lastHistVal = histLen > 0 ? histSeries[histLen - 1] : null
  const forecastSeries: (number | null)[] = [
    ...recentHist.map((_, idx) => (idx === histLen - 1 ? lastHistVal : null)),
    ...props.forecastPoints.map((p) => Number(p.predicted_value.toFixed(1))),
  ]

  const lowerBase: (number | null)[] = [
    ...recentHist.map(() => null),
    ...props.forecastPoints.map((p) =>
      p.lower_bound !== null ? Number(p.lower_bound.toFixed(1)) : null,
    ),
  ]

  const bandSpan: (number | null)[] = [
    ...recentHist.map(() => null),
    ...props.forecastPoints.map((p) =>
      p.lower_bound !== null && p.upper_bound !== null
        ? Number(Math.max(0, p.upper_bound - p.lower_bound).toFixed(1))
        : null,
    ),
  ]

  const option: echarts.EChartsOption = {
    animationDuration: 650,
    animationEasing: 'cubicOut',
    tooltip: {
      trigger: 'axis',
      backgroundColor: 'rgba(255, 255, 255, 0.88)',
      borderColor: 'rgba(15, 23, 42, 0.08)',
      borderWidth: 1,
      padding: [10, 14],
      extraCssText:
        'backdrop-filter: blur(18px); -webkit-backdrop-filter: blur(18px); border-radius: 14px; box-shadow: 0 14px 32px -8px rgba(15, 23, 42, 0.16);',
      axisPointer: {
        type: 'line',
        lineStyle: { color: 'rgba(15, 23, 42, 0.14)', width: 1, type: 'dashed' },
      },
      formatter: (params: unknown) => {
        const list = Array.isArray(params) ? params : []
        if (!list.length) return ''
        const idx = list[0].dataIndex as number
        const dateLabel = dates[idx] || ''
        const rows: string[] = [
          `<div style="font-size:11px;font-weight:600;color:#64748b;margin-bottom:6px;letter-spacing:0.02em;">${dateLabel}</div>`,
        ]
        if (idx < histLen) {
          const val = histSeries[idx]
          rows.push(
            `<div style="display:flex;align-items:center;justify-content:space-between;gap:16px;font-size:12px;color:#0f172a;">
              <span style="display:inline-flex;align-items:center;gap:6px;"><span style="width:7px;height:7px;border-radius:99px;background:#0071e3;"></span>历史${useSales ? '销量' : '热度'}</span>
              <strong style="font-variant-numeric:tabular-nums;">${val ?? '-'} ${useSales ? '件' : '条'}</strong>
            </div>`,
          )
        } else {
          const fp = props.forecastPoints[idx - histLen]
          if (fp) {
            rows.push(
              `<div style="display:flex;align-items:center;justify-content:space-between;gap:16px;font-size:12px;color:#0f172a;">
                <span style="display:inline-flex;align-items:center;gap:6px;"><span style="width:7px;height:7px;border-radius:99px;background:#0f172a;"></span>AI 预测</span>
                <strong style="font-variant-numeric:tabular-nums;">${fp.predicted_value.toFixed(1)}</strong>
              </div>`,
            )
            if (fp.lower_bound !== null && fp.upper_bound !== null) {
              rows.push(
                `<div style="display:flex;align-items:center;justify-content:space-between;gap:16px;font-size:11px;color:#64748b;margin-top:3px;">
                  <span>95% 区间</span>
                  <span style="font-variant-numeric:tabular-nums;">${fp.lower_bound.toFixed(0)} – ${fp.upper_bound.toFixed(0)}</span>
                </div>`,
              )
            }
          }
        }
        if (props.safetyStock) {
          rows.push(
            `<div style="margin-top:6px;padding-top:6px;border-top:1px solid rgba(15,23,42,0.06);display:flex;justify-content:space-between;gap:16px;font-size:11px;color:#e5484d;">
              <span>安全库存线</span>
              <span style="font-weight:600;font-variant-numeric:tabular-nums;">${props.safetyStock} 件</span>
            </div>`,
          )
        }
        return rows.join('')
      },
    },
    legend: {
      top: 0,
      right: 4,
      itemWidth: 10,
      itemHeight: 4,
      itemGap: 16,
      icon: 'roundRect',
      textStyle: { color: '#64748b', fontSize: 12, fontFamily: 'Inter, PingFang SC, sans-serif' },
      data: ['历史实际', '未来 14 天预测', '置信区间'],
    },
    grid: { left: 36, right: 16, top: 38, bottom: 26 },
    xAxis: {
      type: 'category',
      data: dates,
      boundaryGap: false,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: '#94a3b8', fontSize: 11, margin: 12 },
    },
    yAxis: {
      type: 'value',
      axisLine: { show: false },
      axisTick: { show: false },
      splitNumber: 4,
      splitLine: { lineStyle: { color: '#eef1f5', width: 1 } },
      axisLabel: { color: '#94a3b8', fontSize: 11 },
    },
    series: [
      {
        name: '置信下界隐藏',
        type: 'line',
        data: lowerBase,
        stack: 'confidence-band',
        lineStyle: { opacity: 0 },
        symbol: 'none',
        silent: true,
      },
      {
        name: '置信区间',
        type: 'line',
        data: bandSpan,
        stack: 'confidence-band',
        lineStyle: { opacity: 0 },
        areaStyle: { color: 'rgba(0, 113, 227, 0.11)' },
        itemStyle: { color: 'rgba(0, 113, 227, 0.28)' },
        symbol: 'none',
        silent: true,
      },
      {
        name: '历史实际',
        type: 'line',
        smooth: 0.35,
        showSymbol: false,
        symbol: 'circle',
        symbolSize: 7,
        data: histSeries,
        itemStyle: { color: '#0071e3', borderColor: '#ffffff', borderWidth: 2 },
        lineStyle: { color: '#0071e3', width: 2.2 },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: 'rgba(0, 113, 227, 0.16)' },
            { offset: 1, color: 'rgba(0, 113, 227, 0.0)' },
          ]),
        },
      },
      {
        name: '未来 14 天预测',
        type: 'line',
        smooth: 0.35,
        showSymbol: false,
        symbol: 'circle',
        symbolSize: 7,
        data: forecastSeries,
        itemStyle: { color: '#0f172a', borderColor: '#ffffff', borderWidth: 2 },
        lineStyle: { color: '#0f172a', width: 2, type: [5, 4] },
        markLine: props.safetyStock
          ? {
              silent: true,
              symbol: 'none',
              label: {
                formatter: `安全库存 ${props.safetyStock}`,
                position: 'insideEndTop',
                color: '#e5484d',
                fontSize: 11,
                fontWeight: 600,
                padding: [2, 6],
                backgroundColor: 'rgba(255,255,255,0.88)',
                borderRadius: 6,
              },
              lineStyle: { color: 'rgba(229, 72, 77, 0.72)', type: 'dashed', width: 1.25 },
              data: [{ yAxis: props.safetyStock }],
            }
          : undefined,
      },
    ],
  }

  chartInstance.setOption(option, true)
}

function handleResize() {
  chartInstance?.resize()
}

onMounted(() => {
  renderChart()
  window.addEventListener('resize', handleResize)
})

watch(
  () => [props.historyPoints, props.forecastPoints, props.safetyStock],
  () => renderChart(),
  { deep: true },
)

onBeforeUnmount(() => {
  window.removeEventListener('resize', handleResize)
  chartInstance?.dispose()
})
</script>

<template>
  <div ref="chartEl" :style="{ width: '100%', height: height || '300px' }"></div>
</template>
