from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    BigInteger,
    CHAR,
    Date,
    DateTime,
    DECIMAL,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    SmallInteger,
    String,
    Text,
)
from sqlalchemy.dialects.mysql import DATETIME, TINYINT
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class DimSku(Base):
    __tablename__ = "dim_sku"

    sku_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    asin: Mapped[Optional[str]] = mapped_column(CHAR(10), nullable=True)
    parent_asin: Mapped[str] = mapped_column(CHAR(10), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    brand: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reference_price: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(12, 2), nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(CHAR(3), nullable=True)
    image_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    data_source: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)


class OdsReview(Base):
    __tablename__ = "ods_reviews"

    review_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sku_id: Mapped[str] = mapped_column(String(32), ForeignKey("dim_sku.sku_id"), nullable=False)
    asin: Mapped[Optional[str]] = mapped_column(CHAR(10), nullable=True)
    external_review_id: Mapped[str] = mapped_column(String(100), nullable=False)
    review_text: Mapped[str] = mapped_column(Text, nullable=False)
    rating: Mapped[int] = mapped_column(TINYINT(unsigned=True), nullable=False)
    verified_purchase: Mapped[Optional[int]] = mapped_column(TINYINT(unsigned=True), nullable=True)
    reviewed_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)
    data_source: Mapped[str] = mapped_column(String(24), nullable=False)


class DwsSkuDailyMetric(Base):
    __tablename__ = "dws_sku_daily_metrics"

    sku_id: Mapped[str] = mapped_column(String(32), ForeignKey("dim_sku.sku_id"), primary_key=True)
    metric_date: Mapped[date] = mapped_column(Date, primary_key=True)
    data_source: Mapped[str] = mapped_column(String(24), primary_key=True)

    review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    negative_review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_rating: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(5, 3), nullable=True)
    negative_rate: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(9, 6), nullable=True)

    review_count_7d: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    negative_review_count_7d: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    avg_rating_7d: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(5, 3), nullable=True)
    negative_rate_7d: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(9, 6), nullable=True)

    review_count_14d: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    negative_review_count_14d: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    avg_rating_14d: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(5, 3), nullable=True)
    negative_rate_14d: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(9, 6), nullable=True)
    negative_rate_delta_7d: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(9, 6), nullable=True)

    actual_sales_units: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    simulated_sales_units: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    computed_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)


class DwsRealtimeAlert(Base):
    __tablename__ = "dws_realtime_alerts"

    alert_id: Mapped[str] = mapped_column(CHAR(64), primary_key=True)
    sku_id: Mapped[str] = mapped_column(String(32), ForeignKey("dim_sku.sku_id"), nullable=False)
    alert_type: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False)
    window_start_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)
    window_end_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)
    triggered_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(40), nullable=False)
    metric_value: Mapped[Decimal] = mapped_column(DECIMAL(16, 6), nullable=False)
    threshold_value: Mapped[Decimal] = mapped_column(DECIMAL(16, 6), nullable=False)
    review_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    negative_review_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    status_updated_at: Mapped[Optional[datetime]] = mapped_column(DATETIME(fsp=6), nullable=True)
    data_source: Mapped[str] = mapped_column(String(24), nullable=False)


class MlDemandForecast(Base):
    __tablename__ = "ml_demand_forecast"

    sku_id: Mapped[str] = mapped_column(String(32), ForeignKey("dim_sku.sku_id"), primary_key=True)
    data_source: Mapped[str] = mapped_column(String(24), primary_key=True)
    model_version: Mapped[str] = mapped_column(String(64), primary_key=True)
    target_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    generated_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), primary_key=True)
    forecast_date: Mapped[date] = mapped_column(Date, primary_key=True)

    horizon_day: Mapped[int] = mapped_column(TINYINT(unsigned=True), nullable=False)
    predicted_value: Mapped[Decimal] = mapped_column(DECIMAL(14, 3), nullable=False)
    lower_bound: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(14, 3), nullable=True)
    upper_bound: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(14, 3), nullable=True)


