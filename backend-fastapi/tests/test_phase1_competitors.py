r"""Phase 0 & Phase 1 自动化回归与竞品监控闭环测试套件。

运行方式：
    backend-fastapi\.venv\Scripts\python.exe -m unittest discover -s backend-fastapi/tests -v
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import sys
import unittest

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, OperationalError

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import OdsCompetitorPrice  # noqa: E402
from app.services.competitor_service import (  # noqa: E402
    FxRateCache,
    RainforestAdapter,
    SerpApiAmazonAdapter,
    ShopifyPublicJsonAdapter,
    sync_competitors,
)


class TestBaselineAndSchemaContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_existing_routes_regression(self) -> None:
        """保留现有 10 表骨架与 6 组已跑通接口，确保零破坏。"""
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        body = health.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(len(body["table_counts"]), 10)
        for tbl, cnt in body["table_counts"].items():
            self.assertGreaterEqual(cnt, 0, f"表 {tbl} 不可读取")

        for path in [
            "/api/v1/dashboard/overview",
            "/api/v1/skus",
            "/api/v1/alerts",
            "/api/v1/forecasts/replenishment",
            "/api/v1/tickets",
            "/api/v1/copilot/tools",
            "/api/v1/competitors/summary",
            "/api/v1/competitors",
        ]:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, f"{path} 返回非 200: {resp.text}")

    def test_ods_competitor_prices_columns_and_check_constraints(self) -> None:
        """验证 ods_competitor_prices 扩展字段与 ck_price CHECK 约束严格生效。"""
        db = SessionLocal()
        try:
            cols = [
                row[0]
                for row in db.execute(text("SHOW COLUMNS FROM ods_competitor_prices")).fetchall()
            ]
            for expected in ("list_price_amount", "discount_rate", "promo_tag"):
                self.assertIn(expected, cols)

            now = datetime.now(timezone.utc).replace(tzinfo=None)

            # 1) 非法 discount_rate > 1 必须被 ck_price 拒绝
            bad_discount = OdsCompetitorPrice(
                sku_id="SIM-002",
                source_site="unit_test_site",
                competitor_id="TEST-BAD-DISC",
                data_source="collector_fact",
                collected_at=now,
                competitor_name="Bad Discount Item",
                product_url="https://example.com/bad-disc",
                price_amount=Decimal("20.00"),
                original_currency="USD",
                fx_rate=Decimal("1.00000000"),
                converted_amount=Decimal("20.00"),
                converted_currency="USD",
                list_price_amount=Decimal("30.00"),
                discount_rate=Decimal("1.5000"),
                promo_tag="Bad",
            )
            db.add(bad_discount)
            with self.assertRaises((IntegrityError, OperationalError)):
                db.flush()
            db.rollback()

            # 2) 非法换算金额 converted_amount != ROUND(price_amount * fx_rate, 2) 必须被 ck_price 拒绝
            bad_fx = OdsCompetitorPrice(
                sku_id="SIM-002",
                source_site="unit_test_site",
                competitor_id="TEST-BAD-FX",
                data_source="collector_fact",
                collected_at=now,
                competitor_name="Bad FX Item",
                product_url="https://example.com/bad-fx",
                price_amount=Decimal("20.00"),
                original_currency="EUR",
                fx_rate=Decimal("1.10000000"),
                converted_amount=Decimal("99.99"),
                converted_currency="USD",
            )
            db.add(bad_fx)
            with self.assertRaises((IntegrityError, OperationalError)):
                db.flush()
            db.rollback()

            # 3) 合法记录可以通过 CHECK 约束（不提交，测完回滚）
            valid_row = OdsCompetitorPrice(
                sku_id="SIM-002",
                source_site="unit_test_site",
                competitor_id="TEST-OK-1",
                data_source="collector_fact",
                collected_at=now,
                competitor_name="Valid Item",
                product_url="https://example.com/ok",
                price_amount=Decimal("25.00"),
                original_currency="EUR",
                fx_rate=Decimal("1.07035210"),
                converted_amount=Decimal("26.76"),
                converted_currency="USD",
                list_price_amount=Decimal("30.00"),
                discount_rate=Decimal("0.1667"),
                promo_tag="Coupon 17%",
            )
            db.add(valid_row)
            db.flush()
            db.rollback()
        finally:
            db.close()


class TestFxAndAdapters(unittest.TestCase):
    def test_fx_conversion_matches_mysql_rounding(self) -> None:
        cache = FxRateCache()
        rates = {"USD": Decimal("1"), "EUR": Decimal("0.934272"), "JPY": Decimal("161.934861")}

        fx_usd, conv_usd, cur_usd = cache.convert_to_usd(Decimal("29.99"), "USD", rates)
        self.assertEqual(fx_usd, Decimal("1.00000000"))
        self.assertEqual(conv_usd, Decimal("29.99"))
        self.assertEqual(cur_usd, "USD")

        fx_eur, conv_eur, cur_eur = cache.convert_to_usd(Decimal("23.00"), "EUR", rates)
        self.assertIsNotNone(fx_eur)
        self.assertEqual(cur_eur, "USD")
        self.assertEqual(conv_eur, (Decimal("23.00") * fx_eur).quantize(Decimal("0.01")))

        fx_unk, conv_unk, cur_unk = cache.convert_to_usd(Decimal("100.00"), "XYZ", rates)
        self.assertIsNone(fx_unk)
        self.assertIsNone(conv_unk)
        self.assertIsNone(cur_unk)

    def test_serpapi_adapter_parsing(self) -> None:
        payload = {
            "organic_results": [
                {
                    "asin": "B09C5RG6KV",
                    "title": "65W GaN III Fast Charger",
                    "extracted_price": 27.99,
                    "extracted_old_price": 39.99,
                    "coupon": "Save 10% with coupon",
                    "is_prime": True,
                    "link_clean": "https://www.amazon.com/dp/B09C5RG6KV",
                }
            ]
        }

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=payload)

        async def _run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                adapter = SerpApiAmazonAdapter("dummy_test_key")
                return await adapter.fetch_for_sku(
                    {"sku_id": "SIM-002", "amazon_query": "65W GaN charger"}, 3, client
                )

        offers = asyncio.run(_run())
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].price_amount, Decimal("27.99"))
        self.assertEqual(offers[0].list_price_amount, Decimal("39.99"))
        self.assertEqual(offers[0].discount_rate, Decimal("0.3001"))
        self.assertIn("coupon", offers[0].promo_tag.lower())
        self.assertEqual(offers[0].product_url, "https://www.amazon.com/dp/B09C5RG6KV")

    def test_rainforest_adapter_parsing(self) -> None:
        payload = {
            "request_info": {"success": True},
            "search_results": [
                {
                    "asin": "B08T5QN2TR",
                    "title": "65W USB-C Dual Port Charger",
                    "price": {"value": 24.50, "currency": "USD"},
                    "prices": [{"is_rrp": True, "value": 35.00}],
                    "deal": {"badge_text": "Limited time deal"},
                    "is_prime": True,
                    "link": "https://www.amazon.com/dp/B08T5QN2TR",
                }
            ],
        }

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=payload)

        async def _run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                adapter = RainforestAdapter("dummy_rf_key")
                return await adapter.fetch_for_sku(
                    {"sku_id": "SIM-002", "amazon_query": "65W charger"}, 3, client
                )

        offers = asyncio.run(_run())
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].price_amount, Decimal("24.50"))
        self.assertEqual(offers[0].list_price_amount, Decimal("35.00"))
        self.assertEqual(offers[0].discount_rate, Decimal("0.3000"))
        self.assertIn("Limited time deal", offers[0].promo_tag)

    def test_shopify_adapter_parsing_and_tag_sanitization(self) -> None:
        payload = {
            "products": [
                {
                    "id": 998877,
                    "title": "Nexode 65W GaN Fast Charger",
                    "handle": "nexode-65w-gan-charger",
                    "product_type": "Charger",
                    "tags": ["__label:NEW", "Flash Deal", "65W"],
                    "variants": [
                        {"price": "29.99", "compare_at_price": "49.99", "available": True}
                    ],
                },
                {
                    "id": 112233,
                    "title": "$500 Mystery Gift Card",
                    "handle": "mystery-gift-card",
                    "product_type": "Gift Card",
                    "tags": [],
                    "variants": [{"price": "500.00", "compare_at_price": None, "available": True}],
                },
            ]
        }

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=payload)

        entry = {
            "sku_id": "SIM-002",
            "shopify_sources": [
                {
                    "source_site": "ugreen_dtc",
                    "base_url": "https://www.ugreen.com",
                    "currency": "USD",
                    "keywords": ["charger", "gan"],
                    "exclude_keywords": ["gift", "mystery"],
                }
            ],
        }

        async def _run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                adapter = ShopifyPublicJsonAdapter()
                return await adapter.fetch_for_sku(entry, 3, client)

        offers = asyncio.run(_run())
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].discount_rate, Decimal("0.4001"))
        self.assertNotIn("__label:", offers[0].promo_tag or "")
        self.assertIn("Flash Deal", offers[0].promo_tag or "")


class TestFaultToleranceAndApi(unittest.TestCase):
    def test_offline_sync_preserves_existing_snapshots(self) -> None:
        """断开外网且清空 API Key 时，sync 应优雅返回 failed 且不丢失既有快照。"""
        db = SessionLocal()
        try:
            before_count = int(
                db.scalar(select(func.count()).select_from(OdsCompetitorPrice)) or 0
            )
            self.assertGreater(before_count, 0)

            def offline_handler(request: httpx.Request) -> httpx.Response:
                raise httpx.ConnectError("Simulated offline network", request=request)

            empty_key_settings = Settings(
                competitor_provider="serpapi",
                serpapi_key="",
                rainforest_api_key="",
                fx_api_url="https://open.er-api.com/v6/latest/USD",
            )

            async def _run():
                async with httpx.AsyncClient(
                    transport=httpx.MockTransport(offline_handler)
                ) as client:
                    return await sync_competitors(
                        db,
                        sku_ids=["SIM-002"],
                        provider="auto",
                        max_items_per_sku=2,
                        settings=empty_key_settings,
                        http_client=client,
                    )

            res = asyncio.run(_run())
            after_count = int(
                db.scalar(select(func.count()).select_from(OdsCompetitorPrice)) or 0
            )
            self.assertEqual(res.status, "failed")
            self.assertEqual(res.synced_rows, 0)
            self.assertEqual(after_count, before_count)
            self.assertEqual(res.existing_snapshot_count, before_count)
            self.assertTrue(len(res.warnings) > 0)
        finally:
            db.close()

    def test_competitors_filters_and_async_sync_route(self) -> None:
        client = TestClient(app)

        r_all = client.get("/api/v1/competitors")
        self.assertEqual(r_all.status_code, 200)
        all_data = r_all.json()
        self.assertGreater(all_data["total"], 0)

        r_seed = client.get("/api/v1/competitors", params={"data_source": "mock_seed"})
        self.assertEqual(r_seed.status_code, 200)
        for item in r_seed.json()["items"]:
            self.assertEqual(item["data_source"], "mock_seed")

        r_promo = client.get("/api/v1/competitors", params={"only_promo": True})
        self.assertEqual(r_promo.status_code, 200)
        for item in r_promo.json()["items"]:
            self.assertTrue(
                bool(item.get("promo_tag")) or (item.get("discount_rate") or 0) > 0
            )

        r_sku = client.get("/api/v1/competitors", params={"sku_id": "SIM-002"})
        self.assertEqual(r_sku.status_code, 200)
        for item in r_sku.json()["items"]:
            self.assertEqual(item["sku_id"], "SIM-002")

        r_sum = client.get("/api/v1/competitors/summary")
        self.assertEqual(r_sum.status_code, 200)
        s = r_sum.json()
        self.assertEqual(s["fx_base_currency"], "USD")
        self.assertGreaterEqual(s["monitored_competitor_count"], 4)


if __name__ == "__main__":
    unittest.main()
