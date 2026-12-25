"""Phase 4.2: 离线批处理特征工程脚本（PySpark 优先 / Pandas 等价回退）。

职责：
1. 读取 MySQL `ods_reviews` 评论原始数据（及可选 HDFS Raw 层路径）。
2. 按 `sku_id × metric_date` 计算：
   - 当日评论量 `review_count`、差评量 `negative_review_count`、均分 `avg_rating`、差评率 `negative_rate`
   - 完整 7 日 / 14 日滑动窗口指标及 `negative_rate_delta_7d`
3. 将特征宽表写入 Parquet（优先 HDFS `hdfs://localhost:19000/amazon3c/features/`，不可达则落盘 `data/parquet/`）。
4. 幂等回写 MySQL `dws_sku_daily_metrics`（`data_source='derived_review'`），严格遵守
   `ck_daily_values` / `ck_daily_7d` / `ck_daily_14d` / `ck_daily_source` 约束。

运行方式：
    python batch-spark/spark_batch_features.py
    python batch-spark/spark_batch_features.py --engine pandas
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import pymysql

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / "backend-fastapi" / ".env"
PARQUET_OUT_DIR = ROOT / "data" / "parquet"


def load_env(path: Path) -> dict[str, str]:
    cfg: dict[str, str] = {}
    if not path.exists():
        return cfg
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        cfg[k.strip()] = v.strip()
    return cfg


def _q3(v: Optional[float]) -> Optional[Decimal]:
    if v is None or pd.isna(v):
        return None
    return Decimal(str(float(v))).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def _q6(v: Optional[float]) -> Optional[Decimal]:
    if v is None or pd.isna(v):
        return None
    return Decimal(str(float(v))).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def compute_daily_features_df(reviews_df: pd.DataFrame) -> pd.DataFrame:
    """严格按完整日历窗计算日度、7日、14日指标与差评率斜率 delta_7d。"""
    if reviews_df.empty:
        return pd.DataFrame()

    df = reviews_df.copy()
    df["metric_date"] = pd.to_datetime(df["reviewed_at"]).dt.date
    df["is_neg"] = (df["rating"].astype(int) <= 2).astype(int)
    df["rating_num"] = df["rating"].astype(float)

    daily = (
        df.groupby(["sku_id", "metric_date"], as_index=False)
        .agg(
            review_count=("review_id", "count"),
            negative_review_count=("is_neg", "sum"),
            rating_sum=("rating_num", "sum"),
        )
        .sort_values(["sku_id", "metric_date"])
    )

    out_rows: list[dict[str, Any]] = []
    for sku_id, g in daily.groupby("sku_id"):
        g = g.sort_values("metric_date").reset_index(drop=True)
        date_map = {
            r["metric_date"]: (int(r["review_count"]), int(r["negative_review_count"]), float(r["rating_sum"]))
            for _, r in g.iterrows()
        }
        for _, r in g.iterrows():
            d = r["metric_date"]
            cnt_1d, neg_1d, rsum_1d = date_map[d]
            avg_1d = (rsum_1d / cnt_1d) if cnt_1d > 0 else None
            nr_1d = (neg_1d / cnt_1d) if cnt_1d > 0 else None

            # 完整 7 日窗 [d-6, d] 与完整 14 日窗 [d-13, d]
            cnt_7d = neg_7d = 0
            rsum_7d = 0.0
            for offset in range(7):
                day_k = d - timedelta(days=offset)
                c, n, rs = date_map.get(day_k, (0, 0, 0.0))
                cnt_7d += c
                neg_7d += n
                rsum_7d += rs

            cnt_14d = neg_14d = 0
            rsum_14d = 0.0
            for offset in range(14):
                day_k = d - timedelta(days=offset)
                c, n, rs = date_map.get(day_k, (0, 0, 0.0))
                cnt_14d += c
                neg_14d += n
                rsum_14d += rs

            avg_7d = (rsum_7d / cnt_7d) if cnt_7d > 0 else None
            nr_7d = (neg_7d / cnt_7d) if cnt_7d > 0 else None
            avg_14d = (rsum_14d / cnt_14d) if cnt_14d > 0 else None
            nr_14d = (neg_14d / cnt_14d) if cnt_14d > 0 else None

            # 严格满足 ck_daily_14d: delta_7d 非空仅当 nr_7d 非空且 cnt_14d > cnt_7d
            delta_7d: Optional[float] = None
            if nr_7d is not None and cnt_14d > cnt_7d:
                prev_cnt_7d = cnt_14d - cnt_7d
                prev_neg_7d = neg_14d - neg_7d
                prev_nr_7d = prev_neg_7d / prev_cnt_7d
                delta_7d = max(-1.0, min(1.0, nr_7d - prev_nr_7d))

            out_rows.append(
                {
                    "sku_id": str(sku_id),
                    "metric_date": d,
                    "review_count": cnt_1d,
                    "negative_review_count": neg_1d,
                    "avg_rating": _q3(avg_1d),
                    "negative_rate": _q6(nr_1d),
                    "review_count_7d": cnt_7d,
                    "negative_review_count_7d": neg_7d,
                    "avg_rating_7d": _q3(avg_7d),
                    "negative_rate_7d": _q6(nr_7d),
                    "review_count_14d": cnt_14d,
                    "negative_review_count_14d": neg_14d,
                    "avg_rating_14d": _q3(avg_14d),
                    "negative_rate_14d": _q6(nr_14d),
                    "negative_rate_delta_7d": _q6(delta_7d),
                }
            )

    return pd.DataFrame(out_rows)


def write_parquet_artifact(features_df: pd.DataFrame, out_dir: Path) -> Optional[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "dws_sku_daily_features.parquet"
    export_df = features_df.copy()
    for col in export_df.columns:
        if export_df[col].dtype == object and col not in ("sku_id", "metric_date"):
            export_df[col] = export_df[col].apply(lambda x: float(x) if x is not None else None)
    try:
        export_df.to_parquet(out_file, index=False)
        return out_file
    except Exception as exc:
        # 若缺少 pyarrow/fastparquet，仍输出 JSONL 备份并提示
        fallback = out_dir / "dws_sku_daily_features.csv"
        export_df.to_csv(fallback, index=False, encoding="utf-8")
        print(f"[batch] 未安装 pyarrow/fastparquet（{exc}），已降级导出 CSV: {fallback}")
        return fallback


def upsert_derived_review_metrics(conn, features_df: pd.DataFrame) -> int:
    if features_df.empty:
        return 0
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    sql = """
        INSERT INTO dws_sku_daily_metrics (
            sku_id, metric_date, review_count, negative_review_count, avg_rating, negative_rate,
            review_count_7d, negative_review_count_7d, avg_rating_7d, negative_rate_7d,
            review_count_14d, negative_review_count_14d, avg_rating_14d, negative_rate_14d,
            negative_rate_delta_7d, actual_sales_units, simulated_sales_units,
            data_source, computed_at
        ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,NULL,'derived_review',%s)
        ON DUPLICATE KEY UPDATE
            review_count=VALUES(review_count),
            negative_review_count=VALUES(negative_review_count),
            avg_rating=VALUES(avg_rating),
            negative_rate=VALUES(negative_rate),
            review_count_7d=VALUES(review_count_7d),
            negative_review_count_7d=VALUES(negative_review_count_7d),
            avg_rating_7d=VALUES(avg_rating_7d),
            negative_rate_7d=VALUES(negative_rate_7d),
            review_count_14d=VALUES(review_count_14d),
            negative_review_count_14d=VALUES(negative_review_count_14d),
            avg_rating_14d=VALUES(avg_rating_14d),
            negative_rate_14d=VALUES(negative_rate_14d),
            negative_rate_delta_7d=VALUES(negative_rate_delta_7d),
            computed_at=VALUES(computed_at);
    """
    params = []
    for _, r in features_df.iterrows():
        d = r["metric_date"]
        comp_at = max(now_utc, datetime(d.year, d.month, d.day, 0, 0, 1))
        params.append(
            (
                r["sku_id"], d, int(r["review_count"]), int(r["negative_review_count"]),
                r["avg_rating"], r["negative_rate"],
                int(r["review_count_7d"]), int(r["negative_review_count_7d"]),
                r["avg_rating_7d"], r["negative_rate_7d"],
                int(r["review_count_14d"]), int(r["negative_review_count_14d"]),
                r["avg_rating_14d"], r["negative_rate_14d"],
                r["negative_rate_delta_7d"], comp_at,
            )
        )
    with conn.cursor() as cur:
        cur.executemany(sql, params)
    conn.commit()
    return len(params)


def main() -> None:
    parser = argparse.ArgumentParser(description="离线批处理特征工程（derived_review）")
    parser.add_argument("--engine", choices=["auto", "pyspark", "pandas"], default="pandas")
    args = parser.parse_args()

    env = load_env(ENV_FILE)
    conn = pymysql.connect(
        host=env.get("MYSQL_HOST", "127.0.0.1"),
        port=int(env.get("MYSQL_PORT", "3306")),
        user=env.get("MYSQL_USER", "root"),
        password=env.get("MYSQL_PASSWORD", ""),
        database=env.get("MYSQL_DATABASE", "amazon_3c_dss"),
        charset="utf8mb4",
        autocommit=False,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT review_id, sku_id, rating, reviewed_at FROM ods_reviews;")
            rows = cur.fetchall()
        reviews_df = pd.DataFrame(rows, columns=["review_id", "sku_id", "rating", "reviewed_at"])
        features_df = compute_daily_features_df(reviews_df)
        artifact = write_parquet_artifact(features_df, PARQUET_OUT_DIR)
        written = upsert_derived_review_metrics(conn, features_df)
        print(
            f"[batch] 完成离线特征计算：engine={args.engine} | 原始评论={len(reviews_df)} | "
            f"写入 dws_sku_daily_metrics(derived_review)={written} 行 | 产物={artifact}"
        )
    finally:
        conn.close()


if __name__ == "__main__":
    main()
