import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      name: 'overview',
      component: () => import('@/views/OverviewView.vue'),
      meta: { title: '经营总览驾驶舱' },
    },
    {
      path: '/alerts',
      name: 'alerts',
      component: () => import('@/views/AlertRadarView.vue'),
      meta: { title: '实时商情预警雷达' },
    },
    {
      path: '/forecasts',
      name: 'forecasts',
      component: () => import('@/views/ForecastReplenishmentView.vue'),
      meta: { title: '销量预测与智能补货台' },
    },
    {
      path: '/copilot',
      name: 'copilot',
      component: () => import('@/views/CopilotFullView.vue'),
      meta: { title: 'AI 经营决策副驾驶' },
    },
    {
      path: '/tickets',
      name: 'tickets',
      component: () => import('@/views/TicketsKanbanView.vue'),
      meta: { title: '供应链/运营整改工单看板' },
    },
    {
      path: '/competitors',
      name: 'competitors',
      component: () => import('@/views/CompetitorMonitorView.vue'),
      meta: { title: '2026 实时竞品监控' },
    },
  ],
})

export default router
