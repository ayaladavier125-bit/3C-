from collections import Counter
from datetime import date
from typing import Optional

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.constants import CATEGORY_LABELS, DEFECT_LABELS
from app.models.entities import (
    BizActionTicket,
    DimSku,
    DwsRealtimeAlert,
    DwsSkuDailyMetric,
    MlReviewDefect,
)
from app.schemas.api_schemas import (
    DashboardKpiSummary,
    DashboardOverviewResponse,
    DefectBreakdownItem,
    RoiAssumptionMeta,
    SkuRankingItem,
)
from app.services.alert_service import list_alerts
from app.services.forecast_service import list_replenishment_items


def _to_float(v) -> Optional[float]:
    return float(v) if v is not None else None


def get_latest_daily_metrics_map(db: Session) -> tuple[Optional[date], dict[str, DwsSkuDailyMetric]]:
    max_date = db.scalar(select(func.max(DwsSkuDailyMetric.metric_date)))
    if not max_date:
        return None, {}

    rows = db.scalars(
        select(DwsSkuDailyMetric).where(DwsSkuDailyMetric.metric_date == max_date)
    ).all()

    priority = {"seller_join": 3, "derived_review": 2, "mock_seed": 1}
    result: dict[str, DwsSkuDailyMetric] = {}
    for r in rows:
        prev = result.get(r.sku_id)
        if prev is None or priority.get(r.data_source, 0) > priority.get(prev.data_source, 0):
            result[r.sku_id] = r
    return max_date, result


def get_defect_breakdown(
    db: Session,
    sku_id: Optional[str] = None,
    include_positive: bool = False,
) -> list[DefectBreakdownItem]:
    stmt = select(MlReviewDefect)
    if sku_id:
        stmt = stmt.where(MlReviewDefect.sku_id == sku_id)
    if not include_positive:
        stmt = stmt.where(MlReviewDefect.defect_label != "positive_praise")

    rows = db.scalars(stmt).all()
    # 按 review_id 去重（保留最新推断记录）
    latest_by_review: dict[str, MlReviewDefect] = {}
    for r in rows:
        prev = latest_by_review.get(r.review_id)
        if prev is None or r.inferred_at > prev.inferred_at:
            latest_by_review[r.review_id] = r

    deduped = list(latest_by_review.values())
    total = len(deduped)
    if total == 0:
        return []

    counts: Counter[str] = Counter()
    high_counts: Counter[str] = Counter()
    for r in deduped:
        counts[r.defect_label] += 1
        if r.risk_level == "high":
            high_counts[r.defect_label] += 1

    items = [
        DefectBreakdownItem(
            defect_label=label,
            defect_name_zh=DEFECT_LABELS.get(label, label),
            review_count=cnt,
            ratio=round(cnt / total, 4),
            high_risk_count=high_counts[label],
        )
        for label, cnt in counts.most_common()
    ]
    return items


def _primary_defect_by_sku(db: Session) -> dict[str, str]:
    rows = db.scalars(
        select(MlReviewDefect).where(MlReviewDefect.defect_label != "positive_praise")
    ).all()
    per_sku: dict[str, Counter[str]] = {}
    for r in rows:
        per_sku.setdefault(r.sku_id, Counter())[r.defect_label] += 1
    return {sku_id: counter.most_common(1)[0][0] for sku_id, counter in per_sku.items() if counter}


