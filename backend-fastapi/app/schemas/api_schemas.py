from datetime import date, datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


# ---------- 通用与元数据 ----------
class HealthResponse(BaseModel):
    status: str
    database: str
    app_version: str
    table_counts: dict[str, int] = Field(default_factory=dict)


class RoiAssumptionMeta(BaseModel):
    currency: str = "USD"
    return_rate_drop_assumption: float
    net_loss_per_return_ratio: float
    rectification_cost_usd: float
    basis_note: str


# ---------- 经营总览驾驶舱 ----------
class DashboardKpiSummary(BaseModel):
    reference_date: Optional[date] = None
    active_sku_count: int
    total_sku_count: int
    total_reviews_window: int
    negative_reviews_window: int
    overall_negative_rate: Optional[float] = Field(
        None, description="当前统计日全盘差评率（1-2 星 / 有效去重评论总数），分母为 0 则为 null"
    )
    overall_avg_rating: Optional[float] = None
    open_or_active_alerts: int
    high_risk_sku_count: int
    stockout_risk_sku_count: int
    open_ticket_count: int
    in_progress_ticket_count: int
    closed_ticket_count: int
    estimated_return_loss_usd: Optional[float] = None
    recoverable_return_loss_usd: Optional[float] = None
    estimated_roi: Optional[float] = None
    roi_calculable: bool
    roi_assumption: RoiAssumptionMeta


class DefectBreakdownItem(BaseModel):
    defect_label: str
    defect_name_zh: str
    review_count: int
    ratio: float
    high_risk_count: int


class SkuRankingItem(BaseModel):
    sku_id: str
    parent_asin: str
    title: str
    category: str
    category_zh: str
    reference_price: Optional[float] = None
    currency: Optional[str] = None
    metric_date: Optional[date] = None
    review_count: int
    negative_review_count: int
    avg_rating: Optional[float] = None
    negative_rate: Optional[float] = None
    negative_rate_7d: Optional[float] = None
    negative_rate_delta_7d: Optional[float] = None
    primary_defect: Optional[str] = None
    primary_defect_zh: Optional[str] = None
    risk_level: Literal["high", "medium", "low"]


class DashboardOverviewResponse(BaseModel):
    kpi: DashboardKpiSummary
    defect_breakdown: list[DefectBreakdownItem]
    black_list_skus: list[SkuRankingItem] = Field(description="高风险差评黑榜 SKU")
    red_list_skus: list[SkuRankingItem] = Field(description="高评分稳健红榜 SKU")
    recent_alerts: list["AlertItem"]


# ---------- SKU 列表与详情 ----------
class SkuListItem(BaseModel):
    sku_id: str
    asin: Optional[str] = None
    parent_asin: str
    title: str
    category: str
    category_zh: str
    brand: Optional[str] = None
    reference_price: Optional[float] = None
    currency: Optional[str] = None
    status: str
    data_source: str
    latest_metric_date: Optional[date] = None
    review_count: int = 0
    negative_review_count: int = 0
    avg_rating: Optional[float] = None
    negative_rate: Optional[float] = None
    negative_rate_7d: Optional[float] = None
    active_alert_count: int = 0
    available_units: Optional[int] = None
    safety_stock_units: Optional[int] = None
    stock_status: Literal["critical", "warning", "healthy", "unknown"] = "unknown"


class SkuListResponse(BaseModel):
    total: int
    items: list[SkuListItem]


class DailyMetricPoint(BaseModel):
    metric_date: date
    review_count: int
    negative_review_count: int
    avg_rating: Optional[float] = None
    negative_rate: Optional[float] = None
    review_count_7d: Optional[int] = None
    avg_rating_7d: Optional[float] = None
    negative_rate_7d: Optional[float] = None
    negative_rate_delta_7d: Optional[float] = None
    sales_units: Optional[int] = None
    sales_basis: str


class CompetitorPriceItem(BaseModel):
    competitor_id: str
    competitor_name: str
    source_site: str
    product_url: str
    collected_at: datetime
    price_amount: float
    original_currency: str
    fx_rate: Optional[float] = None
    converted_amount: Optional[float] = None
    converted_currency: Optional[str] = None
    list_price_amount: Optional[float] = None
    discount_rate: Optional[float] = None
    promo_tag: Optional[str] = None
    data_source: str = "mock_seed"


# ---------- Phase 1: 2026 实时竞品监控 ----------
class CompetitorMonitorItem(BaseModel):
    sku_id: str
    sku_title: str
    category: str
    category_zh: str
    our_reference_price: Optional[float] = None
    our_currency: Optional[str] = None
    competitor_id: str
    competitor_name: str
    source_site: str
    product_url: str
    collected_at: datetime
    price_amount: float
    original_currency: str
    fx_rate: Optional[float] = None
    converted_amount: Optional[float] = None
    converted_currency: Optional[str] = None
    list_price_amount: Optional[float] = None
    discount_rate: Optional[float] = None
    promo_tag: Optional[str] = None
    data_source: str
    price_diff_usd: Optional[float] = Field(
        None, description="竞品 USD 折算价 - 我方参考价（负值表示竞品更便宜）"
    )
    price_diff_pct: Optional[float] = Field(
        None, description="(竞品 USD 折算价 - 我方参考价) / 我方参考价"
    )
    is_below_our_price: bool = False
    recent_price_change_usd: Optional[float] = Field(
        None, description="相对上一条快照的价格变动（USD 折算或原币）"
    )
    recent_price_change_pct: Optional[float] = None
    previous_collected_at: Optional[datetime] = None


