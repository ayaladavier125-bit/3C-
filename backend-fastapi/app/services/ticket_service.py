from datetime import datetime, timezone
from typing import Optional
import uuid

from fastapi import HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.constants import (
    CONFIRMATION_STATUS_LABELS,
    OWNER_ROLE_LABELS,
    TICKET_STATUS_LABELS,
)
from app.models.entities import BizActionTicket, DimSku, DwsRealtimeAlert
from app.schemas.api_schemas import (
    TicketCreateRequest,
    TicketItem,
    TicketUpdateRequest,
)


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _to_ticket_item(t: BizActionTicket, sku_title: str) -> TicketItem:
    return TicketItem(
        ticket_id=t.ticket_id,
        sku_id=t.sku_id,
        sku_title=sku_title,
        alert_id=t.alert_id,
        issue_description=t.issue_description,
        recommended_action=t.recommended_action,
        priority=t.priority,  # type: ignore[arg-type]
        owner_role=t.owner_role,
        owner_role_zh=OWNER_ROLE_LABELS.get(t.owner_role, t.owner_role),
        status=t.status,  # type: ignore[arg-type]
        status_zh=TICKET_STATUS_LABELS.get(t.status, t.status),
        agent_suggestion=t.agent_suggestion,
        agent_model_version=t.agent_model_version,
        human_confirmation_status=t.human_confirmation_status,  # type: ignore[arg-type]
        human_confirmation_status_zh=CONFIRMATION_STATUS_LABELS.get(
            t.human_confirmation_status, t.human_confirmation_status
        ),
        human_confirmed_at=t.human_confirmed_at,
        confirmation_note=t.confirmation_note,
        created_at=t.created_at,
        updated_at=t.updated_at,
        closed_at=t.closed_at,
        data_source=t.data_source,
    )


def list_tickets(
    db: Session,
    status: Optional[str] = None,
    sku_id: Optional[str] = None,
    priority: Optional[str] = None,
) -> list[TicketItem]:
    stmt = (
        select(BizActionTicket, DimSku.title)
        .join(DimSku, BizActionTicket.sku_id == DimSku.sku_id)
        .order_by(desc(BizActionTicket.updated_at))
    )
    if status:
        stmt = stmt.where(BizActionTicket.status == status)
    if sku_id:
        stmt = stmt.where(BizActionTicket.sku_id == sku_id)
    if priority:
        stmt = stmt.where(BizActionTicket.priority == priority)

    rows = db.execute(stmt).all()
    return [_to_ticket_item(t, title) for t, title in rows]


def create_ticket(db: Session, payload: TicketCreateRequest) -> TicketItem:
    sku = db.get(DimSku, payload.sku_id)
    if not sku:
        raise HTTPException(status_code=404, detail=f"SKU {payload.sku_id} 不存在")

    if payload.alert_id:
        alert = db.get(DwsRealtimeAlert, payload.alert_id)
        if not alert or alert.sku_id != payload.sku_id:
            raise HTTPException(
                status_code=400,
                detail=f"告警 {payload.alert_id} 不存在或不属于商品 {payload.sku_id}",
            )

    # 严格遵守 ck_ticket：agent_suggestion 与 agent_model_version 必须同时为空或同时非空
    agent_suggestion = payload.agent_suggestion
    agent_model_version = payload.agent_model_version
    if agent_suggestion and not agent_model_version:
        agent_model_version = "fde-copilot-v1.0"
    elif agent_model_version and not agent_suggestion:
        agent_model_version = None

    now = _utc_now_naive()
    ticket_id = f"TKT-{now.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

    ticket = BizActionTicket(
        ticket_id=ticket_id,
        sku_id=payload.sku_id,
        alert_id=payload.alert_id,
        issue_description=payload.issue_description,
        recommended_action=payload.recommended_action,
        priority=payload.priority,
        owner_role=payload.owner_role,
        status="pending",
        agent_suggestion=agent_suggestion,
        agent_model_version=agent_model_version,
        human_confirmation_status="unreviewed",
        human_confirmed_at=None,
        confirmation_note=None,
        created_at=now,
        updated_at=now,
        closed_at=None,
        data_source=payload.data_source,
    )
    db.add(ticket)

    # 若由告警派发工单且告警仍处于 open，同步将告警状态推进为 acknowledged
    if payload.alert_id:
        alert_obj = db.get(DwsRealtimeAlert, payload.alert_id)
        if alert_obj and alert_obj.status == "open":
            alert_obj.status = "acknowledged"
            alert_obj.status_updated_at = now if now >= alert_obj.triggered_at else alert_obj.triggered_at

    db.commit()
    db.refresh(ticket)
    return _to_ticket_item(ticket, sku.title)


def update_ticket(db: Session, ticket_id: str, payload: TicketUpdateRequest) -> TicketItem:
    ticket = db.get(BizActionTicket, ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail=f"工单 {ticket_id} 不存在")
    sku = db.get(DimSku, ticket.sku_id)

    now = _utc_now_naive()
    effective_now = now if now >= ticket.created_at else ticket.created_at
    if effective_now < ticket.updated_at:
        effective_now = ticket.updated_at

    if payload.priority is not None:
        ticket.priority = payload.priority
    if payload.owner_role is not None:
        ticket.owner_role = payload.owner_role
    if payload.recommended_action is not None:
        ticket.recommended_action = payload.recommended_action

    if payload.status is not None:
        ticket.status = payload.status
        if payload.status == "closed":
            ticket.closed_at = effective_now
        else:
            ticket.closed_at = None

    if payload.human_confirmation_status is not None:
        ticket.human_confirmation_status = payload.human_confirmation_status
        if payload.human_confirmation_status == "unreviewed":
            ticket.human_confirmed_at = None
        else:
            ticket.human_confirmed_at = effective_now

    if payload.confirmation_note is not None:
        ticket.confirmation_note = payload.confirmation_note

    ticket.updated_at = effective_now
    db.commit()
    db.refresh(ticket)
    return _to_ticket_item(ticket, sku.title if sku else ticket.sku_id)


def delete_ticket(db: Session, ticket_id: str) -> bool:
    ticket = db.get(BizActionTicket, ticket_id)
    if not ticket:
        return False
    db.delete(ticket)
    db.commit()
    return True