def get_sku_rankings(
    db: Session,
    limit: int = 8,
) -> tuple[list[SkuRankingItem], list[SkuRankingItem]]:
    max_date, latest_map = get_latest_daily_metrics_map(db)
    skus = db.scalars(select(DimSku).where(DimSku.status == "active")).all()
    primary_defects = _primary_defect_by_sku(db)

    all_items: list[SkuRankingItem] = []
    for sku in skus:
        m = latest_map.get(sku.sku_id)
        if not m or m.review_count == 0:
            continue
        neg_rate = _to_float(m.negative_rate) or 0.0
        if neg_rate >= 0.5 or m.negative_review_count >= 3:
            risk = "high"
        elif neg_rate >= 0.2:
            risk = "medium"
        else:
            risk = "low"
        p_def = primary_defects.get(sku.sku_id)
        all_items.append(
            SkuRankingItem(
                sku_id=sku.sku_id,
                parent_asin=sku.parent_asin,
                title=sku.title,
                category=sku.category,
                category_zh=CATEGORY_LABELS.get(sku.category, sku.category),
                reference_price=_to_float(sku.reference_price),
                currency=sku.currency,
                metric_date=m.metric_date,
                review_count=m.review_count,
                negative_review_count=m.negative_review_count,
                avg_rating=_to_float(m.avg_rating),
                negative_rate=_to_float(m.negative_rate),
                negative_rate_7d=_to_float(m.negative_rate_7d),
                negative_rate_delta_7d=_to_float(m.negative_rate_delta_7d),
                primary_defect=p_def,
                primary_defect_zh=DEFECT_LABELS.get(p_def, p_def) if p_def else None,
                risk_level=risk,  # type: ignore[arg-type]
            )
        )

    # 黑榜：差评数高、差评率高优先
    black_list = sorted(
        [x for x in all_items if x.negative_review_count > 0],
        key=lambda x: (-(x.negative_review_count), -(x.negative_rate or 0.0), x.avg_rating or 5.0),
    )[:limit]

    # 红榜：高评分、低差评率、评论数较高优先
    red_list = sorted(
        [x for x in all_items if (x.negative_rate or 0.0) == 0.0 and (x.avg_rating or 0.0) >= 4.0],
        key=lambda x: (-(x.avg_rating or 0.0), -x.review_count, x.sku_id),
    )[:limit]

    return black_list, red_list


