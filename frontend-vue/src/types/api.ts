export interface RoiAssumptionMeta {
  currency: string
  return_rate_drop_assumption: number
  net_loss_per_return_ratio: number
  rectification_cost_usd: number
  basis_note: string
}

export interface DashboardKpiSummary {
  reference_date: string | null
  active_sku_count: number
  total_sku_count: number
  total_reviews_window: number
  negative_reviews_window: number
  overall_negative_rate: number | null
  overall_avg_rating: number | null
  open_or_active_alerts: number
  high_risk_sku_count: number
  stockout_risk_sku_count: number
  open_ticket_count: number
  in_progress_ticket_count: number
  closed_ticket_count: number
  estimated_return_loss_usd: number | null
  recoverable_return_loss_usd: number | null
  estimated_roi: number | null
  roi_calculable: boolean
  roi_assumption: RoiAssumptionMeta
}

export interface DefectBreakdownItem {
  defect_label: string
  defect_name_zh: string
  review_count: number
  ratio: number
  high_risk_count: number
}

export interface SkuRankingItem {
  sku_id: string
  parent_asin: string
  title: string
  category: string
  category_zh: string
  reference_price: number | null
  currency: string | null
  metric_date: string | null
  review_count: number
  negative_review_count: number
  avg_rating: number | null
  negative_rate: number | null
  negative_rate_7d: number | null
  negative_rate_delta_7d: number | null
  primary_defect: string | null
  primary_defect_zh: string | null
  risk_level: 'high' | 'medium' | 'low'
}

export interface AlertItem {
  alert_id: string
  sku_id: string
  sku_title: string
  category: string
  category_zh: string
  alert_type: string
  severity: 'low' | 'medium' | 'high'
  severity_zh: string
  rule_code: string
  window_start_at: string
  window_end_at: string
  triggered_at: string
  metric_name: string
  metric_value: number
  threshold_value: number
  review_count: number | null
  negative_review_count: number | null
  status: 'open' | 'acknowledged' | 'resolved'
  status_zh: string
  status_updated_at: string | null
  data_source: string
  linked_ticket_id: string | null
  top_defect_label: string | null
  top_defect_name_zh: string | null
}

export interface DashboardOverviewResponse {
  kpi: DashboardKpiSummary
  defect_breakdown: DefectBreakdownItem[]
  black_list_skus: SkuRankingItem[]
  red_list_skus: SkuRankingItem[]
  recent_alerts: AlertItem[]
}

export interface ReviewWithDefectItem {
  review_id: string
  sku_id: string
  rating: number
  review_text: string
  verified_purchase: number | null
  reviewed_at: string
  sentiment: string | null
  defect_label: string | null
  defect_name_zh: string | null
  risk_level: string | null
  confidence: number | null
  evidence_role: string | null
}

export interface TicketItem {
  ticket_id: string
  sku_id: string
  sku_title: string
  alert_id: string | null
  issue_description: string
  recommended_action: string
  priority: 'low' | 'medium' | 'high'
  owner_role: string
  owner_role_zh: string
  status: 'pending' | 'in_progress' | 'closed'
  status_zh: string
  agent_suggestion: string | null
  agent_model_version: string | null
  human_confirmation_status: 'unreviewed' | 'confirmed' | 'rejected'
  human_confirmation_status_zh: string
  human_confirmed_at: string | null
  confirmation_note: string | null
  created_at: string
  updated_at: string
  closed_at: string | null
  data_source: string
}

export interface TicketCreateRequest {
  sku_id: string
  alert_id?: string | null
  issue_description: string
  recommended_action: string
  priority: 'low' | 'medium' | 'high'
  owner_role: string
  agent_suggestion?: string | null
  agent_model_version?: string | null
  data_source: 'agent_action' | 'manual_action'
}

export interface TicketUpdateRequest {
  status?: 'pending' | 'in_progress' | 'closed'
  priority?: 'low' | 'medium' | 'high'
  owner_role?: string
  recommended_action?: string
  human_confirmation_status?: 'unreviewed' | 'confirmed' | 'rejected'
  confirmation_note?: string | null
}

export interface AlertDetailResponse {
  alert: AlertItem
  evidence_reviews: ReviewWithDefectItem[]
  related_tickets: TicketItem[]
}

export interface DailyMetricPoint {
  metric_date: string
  review_count: number
  negative_review_count: number
  avg_rating: number | null
  negative_rate: number | null
  review_count_7d: number | null
  avg_rating_7d: number | null
  negative_rate_7d: number | null
  negative_rate_delta_7d: number | null
  sales_units: number | null
  sales_basis: string
}

export interface ForecastPoint {
  forecast_date: string
  horizon_day: number
  predicted_value: number
  lower_bound: number | null
  upper_bound: number | null
  target_type: string
  model_version: string
}

