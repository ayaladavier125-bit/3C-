from datetime import datetime
from math import ceil
from typing import Optional

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.constants import CATEGORY_LABELS
from app.models.entities import (
    BizInventorySnapshot,
    DimSku,
    DwsSkuDailyMetric,
    MlDemandForecast,
)
from app.schemas.api_schemas import (
    DailyMetricPoint,
    ForecastPoint,
    InventorySnapshotView,
    ReplenishmentItem,
    SkuForecastDetailResponse,
)


def _to_float(val) -> Optional[float]:
    return float(val) if val is not None else None


def get_latest_inventory_map(db: Session, sku_ids: Optional[list[str]] = None) -> dict[str, BizInventorySnapshot]:
    subq = (
        select(
            BizInventorySnapshot.sku_id,
            func.max(BizInventorySnapshot.snapshot_at).label("max_ts"),
        )
        .group_by(BizInventorySnapshot.sku_id)
        .subquery()
    )
    stmt = select(BizInventorySnapshot).join(
        subq,
        (BizInventorySnapshot.sku_id == subq.c.sku_id)
        & (BizInventorySnapshot.snapshot_at == subq.c.max_ts),
    )
    if sku_ids is not None:
        if not sku_ids:
            return {}
        stmt = stmt.where(BizInventorySnapshot.sku_id.in_(sku_ids))

    rows = db.scalars(stmt).all()
    # 若同时间存在多个 data_source，优先 seller_inventory_fact，其次 mock_seed
    result: dict[str, BizInventorySnapshot] = {}
    for row in rows:
        existing = result.get(row.sku_id)
        if existing is None or (
            existing.data_source == "mock_seed" and row.data_source == "seller_inventory_fact"
        ):
            result[row.sku_id] = row
    return result


def build_inventory_view(inv: Optional[BizInventorySnapshot]) -> Optional[InventorySnapshotView]:
    if inv is None:
        return None
    available = inv.on_hand_units - inv.reserved_units
    inbound = inv.inbound_units or 0
    return InventorySnapshotView(
        sku_id=inv.sku_id,
        snapshot_at=inv.snapshot_at,
        on_hand_units=inv.on_hand_units,
        reserved_units=inv.reserved_units,
        available_units=available,
        inbound_units=inbound,
        inbound_eta_date=inv.inbound_eta_date,
        inventory_position=available + inbound,
        lead_time_days=inv.lead_time_days,
        safety_stock_units=inv.safety_stock_units,
        data_source=inv.data_source,
    )


def get_latest_forecast_points(db: Session, sku_id: str) -> tuple[Optional[datetime], list[MlDemandForecast]]:
    """获取单个 SKU 最新生成批次的预测点，避免多批次日期重复。"""
    latest_row = db.execute(
        select(
            MlDemandForecast.generated_at,
            MlDemandForecast.data_source,
            MlDemandForecast.model_version,
            MlDemandForecast.target_type,
        )
        .where(MlDemandForecast.sku_id == sku_id)
        .order_by(
            desc(MlDemandForecast.generated_at),
            # 优先真实模型预测
            (MlDemandForecast.data_source == "model_prediction").desc(),
        )
        .limit(1)
    ).first()

    if not latest_row:
        return None, []

    gen_at, data_source, model_version, target_type = latest_row
    points = db.scalars(
        select(MlDemandForecast)
        .where(
            MlDemandForecast.sku_id == sku_id,
            MlDemandForecast.generated_at == gen_at,
            MlDemandForecast.data_source == data_source,
            MlDemandForecast.model_version == model_version,
            MlDemandForecast.target_type == target_type,
        )
        .order_by(MlDemandForecast.forecast_date.asc())
    ).all()
    return gen_at, list(points)


