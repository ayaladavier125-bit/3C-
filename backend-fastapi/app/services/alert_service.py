from collections import Counter
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.constants import (
    ALERT_STATUS_LABELS,
    CATEGORY_LABELS,
    CONFIRMATION_STATUS_LABELS,
    DEFECT_LABELS,
    OWNER_ROLE_LABELS,
    SEVERITY_LABELS,
    TICKET_STATUS_LABELS,
)
from app.models.entities import (
    BizActionTicket,
    DimSku,
    DwsRealtimeAlert,
    MlReviewDefect,
    OdsReview,
    RelAlertReview,
)
from app.schemas.api_schemas import (
    AlertDetailResponse,
    AlertItem,
    ReviewWithDefectItem,
    TicketItem,
)


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _serialize_ticket(t: BizActionTicket, sku_title: str) -> TicketItem:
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


def _find_top_defect_for_alert(db: Session, alert_id: str, sku_id: str) -> tuple[Optional[str], Optional[str]]:
    rel_review_ids = db.scalars(
        select(RelAlertReview.review_id).where(
            RelAlertReview.alert_id == alert_id,
            RelAlertReview.evidence_role == "trigger",
        )
    ).all()
    if rel_review_ids:
        labels = db.scalars(
            select(MlReviewDefect.defect_label).where(
                MlReviewDefect.review_id.in_(rel_review_ids),
                MlReviewDefect.defect_label != "positive_praise",
            )
        ).all()
    else:
        labels = db.scalars(
            select(MlReviewDefect.defect_label).where(
                MlReviewDefect.sku_id == sku_id,
                MlReviewDefect.defect_label != "positive_praise",
            )
        ).all()
    if not labels:
        return None, None
    top_label = Counter(labels).most_common(1)[0][0]
    return top_label, DEFECT_LABELS.get(top_label, top_label)


def list_alerts(
    db: Session,
    status: Optional[str] = None,
    severity: Optional[str] = None,
    sku_id: Optional[str] = None,
    limit: int = 50,
) -> list[AlertItem]:
    stmt = (
        select(DwsRealtimeAlert, DimSku)
        .join(DimSku, DwsRealtimeAlert.sku_id == DimSku.sku_id)
        .order_by(desc(DwsRealtimeAlert.triggered_at))
    )
    if status:
        stmt = stmt.where(DwsRealtimeAlert.status == status)
    if severity:
        stmt = stmt.where(DwsRealtimeAlert.severity == severity)
    if sku_id:
        stmt = stmt.where(DwsRealtimeAlert.sku_id == sku_id)
    stmt = stmt.limit(limit)

    rows = db.execute(stmt).all()
    alert_ids = [a.alert_id for a, _ in rows]
    ticket_map: dict[str, str] = {}
    if alert_ids:
        tickets = db.scalars(
            select(BizActionTicket)
            .where(BizActionTicket.alert_id.in_(alert_ids))
            .order_by(desc(BizActionTicket.created_at))
        ).all()
        for t in tickets:
            if t.alert_id and t.alert_id not in ticket_map:
                ticket_map[t.alert_id] = t.ticket_id

    result: list[AlertItem] = []
    for alert, sku in rows:
        top_label, top_label_zh = _find_top_defect_for_alert(db, alert.alert_id, alert.sku_id)
        result.append(
            AlertItem(
                alert_id=alert.alert_id,
                sku_id=alert.sku_id,
                sku_title=sku.title,
                category=sku.category,
                category_zh=CATEGORY_LABELS.get(sku.category, sku.category),
                alert_type=alert.alert_type,
                severity=alert.severity,  # type: ignore[arg-type]
                severity_zh=SEVERITY_LABELS.get(alert.severity, alert.severity),
                rule_code=alert.rule_code,
                window_start_at=alert.window_start_at,
                window_end_at=alert.window_end_at,
                triggered_at=alert.triggered_at,
                metric_name=alert.metric_name,
                metric_value=float(alert.metric_value),
                threshold_value=float(alert.threshold_value),
                review_count=alert.review_count,
                negative_review_count=alert.negative_review_count,
                status=alert.status,  # type: ignore[arg-type]
                status_zh=ALERT_STATUS_LABELS.get(alert.status, alert.status),
                status_updated_at=alert.status_updated_at,
                data_source=alert.data_source,
                linked_ticket_id=ticket_map.get(alert.alert_id),
                top_defect_label=top_label,
                top_defect_name_zh=top_label_zh,
            )
        )
    return result


