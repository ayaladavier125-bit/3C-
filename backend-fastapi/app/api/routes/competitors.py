from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.entities import OdsCompetitorPrice
from app.schemas.api_schemas import (
    CompetitorListResponse,
    CompetitorSummary,
    CompetitorSyncRequest,
    CompetitorSyncResponse,
)
from app.services.competitor_service import (
    get_competitor_summary,
    load_watchlist,
    list_competitors,
    run_background_sync,
    sync_competitors,
)

router = APIRouter(prefix="/competitors", tags=["2026 实时竞品监控"])


@router.get("", response_model=CompetitorListResponse, summary="获取实时竞品价格与促销快照列表")
def read_competitors(
    sku_id: Optional[str] = Query(None, description="按关联自有 SKU 筛选"),
    only_promo: bool = Query(False, description="仅看含促销/折扣活动的竞品"),
    data_source: Optional[Literal["collector_fact", "mock_seed"]] = Query(
        None, description="按数据来源筛选（collector_fact 或 mock_seed）"
    ),
    only_below_our_price: bool = Query(False, description="仅看折算价低于我方参考价的威胁竞品"),
    db: Session = Depends(get_db),
):
    return list_competitors(
        db,
        sku_id=sku_id,
        only_promo=only_promo,
        data_source=data_source,
        only_below_our_price=only_below_our_price,
    )


@router.get("/summary", response_model=CompetitorSummary, summary="获取总览页竞品监控摘要聚合指标")
def read_competitors_summary(db: Session = Depends(get_db)):
    return get_competitor_summary(db)


@router.post("/sync", response_model=CompetitorSyncResponse, summary="触发实时竞品价格与促销同步")
async def trigger_competitors_sync(
    background_tasks: BackgroundTasks,
    payload: Optional[CompetitorSyncRequest] = Body(default=None),
    db: Session = Depends(get_db),
):
    req = payload or CompetitorSyncRequest()
    if req.async_mode:
        existing_count = int(
            db.scalar(select(func.count()).select_from(OdsCompetitorPrice)) or 0
        )
        watchlist = load_watchlist()
        attempted = (
            len([w for w in watchlist if w.get("sku_id") in set(req.sku_ids)])
            if req.sku_ids
            else len(watchlist)
        )
        background_tasks.add_task(
            run_background_sync,
            sku_ids=req.sku_ids,
            provider=req.provider,
            max_items_per_sku=req.max_items_per_sku,
        )
        return CompetitorSyncResponse(
            status="queued",
            provider_requested=req.provider,
            provider_used="background_task",
            synced_rows=0,
            skus_attempted=attempted,
            skus_succeeded=0,
            existing_snapshot_count=existing_count,
            synced_at=None,
            message="已提交后台异步竞品同步任务，请稍候刷新查看最新快照。",
            warnings=[],
        )

    return await sync_competitors(
        db,
        sku_ids=req.sku_ids,
        provider=req.provider,
        max_items_per_sku=req.max_items_per_sku,
    )