def compute_replenishment_item(
    sku: DimSku,
    inv: Optional[BizInventorySnapshot],
    forecast_gen_at: Optional[datetime],
    forecast_rows: list[MlDemandForecast],
    review_cycle_days: Optional[int] = None,
) -> ReplenishmentItem:
    settings = get_settings()
    review_days = review_cycle_days if review_cycle_days is not None else settings.default_protection_review_days

    has_forecast = len(forecast_rows) > 0
    has_inventory = inv is not None

    forecast_7d_sum: Optional[float] = None
    forecast_14d_sum: Optional[float] = None
    target_type: Optional[str] = None
    model_version: Optional[str] = None

    if has_forecast:
        target_type = forecast_rows[0].target_type
        model_version = forecast_rows[0].model_version
        forecast_7d_sum = round(
            sum(float(r.predicted_value) for r in forecast_rows if r.horizon_day <= 7), 2
        )
        forecast_14d_sum = round(
            sum(float(r.predicted_value) for r in forecast_rows if r.horizon_day <= 14), 2
        )

    on_hand = inv.on_hand_units if inv else None
    reserved = inv.reserved_units if inv else None
    available = (inv.on_hand_units - inv.reserved_units) if inv else None
    inbound = (inv.inbound_units or 0) if inv else None
    inbound_eta = inv.inbound_eta_date if inv else None
    inv_pos = (available + inbound) if (available is not None and inbound is not None) else None
    lead_time = inv.lead_time_days if inv else None
    safety_stock = inv.safety_stock_units if inv else None

    protection_days: Optional[int] = None
    protection_demand: Optional[float] = None
    target_stock: Optional[float] = None
    suggested_replenishment: Optional[int] = None
    days_of_supply: Optional[float] = None
    stock_status = "unknown"
    note = ""

    if has_inventory and has_forecast:
        # 可用库存已扣减 reserved_units，避免重复扣减（见 3C业务指标口径.md）
        prot_days_raw = (lead_time or 7) + review_days
        protection_days = min(prot_days_raw, max(r.horizon_day for r in forecast_rows))
        protection_demand = round(
            sum(float(r.predicted_value) for r in forecast_rows if r.horizon_day <= protection_days),
            2,
        )
        ss = safety_stock or 0
        target_stock = round(protection_demand + ss, 2)
        suggested_replenishment = max(0, ceil(target_stock - (inv_pos or 0)))

        # 计算可用库存（含在途前）预计可售天数
        cum = 0.0
        dos = 0.0
        for row in forecast_rows:
            daily_val = float(row.predicted_value)
            if daily_val <= 0:
                dos += 1.0
                continue
            if cum + daily_val <= (available or 0):
                cum += daily_val
                dos += 1.0
            else:
                remaining = max(0.0, (available or 0) - cum)
                dos += remaining / daily_val
                break
        days_of_supply = round(dos, 1)

        if available is not None and safety_stock is not None and (available <= safety_stock or days_of_supply < 5.0):
            stock_status = "critical"
        elif suggested_replenishment > 0 or (days_of_supply is not None and days_of_supply < (lead_time or 7)):
            stock_status = "warning"
        else:
            stock_status = "healthy"

        basis_tag = "模拟销量预测（mock_seed）" if target_type == "simulated_sales_units" else f"预测目标 {target_type}"
        note = (
            f"基于{basis_tag}；保护期 {protection_days} 天（交期 {lead_time or 7} 天 + 复查 {review_days} 天），"
            f"库存位置 = 可用库存({available}) + 在途({inbound}) = {inv_pos} 件。"
        )
    elif has_inventory and not has_forecast:
        if available is not None and safety_stock is not None:
            if available <= safety_stock:
                stock_status = "critical"
            elif available <= safety_stock * 1.5:
                stock_status = "warning"
            else:
                stock_status = "healthy"
        note = "存在库存快照，但缺少该 SKU 的 14 天销量预测数据，暂无法计算建议补货量。"
    elif has_forecast and not has_inventory:
        note = "存在 14 天需求预测，但缺少运营库存快照（biz_inventory_snapshot），暂无法计算库存位置与补货量。"
    else:
        note = "当前缺少库存快照与销量预测数据，仅可用于评论热度观察。"

    return ReplenishmentItem(
        sku_id=sku.sku_id,
        title=sku.title,
        category=sku.category,
        category_zh=CATEGORY_LABELS.get(sku.category, sku.category),
        reference_price=_to_float(sku.reference_price),
        currency=sku.currency,
        has_forecast=has_forecast,
        has_inventory=has_inventory,
        target_type=target_type,
        model_version=model_version,
        forecast_generated_at=forecast_gen_at,
        forecast_7d_sum=forecast_7d_sum,
        forecast_14d_sum=forecast_14d_sum,
        on_hand_units=on_hand,
        reserved_units=reserved,
        available_units=available,
        inbound_units=inbound,
        inbound_eta_date=inbound_eta,
        inventory_position=inv_pos,
        lead_time_days=lead_time,
        protection_days=protection_days,
        protection_demand=protection_demand,
        safety_stock_units=safety_stock,
        target_stock_units=target_stock,
        suggested_replenishment_units=suggested_replenishment,
        days_of_supply=days_of_supply,
        stock_status=stock_status,
        calculation_note=note,
    )


