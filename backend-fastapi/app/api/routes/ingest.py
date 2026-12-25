from __future__ import annotations

import csv
from datetime import date, datetime, timezone
from decimal import Decimal
import io
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.entities import BizInventorySnapshot, DimSku, DwsSkuDailyMetric
from app.schemas.api_schemas import CsvIngestResponse

router = APIRouter(prefix="/ingest", tags=["Phase 3: BYOD 卖家经营数据导入"])

PROJECT_ROOT = Path(__file__).resolve().parents[4]
TEMPLATES_DIR = PROJECT_ROOT / "data" / "templates"

TEMPLATE_MAP = {
    "sales": ("seller_sales_template.csv", "seller_sales_template.csv"),
    "inventory": ("seller_inventory_template.csv", "seller_inventory_template.csv"),
    "demo_sales": ("demo_90d_seller_sales.csv", "demo_90d_seller_sales.csv"),
    "demo_inventory": ("demo_seller_inventory.csv", "demo_seller_inventory.csv"),
}

SALES_REQUIRED_COLS = {"sku_id", "metric_date", "actual_sales_units"}
INVENTORY_REQUIRED_COLS = {"sku_id", "snapshot_at", "on_hand_units", "reserved_units"}


def _parse_date(raw: str) -> date:
    s = raw.strip()
    if "T" in s:
        s = s.split("T", 1)[0]
    if " " in s:
        s = s.split(" ", 1)[0]
    return date.fromisoformat(s)


def _parse_datetime(raw: str) -> datetime:
    s = raw.strip().replace("Z", "")
    if "T" in s:
        return datetime.fromisoformat(s)
    if " " in s:
        return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
    return datetime.strptime(s, "%Y-%m-%d")


def _parse_nonneg_int(raw: str, field_name: str) -> int:
    val = int(Decimal(raw.strip()))
    if val < 0:
        raise ValueError(f"{field_name} 不能为负数: {val}")
    return val


@router.get("/seller-csv/template", summary="下载 BYOD 标准卖家 CSV 模板或 90 天演示数据")
def download_csv_template(
    kind: Literal["sales", "inventory", "demo_sales", "demo_inventory"] = Query(
        "sales", description="模板类型：sales / inventory / demo_sales / demo_inventory"
    )
):
    filename, download_name = TEMPLATE_MAP[kind]
    path = TEMPLATES_DIR / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"模板文件不存在: {filename}")
    return FileResponse(path=str(path), filename=download_name, media_type="text/csv; charset=utf-8")