def get_alert_detail(db: Session, alert_id: str) -> Optional[AlertDetailResponse]:
    row = db.execute(
        select(DwsRealtimeAlert, DimSku)
        .join(DimSku, DwsRealtimeAlert.sku_id == DimSku.sku_id)
        .where(DwsRealtimeAlert.alert_id == alert_id)
    ).first()
    if not row:
        return None
    alert, sku = row

    tickets = db.scalars(
        select(BizActionTicket)
        .where(BizActionTicket.alert_id == alert_id)
        .order_by(desc(BizActionTicket.created_at))
    ).all()
    top_label, top_label_zh = _find_top_defect_for_alert(db, alert.alert_id, alert.sku_id)
    alert_item = AlertItem(
        alert_id=alert.alert_id,
        sku_id=alert.sku_id,
        sku_title=sku.title,
        category=sku.category,
        category_zh=CATEGORY_LABELS.get(sku.category, sku.category),
        alert_type=alert.alert_type,
        severity=alert.severity,  # type: ignore[arg-type]
        severity_zh=SEVERITY_LABELS.get(alert.severity, alert.severity),
        rule_code=alert.rule_code,
        window_start_at=alert.window_start_at,
        window_end_at=alert.window_end_at,
        triggered_at=alert.triggered_at,
        metric_name=alert.metric_name,
        metric_value=float(alert.metric_value),
        threshold_value=float(alert.threshold_value),
        review_count=alert.review_count,
        negative_review_count=alert.negative_review_count,
        status=alert.status,  # type: ignore[arg-type]
        status_zh=ALERT_STATUS_LABELS.get(alert.status, alert.status),
        status_updated_at=alert.status_updated_at,
        data_source=alert.data_source,
        linked_ticket_id=tickets[0].ticket_id if tickets else None,
        top_defect_label=top_label,
        top_defect_name_zh=top_label_zh,
    )

    rel_rows = db.execute(
        select(RelAlertReview, OdsReview)
        .join(
            OdsReview,
            (RelAlertReview.sku_id == OdsReview.sku_id)
            & (RelAlertReview.review_id == OdsReview.review_id),
        )
        .where(RelAlertReview.alert_id == alert_id)
        .order_by(RelAlertReview.evidence_role.desc(), desc(OdsReview.reviewed_at))
    ).all()

    review_ids = [rev.review_id for _, rev in rel_rows]
    defect_map: dict[str, MlReviewDefect] = {}
    if review_ids:
        defects = db.scalars(
            select(MlReviewDefect)
            .where(MlReviewDefect.review_id.in_(review_ids))
            .order_by(desc(MlReviewDefect.inferred_at))
        ).all()
        for d in defects:
            if d.review_id not in defect_map:
                defect_map[d.review_id] = d

    evidence_reviews: list[ReviewWithDefectItem] = []
    for rel, rev in rel_rows:
        d = defect_map.get(rev.review_id)
        evidence_reviews.append(
            ReviewWithDefectItem(
                review_id=rev.review_id,
                sku_id=rev.sku_id,
                rating=rev.rating,
                review_text=rev.review_text,
                verified_purchase=rev.verified_purchase,
                reviewed_at=rev.reviewed_at,
                sentiment=d.sentiment if d else None,
                defect_label=d.defect_label if d else None,
                defect_name_zh=DEFECT_LABELS.get(d.defect_label, d.defect_label) if d else None,
                risk_level=d.risk_level if d else None,
                confidence=float(d.confidence) if d and d.confidence is not None else None,
                evidence_role=rel.evidence_role,
            )
        )

    return AlertDetailResponse(
        alert=alert_item,
        evidence_reviews=evidence_reviews,
        related_tickets=[_serialize_ticket(t, sku.title) for t in tickets],
    )


def update_alert_status(db: Session, alert_id: str, new_status: str) -> Optional[AlertItem]:
    alert = db.get(DwsRealtimeAlert, alert_id)
    if not alert:
        return None
    now = _utc_now_naive()
    # 满足 ck_alert: status_updated_at >= triggered_at
    effective_ts = now if now >= alert.triggered_at else alert.triggered_at
    alert.status = new_status
    if new_status == "open":
        alert.status_updated_at = None
    else:
        alert.status_updated_at = effective_ts
    db.commit()
    db.refresh(alert)

    items = list_alerts(db, sku_id=alert.sku_id, limit=50)
    for item in items:
        if item.alert_id == alert_id:
            return item
    return None