class CompetitorListResponse(BaseModel):
    total: int
    latest_collected_at: Optional[datetime] = None
    items: list[CompetitorMonitorItem]


class CompetitorSummary(BaseModel):
    monitored_competitor_count: int
    covered_sku_count: int
    below_our_price_count: int
    promo_competitor_count: int
    live_fact_count: int
    mock_seed_count: int
    latest_collected_at: Optional[datetime] = None
    active_provider: str
    fx_base_currency: str = "USD"


class CompetitorSyncRequest(BaseModel):
    sku_ids: Optional[list[str]] = Field(None, description="限定同步的 SKU ID 列表，为空则按 watchlist 全部同步")
    provider: Literal["auto", "serpapi", "rainforest", "shopify_fallback"] = Field(
        "auto", description="采集适配器选择：auto 按配置自动降级"
    )
    max_items_per_sku: int = Field(3, ge=1, le=10, description="每个 SKU 最多拉取的竞品条数")
    async_mode: bool = Field(False, description="是否交由后台 BackgroundTasks 异步执行")


class CompetitorSyncResponse(BaseModel):
    status: Literal["completed", "partial", "fallback_completed", "queued", "failed"]
    provider_requested: str
    provider_used: str
    synced_rows: int
    skus_attempted: int
    skus_succeeded: int
    existing_snapshot_count: int
    synced_at: Optional[datetime] = None
    message: str
    warnings: list[str] = Field(default_factory=list)


class ReviewWithDefectItem(BaseModel):
    review_id: str
    sku_id: str
    rating: int
    review_text: str
    verified_purchase: Optional[int] = None
    reviewed_at: datetime
    sentiment: Optional[str] = None
    defect_label: Optional[str] = None
    defect_name_zh: Optional[str] = None
    risk_level: Optional[str] = None
    confidence: Optional[float] = None
    evidence_role: Optional[str] = None


class InventorySnapshotView(BaseModel):
    sku_id: str
    snapshot_at: datetime
    on_hand_units: int
    reserved_units: int
    available_units: int
    inbound_units: int
    inbound_eta_date: Optional[date] = None
    inventory_position: int
    lead_time_days: Optional[int] = None
    safety_stock_units: Optional[int] = None
    data_source: str


class SkuDetailResponse(BaseModel):
    sku: SkuListItem
    daily_metrics: list[DailyMetricPoint]
    defect_breakdown: list[DefectBreakdownItem]
    competitor_prices: list[CompetitorPriceItem]
    inventory: Optional[InventorySnapshotView] = None
    recent_reviews: list[ReviewWithDefectItem]


# ---------- 实时商情预警雷达 ----------
class AlertItem(BaseModel):
    alert_id: str
    sku_id: str
    sku_title: str
    category: str
    category_zh: str
    alert_type: str
    severity: Literal["low", "medium", "high"]
    severity_zh: str
    rule_code: str
    window_start_at: datetime
    window_end_at: datetime
    triggered_at: datetime
    metric_name: str
    metric_value: float
    threshold_value: float
    review_count: Optional[int] = None
    negative_review_count: Optional[int] = None
    status: Literal["open", "acknowledged", "resolved"]
    status_zh: str
    status_updated_at: Optional[datetime] = None
    data_source: str
    linked_ticket_id: Optional[str] = None
    top_defect_label: Optional[str] = None
    top_defect_name_zh: Optional[str] = None


class AlertDetailResponse(BaseModel):
    alert: AlertItem
    evidence_reviews: list[ReviewWithDefectItem]
    related_tickets: list["TicketItem"]


class AlertStatusUpdateRequest(BaseModel):
    status: Literal["open", "acknowledged", "resolved"]


# ---------- 销量预测与智能补货台 ----------
class ForecastPoint(BaseModel):
    forecast_date: date
    horizon_day: int
    predicted_value: float
    lower_bound: Optional[float] = None
    upper_bound: Optional[float] = None
    target_type: str
    model_version: str


class ReplenishmentItem(BaseModel):
    sku_id: str
    title: str
    category: str
    category_zh: str
    reference_price: Optional[float] = None
    currency: Optional[str] = None
    has_forecast: bool
    has_inventory: bool
    target_type: Optional[str] = None
    model_version: Optional[str] = None
    forecast_generated_at: Optional[datetime] = None
    forecast_7d_sum: Optional[float] = None
    forecast_14d_sum: Optional[float] = None
    on_hand_units: Optional[int] = None
    reserved_units: Optional[int] = None
    available_units: Optional[int] = None
    inbound_units: Optional[int] = None
    inbound_eta_date: Optional[date] = None
    inventory_position: Optional[int] = None
    lead_time_days: Optional[int] = None
    protection_days: Optional[int] = None
    protection_demand: Optional[float] = None
    safety_stock_units: Optional[int] = None
    target_stock_units: Optional[float] = None
    suggested_replenishment_units: Optional[int] = None
    days_of_supply: Optional[float] = None
    stock_status: Literal["critical", "warning", "healthy", "unknown"]
    calculation_note: str


