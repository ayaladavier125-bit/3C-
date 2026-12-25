from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.api_schemas import (
    AlertDetailResponse,
    AlertItem,
    AlertStatusUpdateRequest,
)
from app.services.alert_service import (
    get_alert_detail,
    list_alerts,
    update_alert_status,
)

router = APIRouter(prefix="/alerts", tags=["实时商情预警雷达"])


@router.get("", response_model=list[AlertItem], summary="获取实时商情预警列表")
def read_alerts(
    status: Optional[str] = Query(None, description="open / acknowledged / resolved"),
    severity: Optional[str] = Query(None, description="high / medium / low"),
    sku_id: Optional[str] = Query(None, description="按 SKU 筛选"),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    return list_alerts(db, status=status, severity=severity, sku_id=sku_id, limit=limit)


@router.get("/{alert_id}", response_model=AlertDetailResponse, summary="获取单条告警详情与触发差评证据")
def read_alert_detail(alert_id: str, db: Session = Depends(get_db)):
    detail = get_alert_detail(db, alert_id)
    if not detail:
        raise HTTPException(status_code=404, detail=f"告警 {alert_id} 不存在")
    return detail


@router.patch("/{alert_id}/status", response_model=AlertItem, summary="更新告警响应状态")
def patch_alert_status(
    alert_id: str,
    payload: AlertStatusUpdateRequest,
    db: Session = Depends(get_db),
):
    updated = update_alert_status(db, alert_id, payload.status)
    if not updated:
        raise HTTPException(status_code=404, detail=f"告警 {alert_id} 不存在")
    return updated
