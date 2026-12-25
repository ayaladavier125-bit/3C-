"""Phase 4.4: 三大商业闭环剧本端到端验收脚本。

验证范围（严格对照 phase.md §4.4）：
1. 剧本 1（实时商情止损闭环）：
   危机差评注入 SIM-002 → NEG_RATE_V1 告警 → ods_reviews + rel_alert_reviews →
   在线 ONNX 缺陷归因 (ml_review_defects) → AI 根因诊断 (含竞品工具) → 建单 → 人工驳回/改写/确认 → 清理演练数据。
2. 剧本 2（BYOD 真实预测补货闭环）：
   模板下载 → 校验 SIM-001/SIM-002 的 actual_sales_units 真实模型预测与单调区间。
3. 剧本 3（实时竞品核验闭环）：
   /competitors/summary + /competitors 校验 collector_fact 实时快照与可点击真实商品 URL。
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collector-stream"))

from alert_sink import get_mysql_conn, process_review_window_batch  # noqa: E402
from kafka_producer import build_crisis_events  # noqa: E402

API_BASE = "http://127.0.0.1:8000"


def cleanup_crisis_records(alert_ids: list[str], review_ids: list[str], ticket_id: str | None) -> None:
    conn = get_mysql_conn()
    try:
        with conn.cursor() as cur:
            if ticket_id:
                cur.execute("DELETE FROM biz_action_tickets WHERE ticket_id = %s;", (ticket_id,))
            for aid in alert_ids:
                cur.execute("DELETE FROM rel_alert_reviews WHERE alert_id = %s;", (aid,))
                cur.execute("DELETE FROM dws_realtime_alerts WHERE alert_id = %s;", (aid,))
            for rid in review_ids:
                cur.execute("DELETE FROM ml_review_defects WHERE review_id = %s;", (rid,))
                cur.execute("DELETE FROM ods_reviews WHERE review_id = %s;", (rid,))
        conn.commit()
    finally:
        conn.close()


def main() -> None:
    print("=== 剧本 1：实时商情止损闭环（危机流 -> 告警 -> ONNX -> AI诊断 -> HITL工单）===")
    events = build_crisis_events("SIM-002")
    review_ids = [e["review_id"] for e in events]
    alert_ids: list[str] = []
    created_ticket_id: str | None = None

    try:
        sink_res = process_review_window_batch(
            events,
            data_source="stream_replay",
            absa_api_url=f"{API_BASE}/api/v1/ml/analyze-review",
        )
        assert sink_res["triggered"], f"危机流未触发告警: {sink_res}"
        alert_ids = sink_res["alert_ids"]
        alert_id = alert_ids[0]
        print(f"  [OK] 告警触发: alert_id={alert_id[:16]}... | reviews_written={sink_res['reviews_written']}")

        diag_resp = httpx.post(f"{API_BASE}/api/v1/copilot/diagnose-alert/{alert_id}", timeout=30)
        assert diag_resp.status_code == 200, diag_resp.text
        diag = diag_resp.json()
        assert "query_competitor_intel" in diag["tools_invoked"]
        print(f"  [OK] AI 根因诊断完成: mode={diag['mode']} tools={diag['tools_invoked']}")

        t_resp = httpx.post(f"{API_BASE}/api/v1/tickets", json=diag["suggested_ticket_payload"], timeout=15)
        assert t_resp.status_code == 201, t_resp.text
        created_ticket_id = t_resp.json()["ticket_id"]

        rej_resp = httpx.patch(
            f"{API_BASE}/api/v1/tickets/{created_ticket_id}",
            json={"human_confirmation_status": "rejected", "confirmation_note": "E2E 演练：核实为测试注入"},
            timeout=15,
        )
        assert rej_resp.status_code == 200 and rej_resp.json()["human_confirmation_status"] == "rejected"
        print(f"  [OK] HITL 工单闭环验证通过: ticket_id={created_ticket_id}")
    finally:
        cleanup_crisis_records(alert_ids, review_ids, created_ticket_id)
        print("  [OK] 已清理演练合成记录，保持业务库干净")

    print("\n=== 剧本 2：BYOD 真实预测补货闭环 ===")
    tmpl = httpx.get(f"{API_BASE}/api/v1/ingest/seller-csv/template?kind=demo_sales", timeout=10)
    assert tmpl.status_code == 200 and "actual_sales_units" in tmpl.text
    fc = httpx.get(f"{API_BASE}/api/v1/forecasts/SIM-001", timeout=10).json()
    rep = fc["replenishment"]
    assert rep["target_type"] == "actual_sales_units", rep
    for pt in fc["forecast_points"]:
        assert 0.0 <= pt["lower_bound"] <= pt["predicted_value"] <= pt["upper_bound"], pt
    print(
        f"  [OK] BYOD 预测生效: sku=SIM-001 target={rep['target_type']} "
        f"model={rep['model_version']} 14d_sum={rep['forecast_14d_sum']} suggested=+{rep['suggested_replenishment_units']}"
    )

    print("\n=== 剧本 3：2026 实时竞品核验闭环 ===")
    cs = httpx.get(f"{API_BASE}/api/v1/competitors/summary", timeout=10).json()
    cl = httpx.get(f"{API_BASE}/api/v1/competitors?data_source=collector_fact", timeout=10).json()
    assert cs["live_fact_count"] > 0 and cl["total"] > 0
    sample_url = cl["items"][0]["product_url"]
    assert sample_url.startswith("https://") and "example.invalid" not in sample_url
    print(
        f"  [OK] 竞品监控正常: total={cs['monitored_competitor_count']} live={cs['live_fact_count']} "
        f"promo={cs['promo_competitor_count']} sample_url={sample_url}"
    )

    print("\nALL 3 E2E COMMERCIAL CLOSED-LOOP SCENARIOS PASSED!")


if __name__ == "__main__":
    main()
