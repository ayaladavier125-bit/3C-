from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.api_schemas import (
    TicketCreateRequest,
    TicketItem,
    TicketUpdateRequest,
)
from app.services.ticket_service import (
    create_ticket,
    delete_ticket,
    list_tickets,
    update_ticket,
)

router = APIRouter(prefix="/tickets", tags=["供应链/运营整改工单"])


@router.get("", response_model=list[TicketItem], summary="查询整改工单列表")
def read_tickets(
    status: Optional[str] = Query(None, description="pending / in_progress / closed"),
    sku_id: Optional[str] = Query(None),
    priority: Optional[str] = Query(None, description="high / medium / low"),
    db: Session = Depends(get_db),
):
    return list_tickets(db, status=status, sku_id=sku_id, priority=priority)


@router.post("", response_model=TicketItem, status_code=201, summary="新建或由 AI 派发整改工单")
def post_ticket(payload: TicketCreateRequest, db: Session = Depends(get_db)):
    return create_ticket(db, payload)


@router.patch("/{ticket_id}", response_model=TicketItem, summary="更新工单流转状态或人工确认结果")
def patch_ticket(
    ticket_id: str,
    payload: TicketUpdateRequest,
    db: Session = Depends(get_db),
):
    return update_ticket(db, ticket_id, payload)


@router.delete("/{ticket_id}", status_code=204, summary="删除整改工单")
def remove_ticket(ticket_id: str, db: Session = Depends(get_db)):
    ok = delete_ticket(db, ticket_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"工单 {ticket_id} 不存在")
    return None
