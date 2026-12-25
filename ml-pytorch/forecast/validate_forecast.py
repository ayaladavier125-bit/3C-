"""Phase 3B.1: 多变量分位数时序销量预测算法台架验证（Olist 优先 / 仿真面板基准兜底）。

运行方式：
    python ml-pytorch/forecast/validate_forecast.py

说明：
- 若 data/raw/olist/ 下已放入 Kaggle Olist 巴西真实电商 CSV，自动按真实订单日销量+均价+差评率聚合验证；
- 否则在严格时间切分（防未来泄漏）的 3C 多变量面板数据上完成横向基准验证，并明确标记 benchmark_source。
- 横向对比 3 个模型：
  1. 7 日移动平均（传统卖家经验基线）
  2. LightGBM（表格时序强基线）
  3. PyTorch GRU + Attention 多步分位数回归头（Pinball Loss, q ∈ {0.1, 0.5, 0.9}）
- 输出 MAE / RMSE / sMAPE / 80% 区间覆盖率（PICP）与对比图至 ml-pytorch/artifacts/forecast/。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import time
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from torch.utils.data import DataLoader, TensorDataset

os.environ.setdefault("TORCH_HOME", r"D:\ai_cache\torch")

ROOT = Path(__file__).resolve().parents[2]
OLIST_DIR = ROOT / "data" / "raw" / "olist"
ARTIFACTS_DIR = ROOT / "ml-pytorch" / "artifacts" / "forecast"

LOOKBACK = 21
HORIZON = 14
QUANTILES = (0.1, 0.5, 0.9)
SEED = 2026


def set_seed(seed: int = SEED) -> None:
    np.random.seed(seed)
    torch.manual_seed(seed)


def load_olist_or_synthetic() -> tuple[pd.DataFrame, str]:
    orders_csv = OLIST_DIR / "olist_orders_dataset.csv"
    items_csv = OLIST_DIR / "olist_order_items_dataset.csv"
    reviews_csv = OLIST_DIR / "olist_order_reviews_dataset.csv"

    if orders_csv.exists() and items_csv.exists():
        orders = pd.read_csv(orders_csv, usecols=["order_id", "order_purchase_timestamp", "order_status"])
        orders = orders[orders["order_status"].isin(["delivered", "shipped", "invoiced"])]
        orders["metric_date"] = pd.to_datetime(orders["order_purchase_timestamp"]).dt.normalize()
        items = pd.read_csv(items_csv, usecols=["order_id", "product_id", "price"])
        merged = items.merge(orders[["order_id", "metric_date"]], on="order_id", how="inner")

        top_products = merged["product_id"].value_counts().head(10).index.tolist()
        sub = merged[merged["product_id"].isin(top_products)]

        daily = (
            sub.groupby(["product_id", "metric_date"])
            .agg(sales=("order_id", "count"), unit_price=("price", "mean"))
            .reset_index()
            .rename(columns={"product_id": "series_id"})
        )

        if reviews_csv.exists():
            revs = pd.read_csv(reviews_csv, usecols=["order_id", "review_score"])
            rm = sub[["order_id", "product_id", "metric_date"]].drop_duplicates().merge(revs, on="order_id", how="left")
            rev_daily = (
                rm.groupby(["product_id", "metric_date"])
                .agg(
                    avg_rating=("review_score", "mean"),
                    negative_rate=("review_score", lambda s: float((s.dropna() <= 2).mean()) if s.notna().any() else 0.0),
                )
                .reset_index()
                .rename(columns={"product_id": "series_id"})
            )
            daily = daily.merge(rev_daily, on=["series_id", "metric_date"], how="left")
        else:
            daily["avg_rating"] = 4.2
            daily["negative_rate"] = 0.08

        daily["avg_rating"] = daily["avg_rating"].fillna(4.2)
        daily["negative_rate"] = daily["negative_rate"].fillna(0.08)
        return daily.sort_values(["series_id", "metric_date"]).reset_index(drop=True), "olist_real_kaggle"

    # 若未下载 Olist，生成带周周期、趋势、价格弹性与差评冲击的多 SKU 3C 面板验证基准
    rng = np.random.default_rng(SEED)
    dates = pd.date_range("2026-06-01", periods=160, freq="D")
    rows: list[dict[str, Any]] = []
    for idx in range(5):
        base_demand = 22.0 + idx * 7.5
        base_price = 29.99 + idx * 5.0
        for t, d in enumerate(dates):
            weekly = 1.0 + 0.18 * np.sin(2 * np.pi * d.dayofweek / 7.0)
            trend = 1.0 + 0.0018 * t
            promo = 1 if (t % 28 in (10, 11, 12)) else 0
            price = base_price * (0.85 if promo else 1.0 + rng.normal(0, 0.02))
            neg_shock = 0.45 if (idx == 1 and 95 <= t <= 105) else float(np.clip(rng.normal(0.08, 0.04), 0.0, 0.6))
            avg_rating = float(np.clip(4.65 - 2.6 * neg_shock + rng.normal(0, 0.1), 1.0, 5.0))
            demand = base_demand * weekly * trend * (1.28 if promo else 1.0) * (1.0 - 0.35 * neg_shock)
            sales = max(1, int(round(demand + rng.normal(0, 2.5))))
            rows.append({
                "series_id": f"SIM-00{idx+1}",
                "metric_date": d,
                "sales": float(sales),
                "unit_price": round(float(price), 2),
                "avg_rating": round(avg_rating, 3),
                "negative_rate": round(neg_shock, 4),
            })
    return pd.DataFrame(rows), "synthetic_3c_panel_benchmark"


def make_windows(df: pd.DataFrame, lookback: int = LOOKBACK, horizon: int = HORIZON):
    xs, ys, meta = [], [], []
    feat_cols = ["sales", "unit_price", "avg_rating", "negative_rate"]
    for sid, g in df.groupby("series_id"):
        g = g.sort_values("metric_date").reset_index(drop=True)
        # 按日历补齐缺失日期
        full_idx = pd.date_range(g["metric_date"].min(), g["metric_date"].max(), freq="D")
        g = g.set_index("metric_date").reindex(full_idx)
        g["sales"] = g["sales"].fillna(0.0)
        g["unit_price"] = g["unit_price"].ffill().bfill().fillna(30.0)
        g["avg_rating"] = g["avg_rating"].ffill().bfill().fillna(4.3)
        g["negative_rate"] = g["negative_rate"].ffill().bfill().fillna(0.08)

        vals = g[feat_cols].to_numpy(dtype=np.float32)
        if len(vals) < lookback + horizon + 2:
            continue
        for i in range(len(vals) - lookback - horizon + 1):
            xs.append(vals[i : i + lookback])
            ys.append(vals[i + lookback : i + lookback + horizon, 0])
            meta.append((sid, full_idx[i + lookback]))
    return np.stack(xs), np.stack(ys), meta


class GruAttentionQuantileNet(nn.Module):
    """PyTorch GRU + Self-Attention 多步分位数预测网络（直接输出 14 天 × 3 分位数）。"""

    def __init__(self, in_features: int = 4, hidden_size: int = 48, horizon: int = HORIZON, n_quantiles: int = 3) -> None:
        super().__init__()
        self.horizon = horizon
        self.n_quantiles = n_quantiles
        self.gru = nn.GRU(in_features, hidden_size, num_layers=1, batch_first=True)
        self.attn = nn.Linear(hidden_size, 1)
        self.head = nn.Sequential(
            nn.Linear(hidden_size * 2, hidden_size),
            nn.GELU(),
            nn.Dropout(0.1),
            nn.Linear(hidden_size, horizon * n_quantiles),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        out, _ = self.gru(x)  # [B, L, H]
        weights = torch.softmax(self.attn(out), dim=1)  # [B, L, 1]
        ctx = (out * weights).sum(dim=1)  # [B, H]
        last = out[:, -1, :]  # [B, H]
        raw = self.head(torch.cat([ctx, last], dim=-1))
        return raw.view(-1, self.horizon, self.n_quantiles)


def pinball_loss(preds: torch.Tensor, target: torch.Tensor, quantiles: tuple[float, ...] = QUANTILES) -> torch.Tensor:
    losses = []
    for idx, q in enumerate(quantiles):
        err = target - preds[:, :, idx]
        losses.append(torch.maximum(q * err, (q - 1.0) * err).mean())
    return sum(losses) / len(losses)


def enforce_quantile_order(q_preds: np.ndarray) -> np.ndarray:
    """非负截断 + q0.1 <= q0.5 <= q0.9 单调修正（严格满足 ck_forecast）。"""
    clipped = np.clip(q_preds, 0.0, None)
    return np.sort(clipped, axis=-1)


def calc_metrics(y_true: np.ndarray, y_mid: np.ndarray, y_lo: np.ndarray | None = None, y_hi: np.ndarray | None = None) -> dict[str, Any]:
    err = y_true - y_mid
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err ** 2)))
    denom = np.abs(y_true) + np.abs(y_mid)
    smape = float(np.mean(np.where(denom > 1e-6, 2.0 * np.abs(err) / denom, 0.0)))
    res = {
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "smape": round(smape, 4),
        "picp_80": None,
    }
    if y_lo is not None and y_hi is not None:
        cov = float(np.mean((y_true >= y_lo) & (y_true <= y_hi)))
        res["picp_80"] = round(cov, 4)
    return res


def save_comparison_chart(dates: list[str], y_true: np.ndarray, ma7: np.ndarray, lgb_pred: np.ndarray, q_pred: np.ndarray, out_path: Path, source_tag: str) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots(figsize=(9.5, 4.8), dpi=140)
        x = np.arange(len(dates))
        ax.plot(x, y_true, label="Actual Sales", color="#0f172a", linewidth=2.0, marker="o", markersize=3.5)
        ax.plot(x, ma7, label="7d Moving Avg", color="#94a3b8", linestyle="--", linewidth=1.5)
        ax.plot(x, lgb_pred, label="LightGBM", color="#d97706", linestyle="-.", linewidth=1.6)
        ax.plot(x, q_pred[:, 1], label="GRU+Attn q0.5", color="#0071e3", linewidth=2.1)
        ax.fill_between(x, q_pred[:, 0], q_pred[:, 2], color="#0071e3", alpha=0.14, label="GRU+Attn 80% Interval [q0.1, q0.9]")
        ax.set_xticks(x[::2])
        ax.set_xticklabels(dates[::2], fontsize=8, rotation=20)
        ax.set_ylabel("Sales Units")
        ax.set_title(f"14-Day Multi-Horizon Forecast Benchmark ({source_tag})", fontsize=11)
        ax.grid(axis="y", color="#e2e8f0", linewidth=0.7)
        ax.legend(fontsize=8.5, loc="upper left")
        plt.tight_layout()
        fig.savefig(out_path)
        plt.close(fig)
    except Exception as exc:
        print(f"[warn] 绘制时序对比图失败: {exc}")


def main() -> None:
    set_seed()
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()

    df, source_tag = load_olist_or_synthetic()
    xs, ys, meta = make_windows(df)
    print(f"[Forecast Benchmark] 数据来源={source_tag} | 总滑窗样本={len(xs)}")

    # 严格按目标预测起点日期排序做 80/20 时间切分，防止未来数据泄漏
    order = np.argsort([m[1] for m in meta])
    xs, ys = xs[order], ys[order]
    meta = [meta[i] for i in order]
    split = int(len(xs) * 0.8)
    x_tr, y_tr = xs[:split], ys[:split]
    x_te, y_te = xs[split:], ys[split:]

    # 1) 基线：7 日移动平均
    ma7_preds = np.repeat(x_te[:, -7:, 0].mean(axis=1, keepdims=True), HORIZON, axis=1)
    m_ma7 = calc_metrics(y_te, ma7_preds)

    # 2) 强基线：LightGBM（扁平化多变量滑窗特征 -> 直接多步预测）
    import lightgbm as lgb
    f_tr = x_tr.reshape(len(x_tr), -1)
    f_te = x_te.reshape(len(x_te), -1)
    lgb_preds = np.zeros_like(y_te)
    for h in range(HORIZON):
        model_lgb = lgb.LGBMRegressor(
            n_estimators=80, learning_rate=0.07, num_leaves=15,
            random_state=SEED + h, verbose=-1, n_jobs=2,
        )
        model_lgb.fit(f_tr, y_tr[:, h])
        lgb_preds[:, h] = np.clip(model_lgb.predict(f_te), 0.0, None)
    m_lgb = calc_metrics(y_te, lgb_preds)

    # 3) 主模型：PyTorch GRU + Attention + 多分位数 Pinball Loss
    mean = x_tr.mean(axis=(0, 1), keepdims=True)
    std = np.maximum(x_tr.std(axis=(0, 1), keepdims=True), 1e-4)
    x_tr_n = (x_tr - mean) / std
    x_te_n = (x_te - mean) / std

    tr_ds = TensorDataset(torch.tensor(x_tr_n, dtype=torch.float32), torch.tensor(y_tr, dtype=torch.float32))
    tr_loader = DataLoader(tr_ds, batch_size=32, shuffle=True)

    net = GruAttentionQuantileNet(in_features=x_tr.shape[-1], hidden_size=48, horizon=HORIZON)
    opt = torch.optim.AdamW(net.parameters(), lr=5e-3, weight_decay=1e-3)

    for epoch in range(1, 36):
        net.train()
        for bx, by in tr_loader:
            opt.zero_grad()
            out = net(bx)
            loss = pinball_loss(out, by)
            loss.backward()
            opt.step()

    net.eval()
    with torch.no_grad():
        q_raw = net(torch.tensor(x_te_n, dtype=torch.float32)).numpy()
    q_preds = enforce_quantile_order(q_raw)
    m_gru = calc_metrics(y_te, q_preds[:, :, 1], q_preds[:, :, 0], q_preds[:, :, 2])

    # 绘制最后一个测试窗口的 14 天对比图
    sample_idx = len(y_te) - 1
    start_dt = pd.Timestamp(meta[split + sample_idx][1])
    sample_dates = [(start_dt + pd.Timedelta(days=i)).strftime("%m-%d") for i in range(HORIZON)]
    chart_path = ARTIFACTS_DIR / "forecast_benchmark.png"
    save_comparison_chart(sample_dates, y_te[sample_idx], ma7_preds[sample_idx], lgb_preds[sample_idx], q_preds[sample_idx], chart_path, source_tag)

    report = {
        "benchmark_source": source_tag,
        "lookback_days": LOOKBACK,
        "horizon_days": HORIZON,
        "train_windows": int(len(x_tr)),
        "test_windows": int(len(x_te)),
        "elapsed_seconds": round(time.monotonic() - t0, 2),
        "models": {
            "moving_avg_7d": m_ma7,
            "lightgbm_direct": m_lgb,
            "pytorch_gru_attention_quantile": m_gru,
        },
        "chart_path": str(chart_path.relative_to(ROOT)),
    }
    (ARTIFACTS_DIR / "benchmark_metrics.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("\n=== 多变量时序预测台架对比（未来 14 天）===")
    print(f"  1) 7 日移动平均         : MAE={m_ma7['mae']:.3f} | RMSE={m_ma7['rmse']:.3f} | sMAPE={m_ma7['smape']:.4f}")
    print(f"  2) LightGBM Direct      : MAE={m_lgb['mae']:.3f} | RMSE={m_lgb['rmse']:.3f} | sMAPE={m_lgb['smape']:.4f}")
    print(f"  3) PyTorch GRU+Attn Q   : MAE={m_gru['mae']:.3f} | RMSE={m_gru['rmse']:.3f} | sMAPE={m_gru['smape']:.4f} | PICP@80%={m_gru['picp_80']:.4f}")
    print(f"  结果已保存至: {ARTIFACTS_DIR}")


if __name__ == "__main__":
    main()
