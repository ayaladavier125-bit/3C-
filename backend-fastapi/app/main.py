from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.router import api_router
from app.core.config import get_settings
from app.core.constants import (
    ALERT_STATUS_LABELS,
    CATEGORY_LABELS,
    DEFECT_LABELS,
    OWNER_ROLE_LABELS,
    TICKET_STATUS_LABELS,
)
from app.core.database import get_db
from app.schemas.api_schemas import HealthResponse

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "面向亚马逊 3C 跨境卖家的商情预警与智能经营决策系统后端服务（核心 B 第 1 周全栈底座）。"
        "严格对齐 contracts/mysql_schema.sql（10 张表）与 contracts/3C业务指标口径.md。"
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.api_v1_prefix)


@app.get("/health", response_model=HealthResponse, tags=["系统健康检查"], summary="检查 API 与 MySQL 连通状态")
def health_check(db: Session = Depends(get_db)):
    tables = [
        "dim_sku",
        "ods_reviews",
        "dws_sku_daily_metrics",
        "dws_realtime_alerts",
        "ml_demand_forecast",
        "ml_review_defects",
        "ods_competitor_prices",
        "biz_action_tickets",
        "rel_alert_reviews",
        "biz_inventory_snapshot",
    ]
    counts: dict[str, int] = {}
    for tbl in tables:
        try:
            counts[tbl] = int(db.execute(text(f"SELECT COUNT(*) FROM `{tbl}`")).scalar() or 0)
        except Exception:
            counts[tbl] = -1
    return HealthResponse(
        status="ok",
        database=settings.mysql_database,
        app_version=settings.app_version,
        table_counts=counts,
    )


@app.get(f"{settings.api_v1_prefix}/meta/dictionaries", tags=["元数据字典"], summary="获取类目、缺陷标签与工单状态中英文映射")
def read_dictionaries():
    return {
        "categories": CATEGORY_LABELS,
        "defects": DEFECT_LABELS,
        "alert_statuses": ALERT_STATUS_LABELS,
        "ticket_statuses": TICKET_STATUS_LABELS,
        "owner_roles": OWNER_ROLE_LABELS,
    }