export interface ReplenishmentItem {
  sku_id: string
  title: string
  category: string
  category_zh: string
  reference_price: number | null
  currency: string | null
  has_forecast: boolean
  has_inventory: boolean
  target_type: string | null
  model_version: string | null
  forecast_generated_at: string | null
  forecast_7d_sum: number | null
  forecast_14d_sum: number | null
  on_hand_units: number | null
  reserved_units: number | null
  available_units: number | null
  inbound_units: number | null
  inbound_eta_date: string | null
  inventory_position: number | null
  lead_time_days: number | null
  protection_days: number | null
  protection_demand: number | null
  safety_stock_units: number | null
  target_stock_units: number | null
  suggested_replenishment_units: number | null
  days_of_supply: number | null
  stock_status: 'critical' | 'warning' | 'healthy' | 'unknown'
  calculation_note: string
}

export interface SkuForecastDetailResponse {
  sku_id: string
  title: string
  category_zh: string
  replenishment: ReplenishmentItem
  history_points: DailyMetricPoint[]
  forecast_points: ForecastPoint[]
}

export interface CitationCard {
  label: string
  value: string
  source_table: string
  detail?: string | null
}

export interface AlertDiagnosisResponse {
  mode: string
  alert_id: string
  sku_id: string
  sku_title: string
  tools_invoked: string[]
  citations: CitationCard[]
  root_cause_report: string
  apology_email_en: string
  restock_and_loss_stop_plan: string
  suggested_ticket_payload: TicketCreateRequest
}

export interface CopilotChatResponse {
  mode: string
  reply_markdown: string
  tools_invoked: string[]
  citations: CitationCard[]
  suggested_ticket_payload?: TicketCreateRequest | null
}

export interface CopilotToolSpec {
  name: string
  description: string
  parameters: Record<string, string>
}

export interface HealthResponse {
  status: string
  database: string
  app_version: string
  table_counts: Record<string, number>
}

export interface CompetitorMonitorItem {
  sku_id: string
  sku_title: string
  category: string
  category_zh: string
  our_reference_price: number | null
  our_currency: string | null
  competitor_id: string
  competitor_name: string
  source_site: string
  product_url: string
  collected_at: string
  price_amount: number
  original_currency: string
  fx_rate: number | null
  converted_amount: number | null
  converted_currency: string | null
  list_price_amount: number | null
  discount_rate: number | null
  promo_tag: string | null
  data_source: 'collector_fact' | 'mock_seed' | string
  price_diff_usd: number | null
  price_diff_pct: number | null
  is_below_our_price: boolean
  recent_price_change_usd: number | null
  recent_price_change_pct: number | null
  previous_collected_at: string | null
}

export interface CompetitorListResponse {
  total: number
  latest_collected_at: string | null
  items: CompetitorMonitorItem[]
}

export interface CompetitorSummary {
  monitored_competitor_count: number
  covered_sku_count: number
  below_our_price_count: number
  promo_competitor_count: number
  live_fact_count: number
  mock_seed_count: number
  latest_collected_at: string | null
  active_provider: string
  fx_base_currency: string
}

export interface CompetitorSyncRequest {
  sku_ids?: string[] | null
  provider?: 'auto' | 'serpapi' | 'rainforest' | 'shopify_fallback'
  max_items_per_sku?: number
  async_mode?: boolean
}

export interface CompetitorSyncResponse {
  status: 'completed' | 'partial' | 'fallback_completed' | 'queued' | 'failed'
  provider_requested: string
  provider_used: string
  synced_rows: number
  skus_attempted: number
  skus_succeeded: number
  existing_snapshot_count: number
  synced_at: string | null
  message: string
  warnings: string[]
}

export interface CsvIngestResponse {
  status: 'completed' | 'partial' | 'failed'
  dataset_type: 'sales' | 'inventory'
  rows_received: number
  rows_written: number
  rows_skipped: number
  affected_skus: string[]
  errors: string[]
  message: string
}

export interface ForecastRetrainResponse {
  status: 'completed' | 'no_data' | 'insufficient_data' | 'failed'
  model_version: string | null
  target_type: string | null
  data_source: string | null
  generated_at: string | null
  updated_skus: string[]
  rows_written: number
  train_mae: number | null
  train_smape: number | null
  train_picp_80: number | null
  elapsed_seconds: number | null
  message: string
}

export interface ReviewAnalyzeResponse {
  defect_label: string
  defect_name_zh: string
  sentiment: 'negative' | 'neutral' | 'positive'
  risk_level: 'low' | 'medium' | 'high'
  confidence: number
  sentiment_confidence: number
  model_version: string
  attribution_source: string
  latency_ms: number
}
