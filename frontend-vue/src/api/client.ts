import axios from 'axios'
import type {
  AlertDetailResponse,
  AlertDiagnosisResponse,
  AlertItem,
  CompetitorListResponse,
  CompetitorSummary,
  CompetitorSyncRequest,
  CompetitorSyncResponse,
  CopilotChatResponse,
  CopilotToolSpec,
  CsvIngestResponse,
  DashboardOverviewResponse,
  ForecastRetrainResponse,
  HealthResponse,
  ReplenishmentItem,
  ReviewAnalyzeResponse,
  SkuForecastDetailResponse,
  TicketCreateRequest,
  TicketItem,
  TicketUpdateRequest,
} from '@/types/api'

const http = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1',
  timeout: 15000,
})

export const api = {
  async getHealth(): Promise<HealthResponse> {
    const { data } = await axios.get<HealthResponse>('/health', { timeout: 5000 })
    return data
  },

  async getDashboardOverview(params?: {
    return_rate_drop?: number
    net_loss_ratio?: number
    rectification_cost_usd?: number
  }): Promise<DashboardOverviewResponse> {
    const { data } = await http.get<DashboardOverviewResponse>('/dashboard/overview', { params })
    return data
  },

  async getAlerts(params?: {
    status?: string
    severity?: string
    sku_id?: string
  }): Promise<AlertItem[]> {
    const { data } = await http.get<AlertItem[]>('/alerts', { params })
    return data
  },

  async getAlertDetail(alertId: string): Promise<AlertDetailResponse> {
    const { data } = await http.get<AlertDetailResponse>(`/alerts/${alertId}`)
    return data
  },

  async updateAlertStatus(
    alertId: string,
    status: 'open' | 'acknowledged' | 'resolved',
  ): Promise<AlertItem> {
    const { data } = await http.patch<AlertItem>(`/alerts/${alertId}/status`, { status })
    return data
  },

  async getReplenishmentList(onlyWithData = false): Promise<ReplenishmentItem[]> {
    const { data } = await http.get<ReplenishmentItem[]>('/forecasts/replenishment', {
      params: { only_with_data: onlyWithData },
    })
    return data
  },

  async getSkuForecast(skuId: string): Promise<SkuForecastDetailResponse> {
    const { data } = await http.get<SkuForecastDetailResponse>(`/forecasts/${skuId}`)
    return data
  },

  async getTickets(params?: {
    status?: string
    sku_id?: string
    priority?: string
  }): Promise<TicketItem[]> {
    const { data } = await http.get<TicketItem[]>('/tickets', { params })
    return data
  },

  async createTicket(payload: TicketCreateRequest): Promise<TicketItem> {
    const { data } = await http.post<TicketItem>('/tickets', payload)
    return data
  },

  async updateTicket(ticketId: string, payload: TicketUpdateRequest): Promise<TicketItem> {
    const { data } = await http.patch<TicketItem>(`/tickets/${ticketId}`, payload)
    return data
  },

  async deleteTicket(ticketId: string): Promise<void> {
    await http.delete(`/tickets/${ticketId}`)
  },

  async getCopilotTools(): Promise<CopilotToolSpec[]> {
    const { data } = await http.get<CopilotToolSpec[]>('/copilot/tools')
    return data
  },

  async diagnoseAlert(alertId: string): Promise<AlertDiagnosisResponse> {
    const { data } = await http.post<AlertDiagnosisResponse>(`/copilot/diagnose-alert/${alertId}`)
    return data
  },

  async chatCopilot(payload: {
    message: string
    sku_id?: string
    alert_id?: string
  }): Promise<CopilotChatResponse> {
    const { data } = await http.post<CopilotChatResponse>('/copilot/chat', payload, {
      timeout: 45000,
    })
    return data
  },

  async getCompetitors(params?: {
    sku_id?: string
    only_promo?: boolean
    data_source?: 'collector_fact' | 'mock_seed'
    only_below_our_price?: boolean
  }): Promise<CompetitorListResponse> {
    const { data } = await http.get<CompetitorListResponse>('/competitors', { params })
    return data
  },

  async getCompetitorSummary(): Promise<CompetitorSummary> {
    const { data } = await http.get<CompetitorSummary>('/competitors/summary')
    return data
  },

  async syncCompetitors(payload?: CompetitorSyncRequest): Promise<CompetitorSyncResponse> {
    const { data } = await http.post<CompetitorSyncResponse>('/competitors/sync', payload ?? {}, {
      timeout: 45000,
    })
    return data
  },

  getCsvTemplateUrl(kind: 'sales' | 'inventory' | 'demo_sales' | 'demo_inventory'): string {
    const base = import.meta.env.VITE_API_BASE_URL || '/api/v1'
    return `${base}/ingest/seller-csv/template?kind=${kind}`
  },

  async uploadSellerCsv(
    file: File,
    datasetType: 'auto' | 'sales' | 'inventory' = 'auto',
  ): Promise<CsvIngestResponse> {
    const formData = new FormData()
    formData.append('file', file)
    formData.append('dataset_type', datasetType)
    const { data } = await http.post<CsvIngestResponse>('/ingest/seller-csv', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 60000,
    })
    return data
  },

  async retrainForecast(skuIds?: string[]): Promise<ForecastRetrainResponse> {
    const { data } = await http.post<ForecastRetrainResponse>(
      '/ml/retrain-forecast',
      skuIds?.length ? { sku_ids: skuIds } : {},
      { timeout: 180000 },
    )
    return data
  },

  async analyzeReview(reviewText: string, rating?: number): Promise<ReviewAnalyzeResponse> {
    const { data } = await http.post<ReviewAnalyzeResponse>('/ml/analyze-review', {
      review_text: reviewText,
      rating,
    })
    return data
  },
}
