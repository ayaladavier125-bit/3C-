from typing import Optional

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.constants import CATEGORY_LABELS, DEFECT_LABELS
from app.models.entities import (
    DimSku,
    DwsRealtimeAlert,
    DwsSkuDailyMetric,
    MlReviewDefect,
    OdsCompetitorPrice,
    OdsReview,
)
from app.schemas.api_schemas import (
    CompetitorPriceItem,
    DailyMetricPoint,
    ReviewWithDefectItem,
    SkuDetailResponse,
    SkuListItem,
    SkuListResponse,
)
from app.services.forecast_service import (
    build_inventory_view,
    compute_replenishment_item,
    get_latest_forecast_points,
    get_latest_inventory_map,
)
from app.services.metrics_service import (
    get_defect_breakdown,
    get_latest_daily_metrics_map,
)


def _to_float(v) -> Optional[float]:
    return float(v) if v is not None else None


def list_skus(
    db: Session,
    category: Optional[str] = None,
    status: Optional[str] = None,
    keyword: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
) -> SkuListResponse:
    stmt = select(DimSku).order_by(DimSku.sku_id.asc())
    if category:
        stmt = stmt.where(DimSku.category == category)
    if status:
        stmt = stmt.where(DimSku.status == status)
    if keyword:
        kw = f"%{keyword.strip()}%"
        stmt = stmt.where(
            DimSku.sku_id.ilike(kw)
            | DimSku.title.ilike(kw)
            | DimSku.parent_asin.ilike(kw)
        )

    all_skus = db.scalars(stmt).all()
    total = len(all_skus)
    offset = (page - 1) * page_size
    page_skus = all_skus[offset : offset + page_size]

    _, latest_map = get_latest_daily_metrics_map(db)
    inv_map = get_latest_inventory_map(db, [s.sku_id for s in page_skus])

    active_alerts = db.scalars(
        select(DwsRealtimeAlert).where(DwsRealtimeAlert.status.in_(["open", "acknowledged"]))
    ).all()
    alert_count_map: dict[str, int] = {}
    for a in active_alerts:
        alert_count_map[a.sku_id] = alert_count_map.get(a.sku_id, 0) + 1

    items: list[SkuListItem] = []
    for s in page_skus:
        m = latest_map.get(s.sku_id)
        inv = inv_map.get(s.sku_id)
        gen_at, f_rows = get_latest_forecast_points(db, s.sku_id)
        rep = compute_replenishment_item(s, inv, gen_at, f_rows)
        items.append(
            SkuListItem(
                sku_id=s.sku_id,
                asin=s.asin,
                parent_asin=s.parent_asin,
                title=s.title,
                category=s.category,
                category_zh=CATEGORY_LABELS.get(s.category, s.category),
                brand=s.brand,
                reference_price=_to_float(s.reference_price),
                currency=s.currency,
                status=s.status,
                data_source=s.data_source,
                latest_metric_date=m.metric_date if m else None,
                review_count=m.review_count if m else 0,
                negative_review_count=m.negative_review_count if m else 0,
                avg_rating=_to_float(m.avg_rating) if m else None,
                negative_rate=_to_float(m.negative_rate) if m else None,
                negative_rate_7d=_to_float(m.negative_rate_7d) if m else None,
                active_alert_count=alert_count_map.get(s.sku_id, 0),
                available_units=rep.available_units,
                safety_stock_units=rep.safety_stock_units,
                stock_status=rep.stock_status,
            )
        )

    return SkuListResponse(total=total, items=items)


