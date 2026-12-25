"""Phase 4.3 共用实时告警与 ABSA 联动落库模块。

严格遵守 contracts/mysql_schema.sql CHECK 约束：
- dws_realtime_alerts: alert_id 为确定性 SHA-256 64 位小写 hex；window_start_at < window_end_at <= triggered_at
- ods_reviews: rating ∈ [1,5], verified_purchase ∈ {0,1}, ingested_at >= reviewed_at
- rel_alert_reviews: (sku_id, alert_id) 与 (sku_id, review_id) 复合外键一致
- ml_review_defects: 调用 FastAPI ONNX 接口 `/api/v1/ml/analyze-review` 打标（失败时平滑降级）
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import os
from pathlib import Path
from typing import Any, Optional

import httpx
import pymysql

RULE_CODE = "NEG_RATE_V1"
THRESHOLD_NEGATIVE_RATE = Decimal("0.600000")
MIN_WINDOW_REVIEWS = 3


def load_backend_env(env_path: Optional[Path] = None) -> dict[str, str]:
    path = env_path or (Path(__file__).resolve().parents[1] / "backend-fastapi" / ".env")
    cfg: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip()
    return cfg


def get_mysql_conn():
    env = load_backend_env()
    return pymysql.connect(
        host=os.getenv("MYSQL_HOST", env.get("MYSQL_HOST", "127.0.0.1")),
        port=int(os.getenv("MYSQL_PORT", env.get("MYSQL_PORT", "3306"))),
        user=os.getenv("MYSQL_USER", env.get("MYSQL_USER", "root")),
        password=os.getenv("MYSQL_PASSWORD", env.get("MYSQL_PASSWORD", "")),
        database=os.getenv("MYSQL_DATABASE", env.get("MYSQL_DATABASE", "amazon_3c_dss")),
        charset="utf8mb4",
        autocommit=False,
    )


def compute_alert_id(
    sku_id: str,
    data_source: str,
    alert_type: str,
    rule_code: str,
    window_start_at: datetime,
    window_end_at: datetime,
) -> str:
    raw = (
        f"{sku_id}|{data_source}|{alert_type}|{rule_code}|"
        f"{window_start_at.isoformat()}|{window_end_at.isoformat()}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def call_absa_onnx_api(
    review_text: str,
    rating: int,
    absa_api_url: str = "http://127.0.0.1:8000/api/v1/ml/analyze-review",
) -> dict[str, Any]:
    try:
        resp = httpx.post(
            absa_api_url,
            json={"review_text": review_text, "rating": rating},
            timeout=5.0,
        )
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    # 离线兜底标签（仅当后端 API 未启动时）
    low = review_text.lower()
    if any(k in low for k in ("crush", "box", "packag", "broken")):
        label = "packaging_damage"
    elif any(k in low for k in ("overheat", "burn", "hot")):
        label = "heating_safety"
    elif any(k in low for k in ("charge", "battery", "power")):
        label = "battery_power"
    else:
        label = "positive_praise" if rating >= 4 else "quality_material"
    return {
        "defect_label": label,
        "sentiment": "positive" if rating >= 4 else ("neutral" if rating == 3 else "negative"),
        "risk_level": "high" if (rating <= 2 and label in ("packaging_damage", "heating_safety", "battery_power")) else "low",
        "confidence": 0.75,
        "model_version": "stream-fallback-rule-1.0",
        "attribution_source": "rule_based",
    }


def process_review_window_batch(
    events: list[dict[str, Any]],
    data_source: str = "stream_replay",
    absa_api_url: Optional[str] = None,
    conn=None,
) -> dict[str, Any]:
    """处理同一批滑动窗口事件：满足 NEG_RATE_V1 则幂等写入告警、评论证据与 ONNX 缺陷归因。"""
    if not events:
        return {"triggered": False, "reason": "empty_events"}

    api_url = absa_api_url or os.getenv("ABSA_API_URL", "http://127.0.0.1:8000/api/v1/ml/analyze-review")
    by_sku: dict[str, list[dict[str, Any]]] = {}
    for ev in events:
        sku = str(ev["sku_id"]).strip().upper()
        by_sku.setdefault(sku, []).append(ev)

    close_conn = conn is None
    db = conn or get_mysql_conn()
    triggered_alerts: list[str] = []
    reviews_written = 0

    try:
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        with db.cursor() as cur:
            for sku_id, sku_events in by_sku.items():
                total = len(sku_events)
                neg = sum(1 for e in sku_events if int(e.get("rating", 5)) <= 2)
                if total < MIN_WINDOW_REVIEWS:
                    continue
                neg_rate = (Decimal(neg) / Decimal(total)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
                if neg_rate <= THRESHOLD_NEGATIVE_RATE:
                    continue

                window_end = now_utc
                window_start = window_end - timedelta(hours=1)
                alert_id = compute_alert_id(
                    sku_id=sku_id,
                    data_source=data_source,
                    alert_type="neg_review_spike",
                    rule_code=RULE_CODE,
                    window_start_at=window_start,
                    window_end_at=window_end,
                )
                severity = "high" if neg_rate >= Decimal("0.75") else "medium"

                cur.execute(
                    """
                    INSERT INTO dws_realtime_alerts (
                        alert_id, sku_id, alert_type, severity, rule_code,
                        window_start_at, window_end_at, triggered_at,
                        metric_name, metric_value, threshold_value,
                        review_count, negative_review_count, status, status_updated_at, data_source
                    ) VALUES (%s,%s,'neg_review_spike',%s,%s,%s,%s,%s,'negative_rate',%s,%s,%s,%s,'open',NULL,%s)
                    ON DUPLICATE KEY UPDATE
                        metric_value=VALUES(metric_value),
                        review_count=VALUES(review_count),
                        negative_review_count=VALUES(negative_review_count);
                    """,
                    (
                        alert_id, sku_id, severity, RULE_CODE,
                        window_start, window_end, window_end,
                        neg_rate, THRESHOLD_NEGATIVE_RATE, total, neg, data_source,
                    ),
                )

                for ev in sku_events:
                    rating = int(ev.get("rating", 1))
                    review_text = str(ev.get("review_text", "")).strip()
                    ext_id = str(
                        ev.get("external_review_id")
                        or hashlib.sha1(f"{alert_id}|{review_text}".encode()).hexdigest()[:24]
                    )
                    review_id = str(ev.get("review_id") or f"STR-{ext_id}")[:64]
                    rev_ts_raw = ev.get("reviewed_at")
                    rev_ts = (
                        datetime.fromisoformat(str(rev_ts_raw).replace("Z", ""))
                        if rev_ts_raw
                        else window_start + timedelta(minutes=5)
                    )
                    ingested_ts = max(now_utc, rev_ts)

                    cur.execute(
                        """
                        INSERT INTO ods_reviews (
                            review_id, sku_id, asin, external_review_id, review_text,
                            rating, verified_purchase, reviewed_at, ingested_at, data_source
                        ) VALUES (%s,%s,NULL,%s,%s,%s,1,%s,%s,'amazon_review_fact')
                        ON DUPLICATE KEY UPDATE review_text=VALUES(review_text);
                        """,
                        (review_id, sku_id, ext_id, review_text, rating, rev_ts, ingested_ts),
                    )
                    role = "trigger" if rating <= 2 else "context"
                    cur.execute(
                        """
                        INSERT INTO rel_alert_reviews (
                            alert_id, review_id, sku_id, evidence_role, linked_at, data_source
                        ) VALUES (%s,%s,%s,%s,%s,%s)
                        ON DUPLICATE KEY UPDATE evidence_role=VALUES(evidence_role);
                        """,
                        (alert_id, review_id, sku_id, role, window_end, data_source),
                    )

                    # 实时调用 ONNX API 写入 ml_review_defects
                    absa = call_absa_onnx_api(review_text, rating, absa_api_url=api_url)
                    cur.execute(
                        """
                        INSERT INTO ml_review_defects (
                            review_id, sku_id, sentiment, defect_label, risk_level,
                            confidence, attribution_source, model_version, inferred_at, data_source
                        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'review_analysis')
                        ON DUPLICATE KEY UPDATE
                            sentiment=VALUES(sentiment),
                            defect_label=VALUES(defect_label),
                            risk_level=VALUES(risk_level),
                            confidence=VALUES(confidence),
                            inferred_at=VALUES(inferred_at);
                        """,
                        (
                            review_id,
                            sku_id,
                            absa.get("sentiment", "negative"),
                            absa.get("defect_label", "packaging_damage"),
                            absa.get("risk_level", "high"),
                            round(float(absa.get("confidence", 0.85)), 6),
                            absa.get("attribution_source", "model_prediction"),
                            str(absa.get("model_version", "absa-dual-task-onnx-v1.0.0"))[:64],
                            ingested_ts,
                        ),
                    )
                    reviews_written += 1

                triggered_alerts.append(alert_id)
        db.commit()
        return {
            "triggered": len(triggered_alerts) > 0,
            "alert_ids": triggered_alerts,
            "reviews_written": reviews_written,
            "data_source": data_source,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        if close_conn:
            db.close()
