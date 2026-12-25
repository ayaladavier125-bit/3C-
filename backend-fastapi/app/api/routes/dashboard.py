from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.api_schemas import (
    DashboardOverviewResponse,
    DefectBreakdownItem,
    SkuRankingItem,
)
from app.services.metrics_service import (
    get_dashboard_overview,
    get_defect_breakdown,
    get_sku_rankings,
)

router = APIRouter(prefix="/dashboard", tags=["经营总览驾驶舱"])


@router.get("/overview", response_model=DashboardOverviewResponse, summary="获取经营总览驾驶舱核心数据")
def read_dashboard_overview(
    return_rate_drop: Optional[float] = Query(None, ge=0.0, le=0.5, description="预计退货率压降幅度（情景假设）"),
    net_loss_ratio: Optional[float] = Query(None, ge=0.1, le=2.0, description="单笔退货净损失占客单价比例"),
    rectification_cost_usd: Optional[float] = Query(None, ge=0.0, description="整改成本估算（USD）"),
    db: Session = Depends(get_db),
):
    return get_dashboard_overview(
        db,
        return_rate_drop=return_rate_drop,
        net_loss_ratio=net_loss_ratio,
        rectification_cost_usd=rectification_cost_usd,
    )


@router.get("/defects", response_model=list[DefectBreakdownItem], summary="获取全盘或指定 SKU 的缺陷归因分布")
def read_defect_breakdown(
    sku_id: Optional[str] = Query(None, description="可选 SKU ID"),
    include_positive: bool = Query(False, description="是否包含纯正向好评"),
    db: Session = Depends(get_db),
):
    return get_defect_breakdown(db, sku_id=sku_id, include_positive=include_positive)


@router.get("/rankings", response_model=dict[str, list[SkuRankingItem]], summary="获取红黑榜 SKU 排行")
def read_sku_rankings(
    limit: int = Query(8, ge=1, le=30),
    db: Session = Depends(get_db),
):
    black_list, red_list = get_sku_rankings(db, limit=limit)
    return {"black_list": black_list, "red_list": red_list}