def get_sku_detail(db: Session, sku_id: str) -> Optional[SkuDetailResponse]:
    sku = db.get(DimSku, sku_id)
    if not sku:
        return None

    _, latest_map = get_latest_daily_metrics_map(db)
    inv_map = get_latest_inventory_map(db, [sku_id])
    inv = inv_map.get(sku_id)
    gen_at, f_rows = get_latest_forecast_points(db, sku_id)
    rep = compute_replenishment_item(sku, inv, gen_at, f_rows)
    active_alert_cnt = len(
        db.scalars(
            select(DwsRealtimeAlert).where(
                DwsRealtimeAlert.sku_id == sku_id,
                DwsRealtimeAlert.status.in_(["open", "acknowledged"]),
            )
        ).all()
    )
    m = latest_map.get(sku_id)
    sku_summary = SkuListItem(
        sku_id=sku.sku_id,
        asin=sku.asin,
        parent_asin=sku.parent_asin,
        title=sku.title,
        category=sku.category,
        category_zh=CATEGORY_LABELS.get(sku.category, sku.category),
        brand=sku.brand,
        reference_price=_to_float(sku.reference_price),
        currency=sku.currency,
        status=sku.status,
        data_source=sku.data_source,
        latest_metric_date=m.metric_date if m else None,
        review_count=m.review_count if m else 0,
        negative_review_count=m.negative_review_count if m else 0,
        avg_rating=_to_float(m.avg_rating) if m else None,
        negative_rate=_to_float(m.negative_rate) if m else None,
        negative_rate_7d=_to_float(m.negative_rate_7d) if m else None,
        active_alert_count=active_alert_cnt,
        available_units=rep.available_units,
        safety_stock_units=rep.safety_stock_units,
        stock_status=rep.stock_status,
    )

    daily_rows = db.scalars(
        select(DwsSkuDailyMetric)
        .where(DwsSkuDailyMetric.sku_id == sku_id)
        .order_by(DwsSkuDailyMetric.metric_date.asc())
    ).all()
    daily_points = [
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
            sales_units=r.actual_sales_units
            if r.actual_sales_units is not None
            else r.simulated_sales_units,
            sales_basis="actual_sales_units"
            if r.actual_sales_units is not None
            else ("simulated_sales_units" if r.simulated_sales_units is not None else "review_count_proxy"),
        )
        for r in daily_rows
    ]

    comp_rows = db.scalars(
        select(OdsCompetitorPrice)
        .where(OdsCompetitorPrice.sku_id == sku_id)
        .order_by(desc(OdsCompetitorPrice.collected_at))
        .limit(20)
    ).all()
    comp_items = [
        CompetitorPriceItem(
            competitor_id=c.competitor_id,
            competitor_name=c.competitor_name,
            source_site=c.source_site,
            product_url=c.product_url,
            collected_at=c.collected_at,
            price_amount=float(c.price_amount),
            original_currency=c.original_currency,
            fx_rate=_to_float(c.fx_rate),
            converted_amount=_to_float(c.converted_amount),
            converted_currency=c.converted_currency,
            list_price_amount=_to_float(c.list_price_amount),
            discount_rate=_to_float(c.discount_rate),
            promo_tag=c.promo_tag,
            data_source=c.data_source,
        )
        for c in comp_rows
    ]

    rev_rows = db.scalars(
        select(OdsReview)
        .where(OdsReview.sku_id == sku_id)
        .order_by(desc(OdsReview.reviewed_at))
        .limit(25)
    ).all()
    rev_ids = [r.review_id for r in rev_rows]
    defect_map: dict[str, MlReviewDefect] = {}
    if rev_ids:
        d_rows = db.scalars(
            select(MlReviewDefect)
            .where(MlReviewDefect.review_id.in_(rev_ids))
            .order_by(desc(MlReviewDefect.inferred_at))
        ).all()
        for d in d_rows:
            if d.review_id not in defect_map:
                defect_map[d.review_id] = d

    recent_reviews = [
        ReviewWithDefectItem(
            review_id=r.review_id,
            sku_id=r.sku_id,
            rating=r.rating,
            review_text=r.review_text,
            verified_purchase=r.verified_purchase,
            reviewed_at=r.reviewed_at,
            sentiment=defect_map[r.review_id].sentiment if r.review_id in defect_map else None,
            defect_label=defect_map[r.review_id].defect_label if r.review_id in defect_map else None,
            defect_name_zh=DEFECT_LABELS.get(
                defect_map[r.review_id].defect_label, defect_map[r.review_id].defect_label
            )
            if r.review_id in defect_map
            else None,
            risk_level=defect_map[r.review_id].risk_level if r.review_id in defect_map else None,
            confidence=_to_float(defect_map[r.review_id].confidence)
            if r.review_id in defect_map
            else None,
        )
        for r in rev_rows
    ]

    return SkuDetailResponse(
        sku=sku_summary,
        daily_metrics=daily_points,
        defect_breakdown=get_defect_breakdown(db, sku_id=sku_id, include_positive=False),
        competitor_prices=comp_items,
        inventory=build_inventory_view(inv),
        recent_reviews=recent_reviews,
    )