def get_dashboard_overview(
    db: Session,
    return_rate_drop: Optional[float] = None,
    net_loss_ratio: Optional[float] = None,
    rectification_cost_usd: Optional[float] = None,
) -> DashboardOverviewResponse:
    settings = get_settings()
    drop_assumption = (
        return_rate_drop
        if return_rate_drop is not None
        else settings.default_return_rate_drop_assumption
    )
    loss_ratio = (
        net_loss_ratio
        if net_loss_ratio is not None
        else settings.default_net_loss_per_return_ratio
    )
    rect_cost = (
        rectification_cost_usd
        if rectification_cost_usd is not None
        else settings.default_rectification_cost_usd
    )

    all_skus = db.scalars(select(DimSku)).all()
    active_skus = [s for s in all_skus if s.status == "active"]
    sku_map = {s.sku_id: s for s in all_skus}

    ref_date, latest_metrics = get_latest_daily_metrics_map(db)
    total_reviews = sum(m.review_count for m in latest_metrics.values())
    neg_reviews = sum(m.negative_review_count for m in latest_metrics.values())

    weighted_rating_sum = sum(
        float(m.avg_rating) * m.review_count
        for m in latest_metrics.values()
        if m.avg_rating is not None and m.review_count > 0
    )
    overall_neg_rate = round(neg_reviews / total_reviews, 4) if total_reviews > 0 else None
    overall_avg_rating = round(weighted_rating_sum / total_reviews, 2) if total_reviews > 0 else None

    alerts = list_alerts(db, limit=20)
    active_alerts = [a for a in alerts if a.status in ("open", "acknowledged")]

    replenishment = list_replenishment_items(db, only_with_data=False)
    stockout_risk_count = sum(1 for r in replenishment if r.stock_status in ("critical", "warning"))

    tickets = db.scalars(select(BizActionTicket)).all()
    open_tickets = sum(1 for t in tickets if t.status == "pending")
    in_progress_tickets = sum(1 for t in tickets if t.status == "in_progress")
    closed_tickets = sum(1 for t in tickets if t.status == "closed")

    black_list, red_list = get_sku_rankings(db, limit=6)
    high_risk_sku_ids = {x.sku_id for x in black_list if x.risk_level == "high"}
    high_risk_sku_ids.update(a.sku_id for a in active_alerts if a.severity == "high")

    # 严格按 3C业务指标口径.md 计算预计退货损失、可挽回损失与 ROI（基于明确情景假设）
    # 优先使用有 14 天预测销量的 SKU；对触发高危告警但暂无预测表的 SKU，使用明确情景假设（14天基准销量=高危SKU近期日评热度×4×14）并写入 basis_note
    rep_map = {r.sku_id: r for r in replenishment}
    est_return_loss = 0.0
    recoverable_loss = 0.0
    evaluated_skus: list[str] = []

    target_sku_ids = set(high_risk_sku_ids) | {r.sku_id for r in replenishment if r.has_forecast}
    for sid in target_sku_ids:
        sku = sku_map.get(sid)
        if not sku or sku.reference_price is None:
            continue
        price = float(sku.reference_price)
        rep = rep_map.get(sid)
        if rep and rep.forecast_14d_sum and rep.forecast_14d_sum > 0:
            est_14d_units = rep.forecast_14d_sum
        else:
            m = latest_metrics.get(sid)
            daily_rev = m.review_count if m and m.review_count > 0 else 2
            est_14d_units = daily_rev * 4.0 * 14.0

        m = latest_metrics.get(sid)
        # 预计退货率基准：结合高危差评率映射（上限 25% 保守情景）
        neg_r = float(m.negative_rate) if (m and m.negative_rate is not None) else 0.08
        est_ret_rate = min(0.25, max(0.05, neg_r * 0.22))
        net_loss_per_return = price * loss_ratio

        est_return_loss += est_14d_units * est_ret_rate * net_loss_per_return
        recoverable_loss += est_14d_units * drop_assumption * net_loss_per_return
        evaluated_skus.append(sid)

    roi_calculable = rect_cost > 0 and len(evaluated_skus) > 0
    est_return_loss_out = round(est_return_loss, 2) if evaluated_skus else None
    recoverable_loss_out = round(recoverable_loss, 2) if evaluated_skus else None
    est_roi_out = (
        round((recoverable_loss - rect_cost) / rect_cost, 2)
        if roi_calculable
        else None
    )

    assumption = RoiAssumptionMeta(
        currency="USD",
        return_rate_drop_assumption=drop_assumption,
        net_loss_per_return_ratio=loss_ratio,
        rectification_cost_usd=rect_cost,
        basis_note=(
            f"基于 14 天周期与 USD 币种情景假设（覆盖 {len(evaluated_skus)} 个核心/高危 SKU）："
            f"预计退货率降幅 {drop_assumption * 100:.1f}%，单笔退货净损失按客单价×{loss_ratio:.2f} 估算，"
            f"单轮包装/质检整改成本假设 ${rect_cost:.0f}。"
        ),
    )

    kpi = DashboardKpiSummary(
        reference_date=ref_date,
        active_sku_count=len(active_skus),
        total_sku_count=len(all_skus),
        total_reviews_window=total_reviews,
        negative_reviews_window=neg_reviews,
        overall_negative_rate=overall_neg_rate,
        overall_avg_rating=overall_avg_rating,
        open_or_active_alerts=len(active_alerts),
        high_risk_sku_count=len(high_risk_sku_ids),
        stockout_risk_sku_count=stockout_risk_count,
        open_ticket_count=open_tickets,
        in_progress_ticket_count=in_progress_tickets,
        closed_ticket_count=closed_tickets,
        estimated_return_loss_usd=est_return_loss_out,
        recoverable_return_loss_usd=recoverable_loss_out,
        estimated_roi=est_roi_out,
        roi_calculable=roi_calculable,
        roi_assumption=assumption,
    )

    return DashboardOverviewResponse(
        kpi=kpi,
        defect_breakdown=get_defect_breakdown(db, include_positive=False),
        black_list_skus=black_list,
        red_list_skus=red_list,
        recent_alerts=alerts[:6],
    )
