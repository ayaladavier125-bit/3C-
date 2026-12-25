r"""Phase 3 自动化测试套件：ABSA ONNX 在线推理、BYOD 卖家 CSV 上传、CHECK 约束校验与 GRU+Attention 重训闭环。

运行方式：
    backend-fastapi\.venv\Scripts\python.exe -m unittest discover -s backend-fastapi/tests -v
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_ROOT.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.main import app  # noqa: E402


class TestPhase3AbsaOnnx(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_ml_status_and_artifacts_exist(self) -> None:
        resp = self.client.get("/api/v1/ml/status")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["absa_onnx_ready"])
        self.assertIsNotNone(data["absa_metrics"])
        self.assertIsNotNone(data["forecast_benchmark"])
        self.assertIn("pytorch_dual_task_onnx", data["absa_metrics"]["benchmarks"])
        self.assertIn("pytorch_gru_attention_quantile", data["forecast_benchmark"]["models"])

    def test_analyze_review_onnx_fast_and_accurate(self) -> None:
        cases = [
            ("The box arrived crushed and the inner tray was shattered.", 1, "packaging_damage"),
            ("The GaN charger overheats severely and smells like burning plastic.", 1, "heating_safety"),
            ("Bluetooth keeps disconnecting during calls.", 2, "connectivity"),
            ("Works great and arrived in good condition, fast charging!", 5, "positive_praise"),
        ]
        for text, rating, expected_label in cases:
            resp = self.client.post(
                "/api/v1/ml/analyze-review",
                json={"review_text": text, "rating": rating},
            )
            self.assertEqual(resp.status_code, 200, resp.text)
            body = resp.json()
            self.assertEqual(body["defect_label"], expected_label, f"text={text} got={body}")
            self.assertEqual(body["attribution_source"], "model_prediction")
            self.assertGreaterEqual(body["confidence"], 0.0)
            self.assertLessEqual(body["confidence"], 1.0)
            self.assertLess(body["latency_ms"], 500.0)


class TestPhase3ByodAndRetrain(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_csv_template_downloads(self) -> None:
        for kind in ("sales", "inventory", "demo_sales", "demo_inventory"):
            resp = self.client.get("/api/v1/ingest/seller-csv/template", params={"kind": kind})
            self.assertEqual(resp.status_code, 200, f"kind={kind} failed")
            self.assertIn("sku_id", resp.text)

    def test_invalid_csv_rows_rejected_safely(self) -> None:
        bad_csv = (
            "sku_id,metric_date,actual_sales_units\n"
            "SIM-999,2026-12-20,10\n"
            "SIM-001,2026-12-20,-5\n"
        ).encode("utf-8")
        resp = self.client.post(
            "/api/v1/ingest/seller-csv",
            files={"file": ("bad.csv", bad_csv, "text/csv")},
            data={"dataset_type": "sales"},
        )
        self.assertEqual(resp.status_code, 200, resp.text)
        body = resp.json()
        self.assertEqual(body["status"], "failed")
        self.assertEqual(body["rows_written"], 0)
        self.assertEqual(body["rows_skipped"], 2)

    def test_demo_byod_upload_and_retrain_loop(self) -> None:
        """上传 90 天演示销量/库存 CSV 并触发本地 GRU+Attention 重训，验证 actual_sales_units 生效。"""
        demo_sales = PROJECT_ROOT / "data" / "templates" / "demo_90d_seller_sales.csv"
        demo_inv = PROJECT_ROOT / "data" / "templates" / "demo_seller_inventory.csv"

        with demo_sales.open("rb") as f:
            r_sales = self.client.post(
                "/api/v1/ingest/seller-csv",
                files={"file": ("demo_90d_seller_sales.csv", f, "text/csv")},
                data={"dataset_type": "auto"},
            )
        self.assertEqual(r_sales.status_code, 200, r_sales.text)
        sb = r_sales.json()
        self.assertEqual(sb["status"], "completed")
        self.assertEqual(sb["dataset_type"], "sales")
        self.assertEqual(sb["rows_written"], 450)

        with demo_inv.open("rb") as f:
            r_inv = self.client.post(
                "/api/v1/ingest/seller-csv",
                files={"file": ("demo_seller_inventory.csv", f, "text/csv")},
                data={"dataset_type": "auto"},
            )
        self.assertEqual(r_inv.status_code, 200, r_inv.text)
        ib = r_inv.json()
        self.assertEqual(ib["status"], "completed")
        self.assertEqual(ib["dataset_type"], "inventory")
        self.assertEqual(ib["rows_written"], 5)

        r_retrain = self.client.post("/api/v1/ml/retrain-forecast", json={})
        self.assertEqual(r_retrain.status_code, 200, r_retrain.text)
        rb = r_retrain.json()
        self.assertEqual(rb["status"], "completed", rb)
        self.assertEqual(rb["target_type"], "actual_sales_units")
        self.assertEqual(rb["data_source"], "model_prediction")
        self.assertEqual(len(rb["updated_skus"]), 5)
        self.assertEqual(rb["rows_written"], 70)

        # 验证 /forecasts/SIM-002 已切换为真实模型预测 actual_sales_units 且满足单调区间
        fc = self.client.get("/api/v1/forecasts/SIM-002")
        self.assertEqual(fc.status_code, 200)
        fbody = fc.json()
        self.assertEqual(fbody["replenishment"]["target_type"], "actual_sales_units")
        self.assertEqual(len(fbody["forecast_points"]), 14)
        for pt in fbody["forecast_points"]:
            self.assertGreaterEqual(pt["lower_bound"], 0.0)
            self.assertLessEqual(pt["lower_bound"], pt["predicted_value"])
            self.assertLessEqual(pt["predicted_value"], pt["upper_bound"])


if __name__ == "__main__":
    unittest.main()
