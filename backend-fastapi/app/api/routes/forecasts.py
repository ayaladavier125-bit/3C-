from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.api_schemas import ReplenishmentItem, SkuForecastDetailResponse
from app.services.forecast_service import get_sku_forecast_detail, list_replenishment_items

router = APIRouter(prefix="/forecasts", tags=["销量预测与智能补货台"])


@router.get("/replenishment", response_model=list[ReplenishmentItem], summary="获取智能补货建议总表")
def read_replenishment_list(
    only_with_data: bool = Query(False, description="是否仅返回存在预测或库存数据的 SKU"),
    db: Session = Depends(get_db),
):
    return list_replenishment_items(db, only_with_data=only_with_data)


@router.get("/{sku_id}", response_model=SkuForecastDetailResponse, summary="获取指定 SKU 历史与未来 14 天置信区间预测曲线")
def read_sku_forecast(sku_id: str, db: Session = Depends(get_db)):
    detail = get_sku_forecast_detail(db, sku_id)
    if not detail:
        raise HTTPException(status_code=404, detail=f"未找到商品 {sku_id}")
    return detail