class MlReviewDefect(Base):
    __tablename__ = "ml_review_defects"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sku_id", "review_id"],
            ["ods_reviews.sku_id", "ods_reviews.review_id"],
        ),
    )

    review_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    data_source: Mapped[str] = mapped_column(String(24), primary_key=True)
    attribution_source: Mapped[str] = mapped_column(String(24), primary_key=True)
    model_version: Mapped[str] = mapped_column(String(64), primary_key=True)

    sku_id: Mapped[str] = mapped_column(String(32), nullable=False)
    sentiment: Mapped[str] = mapped_column(String(16), nullable=False)
    defect_label: Mapped[str] = mapped_column(String(40), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(9, 6), nullable=True)
    inferred_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)


class OdsCompetitorPrice(Base):
    __tablename__ = "ods_competitor_prices"

    sku_id: Mapped[str] = mapped_column(String(32), ForeignKey("dim_sku.sku_id"), primary_key=True)
    source_site: Mapped[str] = mapped_column(String(64), primary_key=True)
    competitor_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    data_source: Mapped[str] = mapped_column(String(24), primary_key=True)
    collected_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), primary_key=True)

    competitor_name: Mapped[str] = mapped_column(String(255), nullable=False)
    product_url: Mapped[str] = mapped_column(String(512), nullable=False)
    price_amount: Mapped[Decimal] = mapped_column(DECIMAL(12, 2), nullable=False)
    original_currency: Mapped[str] = mapped_column(CHAR(3), nullable=False)
    fx_rate: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(14, 8), nullable=True)
    converted_amount: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(14, 2), nullable=True)
    converted_currency: Mapped[Optional[str]] = mapped_column(CHAR(3), nullable=True)
    list_price_amount: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(12, 2), nullable=True)
    discount_rate: Mapped[Optional[Decimal]] = mapped_column(DECIMAL(6, 4), nullable=True)
    promo_tag: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)


class BizActionTicket(Base):
    __tablename__ = "biz_action_tickets"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sku_id", "alert_id"],
            ["dws_realtime_alerts.sku_id", "dws_realtime_alerts.alert_id"],
        ),
    )

    ticket_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sku_id: Mapped[str] = mapped_column(String(32), ForeignKey("dim_sku.sku_id"), nullable=False)
    alert_id: Mapped[Optional[str]] = mapped_column(CHAR(64), nullable=True)
    issue_description: Mapped[str] = mapped_column(String(1024), nullable=False)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False)
    owner_role: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")

    agent_suggestion: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    agent_model_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    human_confirmation_status: Mapped[str] = mapped_column(String(16), nullable=False, default="unreviewed")
    human_confirmed_at: Mapped[Optional[datetime]] = mapped_column(DATETIME(fsp=6), nullable=True)
    confirmation_note: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DATETIME(fsp=6), nullable=True)
    data_source: Mapped[str] = mapped_column(String(24), nullable=False)


class RelAlertReview(Base):
    __tablename__ = "rel_alert_reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["sku_id", "alert_id"],
            ["dws_realtime_alerts.sku_id", "dws_realtime_alerts.alert_id"],
        ),
        ForeignKeyConstraint(
            ["sku_id", "review_id"],
            ["ods_reviews.sku_id", "ods_reviews.review_id"],
        ),
    )

    alert_id: Mapped[str] = mapped_column(CHAR(64), primary_key=True)
    review_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    sku_id: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_role: Mapped[str] = mapped_column(String(16), nullable=False)
    linked_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), nullable=False)
    data_source: Mapped[str] = mapped_column(String(24), nullable=False)


class BizInventorySnapshot(Base):
    __tablename__ = "biz_inventory_snapshot"

    sku_id: Mapped[str] = mapped_column(String(32), ForeignKey("dim_sku.sku_id"), primary_key=True)
    data_source: Mapped[str] = mapped_column(String(24), primary_key=True)
    snapshot_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6), primary_key=True)

    on_hand_units: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_units: Mapped[int] = mapped_column(Integer, nullable=False)
    inbound_units: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    inbound_eta_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    lead_time_days: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    safety_stock_units: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