class SkuForecastDetailResponse(BaseModel):
    sku_id: str
    title: str
    category_zh: str
    replenishment: ReplenishmentItem
    history_points: list[DailyMetricPoint]
    forecast_points: list[ForecastPoint]


# ---------- 整改工单看板 ----------
class TicketItem(BaseModel):
    ticket_id: str
    sku_id: str
    sku_title: str
    alert_id: Optional[str] = None
    issue_description: str
    recommended_action: str
    priority: Literal["low", "medium", "high"]
    owner_role: str
    owner_role_zh: str
    status: Literal["pending", "in_progress", "closed"]
    status_zh: str
    agent_suggestion: Optional[str] = None
    agent_model_version: Optional[str] = None
    human_confirmation_status: Literal["unreviewed", "confirmed", "rejected"]
    human_confirmation_status_zh: str
    human_confirmed_at: Optional[datetime] = None
    confirmation_note: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    closed_at: Optional[datetime] = None
    data_source: str


class TicketCreateRequest(BaseModel):
    sku_id: str = Field(..., min_length=1, max_length=32)
    alert_id: Optional[str] = Field(None, min_length=64, max_length=64)
    issue_description: str = Field(..., min_length=2, max_length=1024)
    recommended_action: str = Field(..., min_length=2)
    priority: Literal["low", "medium", "high"] = "high"
    owner_role: str = Field("supply_chain", max_length=32)
    agent_suggestion: Optional[str] = None
    agent_model_version: Optional[str] = None
    data_source: Literal["agent_action", "manual_action"] = "manual_action"


class TicketUpdateRequest(BaseModel):
    status: Optional[Literal["pending", "in_progress", "closed"]] = None
    priority: Optional[Literal["low", "medium", "high"]] = None
    owner_role: Optional[str] = Field(None, max_length=32)
    recommended_action: Optional[str] = None
    human_confirmation_status: Optional[Literal["unreviewed", "confirmed", "rejected"]] = None
    confirmation_note: Optional[str] = Field(None, max_length=512)


# ---------- FDE AI 副驾驶 ----------
class CopilotToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class CitationCard(BaseModel):
    label: str
    value: str
    source_table: str
    detail: Optional[str] = None


class AlertDiagnosisResponse(BaseModel):
    mode: str
    alert_id: str
    sku_id: str
    sku_title: str
    tools_invoked: list[str]
    citations: list[CitationCard]
    root_cause_report: str
    apology_email_en: str
    restock_and_loss_stop_plan: str
    suggested_ticket_payload: TicketCreateRequest


class CopilotChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    sku_id: Optional[str] = None
    alert_id: Optional[str] = None


class CopilotChatResponse(BaseModel):
    mode: str
    reply_markdown: str
    tools_invoked: list[str]
    citations: list[CitationCard]
    suggested_ticket_payload: Optional[TicketCreateRequest] = None


# ---------- Phase 3: ONNX 在线推理、BYOD 上传与轻量重训 ----------
class ReviewAnalyzeRequest(BaseModel):
    review_text: str = Field(..., min_length=2, max_length=4000, description="待分析英文 3C 评论原文")
    rating: Optional[int] = Field(None, ge=1, le=5, description="可选星级（1-5），辅助风险等级判定")


class ReviewAnalyzeResponse(BaseModel):
    defect_label: str
    defect_name_zh: str
    sentiment: Literal["negative", "neutral", "positive"]
    risk_level: Literal["low", "medium", "high"]
    confidence: float
    sentiment_confidence: float
    model_version: str
    attribution_source: str = "model_prediction"
    latency_ms: float


class CsvIngestResponse(BaseModel):
    status: Literal["completed", "partial", "failed"]
    dataset_type: Literal["sales", "inventory"]
    rows_received: int
    rows_written: int
    rows_skipped: int
    affected_skus: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    message: str


class ForecastRetrainRequest(BaseModel):
    sku_ids: Optional[list[str]] = Field(None, description="可选限定重训的 SKU 列表")


class ForecastRetrainResponse(BaseModel):
    status: Literal["completed", "no_data", "insufficient_data", "failed"]
    model_version: Optional[str] = None
    target_type: Optional[str] = None
    data_source: Optional[str] = None
    generated_at: Optional[str] = None
    updated_skus: list[str] = Field(default_factory=list)
    rows_written: int = 0
    train_mae: Optional[float] = None
    train_smape: Optional[float] = None
    train_picp_80: Optional[float] = None
    elapsed_seconds: Optional[float] = None
    message: str


DashboardOverviewResponse.model_rebuild()
AlertDetailResponse.model_rebuild()