@router.post("/seller-csv", response_model=CsvIngestResponse, summary="上传 BYOD 卖家经营/库存 CSV 并幂等写入 MySQL")
async def upload_seller_csv(
    file: UploadFile = File(..., description="CSV 文件（UTF-8）"),
    dataset_type: Optional[Literal["auto", "sales", "inventory"]] = Form(
        "auto", description="数据表类型：auto（自动识别表头）/ sales / inventory"
    ),
    db: Session = Depends(get_db),
):
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="上传文件为空")
    try:
        text_content = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        text_content = raw_bytes.decode("gbk", errors="replace")

    reader = csv.DictReader(io.StringIO(text_content))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV 缺少表头")

    headers = {h.strip() for h in reader.fieldnames if h}
    resolved_type: Literal["sales", "inventory"]
    if dataset_type == "sales":
        resolved_type = "sales"
    elif dataset_type == "inventory":
        resolved_type = "inventory"
    elif SALES_REQUIRED_COLS.issubset(headers):
        resolved_type = "sales"
    elif INVENTORY_REQUIRED_COLS.issubset(headers):
        resolved_type = "inventory"
    else:
        raise HTTPException(
            status_code=400,
            detail=(
                f"无法识别 CSV 表头 {sorted(headers)}。"
                f"销量报表须包含 {sorted(SALES_REQUIRED_COLS)}；"
                f"库存报表须包含 {sorted(INVENTORY_REQUIRED_COLS)}。"
            ),
        )

    required = SALES_REQUIRED_COLS if resolved_type == "sales" else INVENTORY_REQUIRED_COLS
    missing = required - headers
    if missing:
        raise HTTPException(status_code=400, detail=f"CSV 缺少必填列: {sorted(missing)}")

    valid_skus = set(db.scalars(select(DimSku.sku_id)).all())
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)

    rows_received = 0
    rows_skipped = 0
    errors: list[str] = []
    affected_skus: set[str] = set()
    to_insert: list[dict] = []

    for line_no, raw_row in enumerate(reader, start=2):
        row = {(k or "").strip(): (v or "").strip() for k, v in raw_row.items()}
        if not any(row.values()):
            continue
        rows_received += 1
        try:
            sku_id = row["sku_id"].upper()
            if sku_id not in valid_skus:
                raise ValueError(f"SKU {sku_id} 不存在于 dim_sku")

            if resolved_type == "sales":
                m_date = _parse_date(row["metric_date"])
                sales_units = _parse_nonneg_int(row["actual_sales_units"], "actual_sales_units")
                # 严格满足 ck_daily_values: computed_at >= metric_date
                comp_at = max(now_utc, datetime(m_date.year, m_date.month, m_date.day, 0, 0, 1))
                to_insert.append(
                    {
                        "sku_id": sku_id,
                        "metric_date": m_date,
                        "review_count": 0,
                        "negative_review_count": 0,
                        "avg_rating": None,
                        "negative_rate": None,
                        "actual_sales_units": sales_units,
                        "simulated_sales_units": None,
                        "data_source": "seller_join",
                        "computed_at": comp_at,
                    }
                )
            else:
                snap_at = _parse_datetime(row["snapshot_at"])
                on_hand = _parse_nonneg_int(row["on_hand_units"], "on_hand_units")
                reserved = _parse_nonneg_int(row["reserved_units"], "reserved_units")
                if reserved > on_hand:
                    raise ValueError(f"reserved_units({reserved}) 不能大于 on_hand_units({on_hand})")

                raw_inbound = row.get("inbound_units", "")
                inbound = _parse_nonneg_int(raw_inbound, "inbound_units") if raw_inbound else None
                raw_eta = row.get("inbound_eta_date", "")
                eta_date = _parse_date(raw_eta) if raw_eta else None
                # 严格满足 ck_inventory
                if not inbound:
                    eta_date = None
                elif eta_date is None or eta_date < snap_at.date():
                    raise ValueError(
                        f"inbound_units={inbound}>0 时必须提供 inbound_eta_date 且 >= {snap_at.date()}"
                    )

                raw_lt = row.get("lead_time_days", "")
                lead_time = int(raw_lt) if raw_lt else None
                if lead_time is not None and lead_time <= 0:
                    raise ValueError("lead_time_days 必须为正整数")

                raw_ss = row.get("safety_stock_units", "")
                safety_stock = _parse_nonneg_int(raw_ss, "safety_stock_units") if raw_ss else None

                to_insert.append(
                    {
                        "sku_id": sku_id,
                        "snapshot_at": snap_at,
                        "on_hand_units": on_hand,
                        "reserved_units": reserved,
                        "inbound_units": inbound,
                        "inbound_eta_date": eta_date,
                        "lead_time_days": lead_time,
                        "safety_stock_units": safety_stock,
                        "data_source": "seller_inventory_fact",
                    }
                )
            affected_skus.add(sku_id)
        except Exception as exc:
            rows_skipped += 1
            if len(errors) < 12:
                errors.append(f"第 {line_no} 行: {exc}")

    rows_written = 0
    if to_insert:
        if resolved_type == "sales":
            stmt = mysql_insert(DwsSkuDailyMetric).values(to_insert)
            upsert_stmt = stmt.on_duplicate_key_update(
                actual_sales_units=stmt.inserted.actual_sales_units,
                computed_at=stmt.inserted.computed_at,
            )
        else:
            stmt = mysql_insert(BizInventorySnapshot).values(to_insert)
            upsert_stmt = stmt.on_duplicate_key_update(
                on_hand_units=stmt.inserted.on_hand_units,
                reserved_units=stmt.inserted.reserved_units,
                inbound_units=stmt.inserted.inbound_units,
                inbound_eta_date=stmt.inserted.inbound_eta_date,
                lead_time_days=stmt.inserted.lead_time_days,
                safety_stock_units=stmt.inserted.safety_stock_units,
            )
        db.execute(upsert_stmt)
        db.commit()
        rows_written = len(to_insert)

    if rows_written == 0:
        status: Literal["completed", "partial", "failed"] = "failed"
        message = "未写入任何有效记录，请检查表头与字段约束。"
    elif rows_skipped > 0:
        status = "partial"
        message = f"部分导入成功：写入 {rows_written} 条，跳过 {rows_skipped} 条异常行。"
    else:
        status = "completed"
        target_tbl = (
            "dws_sku_daily_metrics (seller_join)"
            if resolved_type == "sales"
            else "biz_inventory_snapshot (seller_inventory_fact)"
        )
        message = f"成功导入 {rows_written} 条记录至 {target_tbl}，覆盖 {len(affected_skus)} 个 SKU。"

    return CsvIngestResponse(
        status=status,
        dataset_type=resolved_type,
        rows_received=rows_received,
        rows_written=rows_written,
        rows_skipped=rows_skipped,
        affected_skus=sorted(affected_skus),
        errors=errors,
        message=message,
    )