def list_replenishment_items(db: Session, only_with_data: bool = False) -> list[ReplenishmentItem]:
    skus = db.scalars(select(DimSku).where(DimSku.status == "active").order_by(DimSku.sku_id.asc())).all()
    inv_map = get_latest_inventory_map(db)

    items: list[ReplenishmentItem] = []
    for sku in skus:
        gen_at, f_rows = get_latest_forecast_points(db, sku.sku_id)
        inv = inv_map.get(sku.sku_id)
        if only_with_data and not f_rows and inv is None:
            continue
        items.append(compute_replenishment_item(sku, inv, gen_at, f_rows))

    # 排序：高危断货优先，其次预警，其次有预测数据的商品
    order_rank = {"critical": 0, "warning": 1, "healthy": 2, "unknown": 3}
    items.sort(
        key=lambda x: (
            order_rank.get(x.stock_status, 9),
            -(x.suggested_replenishment_units or 0),
            not x.has_forecast,
            not x.has_inventory,
            x.sku_id,
        )
    )
    return items


def get_sku_forecast_detail(db: Session, sku_id: str) -> Optional[SkuForecastDetailResponse]:
    sku = db.get(DimSku, sku_id)
    if not sku:
        return None
    inv_map = get_latest_inventory_map(db, [sku_id])
    inv = inv_map.get(sku_id)
    gen_at, f_rows = get_latest_forecast_points(db, sku_id)
    rep = compute_replenishment_item(sku, inv, gen_at, f_rows)

    daily_rows = db.scalars(
        select(DwsSkuDailyMetric)
        .where(DwsSkuDailyMetric.sku_id == sku_id)
        .order_by(DwsSkuDailyMetric.metric_date.asc())
    ).all()
    # 去重同一天多来源（优先 seller_join -> derived_review -> mock_seed）
    by_date: dict = {}
    priority = {"seller_join": 3, "derived_review": 2, "mock_seed": 1}
    for r in daily_rows:
        prev = by_date.get(r.metric_date)
        if prev is None or priority.get(r.data_source, 0) > priority.get(prev.data_source, 0):
            by_date[r.metric_date] = r

    history_points: list[DailyMetricPoint] = []
    for m_date in sorted(by_date.keys()):
        r = by_date[m_date]
        sales_units = r.actual_sales_units if r.actual_sales_units is not None else r.simulated_sales_units
        sales_basis = (
            "actual_sales_units"
            if r.actual_sales_units is not None
            else ("simulated_sales_units" if r.simulated_sales_units is not None else "review_count_proxy")
        )
        history_points.append(
            DailyMetricPoint(
                metric_date=r.metric_date,
                review_count=r.review_count,
                negative_review_count=r.negative_review_count,
                avg_rating=_to_float(r.avg_rating),
                negative_rate=_to_float(r.negative_rate),
                review_count_7d=r.review_count_7d,
                avg_rating_7d=_to_float(r.avg_rating_7d),
                negative_rate_7d=_to_float(r.negative_rate_7d),
                negative_rate_delta_7d=_to_float(r.negative_rate_delta_7d),
                sales_units=sales_units,
                sales_basis=sales_basis,
            )
        )

    forecast_points = [
        ForecastPoint(
            forecast_date=r.forecast_date,
            horizon_day=r.horizon_day,
            predicted_value=float(r.predicted_value),
            lower_bound=_to_float(r.lower_bound),
            upper_bound=_to_float(r.upper_bound),
            target_type=r.target_type,
            model_version=r.model_version,
        )
        for r in f_rows
    ]

    return SkuForecastDetailResponse(
        sku_id=sku.sku_id,
        title=sku.title,
        category_zh=CATEGORY_LABELS.get(sku.category, sku.category),
        replenishment=rep,
        history_points=history_points,
        forecast_points=forecast_points,
    )
