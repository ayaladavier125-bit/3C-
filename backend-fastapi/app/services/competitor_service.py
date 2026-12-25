from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
import logging
from pathlib import Path
import re
import time
from typing import Any, Optional

import httpx
from sqlalchemy import desc, func, select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.constants import CATEGORY_LABELS
from app.core.database import SessionLocal
from app.models.entities import DimSku, OdsCompetitorPrice
from app.schemas.api_schemas import (
    CompetitorListResponse,
    CompetitorMonitorItem,
    CompetitorSummary,
    CompetitorSyncResponse,
)

logger = logging.getLogger(__name__)

WATCHLIST_PATH = Path(__file__).resolve().parents[1] / "core" / "competitor_watchlist.json"
FX_CACHE_TTL_SECONDS = 6 * 3600  # 6 小时内存 TTL 缓存
HTTP_TIMEOUT_SECONDS = 12.0
USER_AGENT = "Amazon3C-Intelligence-Monitor/1.1 (+https://github.com/local-project)"


@dataclass
class RawCompetitorOffer:
    sku_id: str
    competitor_id: str
    competitor_name: str
    source_site: str
    product_url: str
    price_amount: Decimal
    original_currency: str
    list_price_amount: Optional[Decimal] = None
    discount_rate: Optional[Decimal] = None
    promo_tag: Optional[str] = None


# ---------- 金额与折扣规范化工具 ----------
def _to_float(value: Optional[Decimal]) -> Optional[float]:
    return float(value) if value is not None else None


def _parse_decimal(raw: Any) -> Optional[Decimal]:
    if raw is None or raw == "":
        return None
    if isinstance(raw, Decimal):
        return raw
    if isinstance(raw, (int, float)):
        try:
            d = Decimal(str(raw))
            return d if d.is_finite() else None
        except InvalidOperation:
            return None
    text = str(raw).strip()
    if not text:
        return None
    match = re.search(r"(\d[\d,]*\.?\d*)", text)
    if not match:
        return None
    cleaned = match.group(1).replace(",", "")
    try:
        d = Decimal(cleaned)
        return d if d.is_finite() else None
    except InvalidOperation:
        return None


def _quantize_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _compute_discount_rate(
    price_amount: Decimal, list_price_amount: Optional[Decimal]
) -> Optional[Decimal]:
    if list_price_amount is None or list_price_amount <= Decimal("0"):
        return None
    if list_price_amount <= price_amount:
        return None
    rate = (list_price_amount - price_amount) / list_price_amount
    rate = rate.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    if rate <= Decimal("0") or rate > Decimal("1"):
        return None
    return rate


def _normalize_id(prefix: str, raw_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", raw_id.strip()).strip("-")
    candidate = f"{prefix}-{cleaned}" if prefix else cleaned
    if len(candidate) <= 64:
        return candidate
    digest = hashlib.sha1(candidate.encode("utf-8")).hexdigest()[:10]
    return f"{candidate[:53]}-{digest}"


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------- 汇率转换模块（6h TTL 内存缓存） ----------
class FxRateCache:
    def __init__(self, ttl_seconds: int = FX_CACHE_TTL_SECONDS) -> None:
        self.ttl_seconds = ttl_seconds
        self._rates_per_usd: dict[str, Decimal] = {"USD": Decimal("1")}
        self._fetched_at_monotonic: float = 0.0

    def is_fresh(self) -> bool:
        return (
            self._fetched_at_monotonic > 0
            and (time.monotonic() - self._fetched_at_monotonic) < self.ttl_seconds
            and len(self._rates_per_usd) > 1
        )

    async def get_rates_per_usd(
        self,
        fx_api_url: str,
        client: Optional[httpx.AsyncClient] = None,
    ) -> dict[str, Decimal]:
        if self.is_fresh():
            return self._rates_per_usd

        if not fx_api_url:
            return self._rates_per_usd

        close_client = client is None
        http_client = client or httpx.AsyncClient(
            timeout=HTTP_TIMEOUT_SECONDS,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )
        try:
            resp = await http_client.get(fx_api_url)
            resp.raise_for_status()
            payload = resp.json()
            raw_rates = payload.get("rates") or {}
            parsed: dict[str, Decimal] = {"USD": Decimal("1")}
            for code, val in raw_rates.items():
                if isinstance(code, str) and len(code) == 3:
                    d = _parse_decimal(val)
                    if d is not None and d > Decimal("0"):
                        parsed[code.upper()] = d
            if len(parsed) > 1:
                self._rates_per_usd = parsed
                self._fetched_at_monotonic = time.monotonic()
        except Exception as exc:
            logger.warning("汇率 API 获取失败，使用已有缓存/免换算兜底: %s", exc)
        finally:
            if close_client:
                await http_client.aclose()

        return self._rates_per_usd

    def convert_to_usd(
        self,
        price_amount: Decimal,
        original_currency: str,
        rates_per_usd: Optional[dict[str, Decimal]] = None,
    ) -> tuple[Optional[Decimal], Optional[Decimal], Optional[str]]:
        """严格满足 MySQL CHECK 约束 ck_price:
        converted_amount = ROUND(price_amount * fx_rate, 2)
        且当 original_currency == converted_currency 时 fx_rate = 1。
        """
        cur = (original_currency or "USD").strip().upper()[:3]
        money = _quantize_money(price_amount)
        if cur == "USD":
            return Decimal("1.00000000"), money, "USD"

        rate_map = rates_per_usd if rates_per_usd is not None else self._rates_per_usd
        units_per_usd = rate_map.get(cur)
        if units_per_usd is None or units_per_usd <= Decimal("0"):
            return None, None, None

        fx_rate = (Decimal("1") / units_per_usd).quantize(
            Decimal("0.00000001"), rounding=ROUND_HALF_UP
        )
        if fx_rate <= Decimal("0"):
            return None, None, None
        converted = (money * fx_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return fx_rate, converted, "USD"


_fx_cache = FxRateCache()


# ---------- Watchlist 配置加载 ----------
def load_watchlist() -> list[dict[str, Any]]:
    if not WATCHLIST_PATH.exists():
        logger.warning("未找到 competitor_watchlist.json: %s", WATCHLIST_PATH)
        return []
    return json.loads(WATCHLIST_PATH.read_text(encoding="utf-8"))


# ---------- 三层采集适配器 ----------
class BaseCompetitorAdapter:
    name: str = "base"

    async def fetch_for_sku(
        self,
        entry: dict[str, Any],
        max_items: int,
        client: httpx.AsyncClient,
    ) -> list[RawCompetitorOffer]:
        raise NotImplementedError


class SerpApiAmazonAdapter(BaseCompetitorAdapter):
    name = "serpapi"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key.strip()

    async def fetch_for_sku(
        self,
        entry: dict[str, Any],
        max_items: int,
        client: httpx.AsyncClient,
    ) -> list[RawCompetitorOffer]:
        if not self.api_key:
            raise RuntimeError("SERPAPI_KEY 未配置")

        sku_id = entry["sku_id"]
        query = entry.get("amazon_query") or entry.get("category") or "3C electronics"
        resp = await client.get(
            "https://serpapi.com/search.json",
            params={
                "engine": "amazon",
                "amazon_domain": "amazon.com",
                "k": query,
                "api_key": self.api_key,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("error"):
            raise RuntimeError(f"SerpAPI 返回错误: {data['error']}")

        offers: list[RawCompetitorOffer] = []
        for item in data.get("organic_results") or []:
            price = _parse_decimal(item.get("extracted_price") or item.get("price"))
            if price is None or price <= Decimal("0"):
                continue
            asin = str(item.get("asin") or "").strip()
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            comp_id = _normalize_id("AMZ", asin or hashlib.sha1(title.encode()).hexdigest()[:12])
            product_url = str(item.get("link_clean") or item.get("link") or "").strip()
            if not product_url and asin:
                product_url = f"https://www.amazon.com/dp/{asin}"
            if not product_url:
                continue

            list_price = _parse_decimal(
                item.get("extracted_old_price") or item.get("old_price")
            )
            if list_price is not None and list_price <= price:
                list_price = None
            discount_rate = _compute_discount_rate(price, list_price)

            promo_parts: list[str] = []
            if item.get("coupon"):
                promo_parts.append(str(item["coupon"]).strip())
            for badge in item.get("badges") or []:
                if isinstance(badge, str) and badge.strip():
                    promo_parts.append(badge.strip())
            if item.get("is_prime"):
                promo_parts.append("Prime")
            if discount_rate and not promo_parts:
                promo_parts.append(f"Deal -{int(discount_rate * 100)}%")
            promo_tag = " · ".join(dict.fromkeys(promo_parts))[:128] or None

            offers.append(
                RawCompetitorOffer(
                    sku_id=sku_id,
                    competitor_id=comp_id,
                    competitor_name=title[:255],
                    source_site="amazon_us_serpapi",
                    product_url=product_url[:512],
                    price_amount=_quantize_money(price),
                    original_currency="USD",
                    list_price_amount=_quantize_money(list_price) if list_price else None,
                    discount_rate=discount_rate,
                    promo_tag=promo_tag,
                )
            )
            if len(offers) >= max_items:
                break
        return offers


class RainforestAdapter(BaseCompetitorAdapter):
    name = "rainforest"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key.strip()

    async def fetch_for_sku(
        self,
        entry: dict[str, Any],
        max_items: int,
        client: httpx.AsyncClient,
    ) -> list[RawCompetitorOffer]:
        if not self.api_key:
            raise RuntimeError("RAINFOREST_API_KEY 未配置")

        sku_id = entry["sku_id"]
        query = entry.get("amazon_query") or entry.get("category") or "3C electronics"
        resp = await client.get(
            "https://api.rainforestapi.com/request",
            params={
                "api_key": self.api_key,
                "type": "search",
                "amazon_domain": "amazon.com",
                "search_term": query,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        req_info = data.get("request_info") or {}
        if req_info.get("success") is False:
            raise RuntimeError(f"Rainforest 返回失败: {req_info.get('message')}")

        offers: list[RawCompetitorOffer] = []
        for item in data.get("search_results") or []:
            price_obj = item.get("price") or {}
            price = _parse_decimal(price_obj.get("value") or price_obj.get("raw"))
            if price is None or price <= Decimal("0"):
                continue
            asin = str(item.get("asin") or "").strip()
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            comp_id = _normalize_id("RF", asin or hashlib.sha1(title.encode()).hexdigest()[:12])
            product_url = str(item.get("link") or "").strip()
            if not product_url and asin:
                product_url = f"https://www.amazon.com/dp/{asin}"
            if not product_url:
                continue

            currency = str(price_obj.get("currency") or "USD").strip().upper()[:3]
            list_price = None
            for p_entry in item.get("prices") or []:
                if p_entry.get("is_rrp") or "list" in str(p_entry.get("name", "")).lower():
                    list_price = _parse_decimal(p_entry.get("value") or p_entry.get("raw"))
                    break
            if list_price is not None and list_price <= price:
                list_price = None
            discount_rate = _compute_discount_rate(price, list_price)

            promo_parts: list[str] = []
            coupon = item.get("coupon") or {}
            if coupon.get("badge_text"):
                promo_parts.append(str(coupon["badge_text"]).strip())
            deal = item.get("deal") or {}
            if deal.get("badge_text"):
                promo_parts.append(str(deal["badge_text"]).strip())
            if item.get("is_prime"):
                promo_parts.append("Prime")
            if discount_rate and not promo_parts:
                promo_parts.append(f"Deal -{int(discount_rate * 100)}%")
            promo_tag = " · ".join(dict.fromkeys(promo_parts))[:128] or None

            offers.append(
                RawCompetitorOffer(
                    sku_id=sku_id,
                    competitor_id=comp_id,
                    competitor_name=title[:255],
                    source_site="amazon_us_rainforest",
                    product_url=product_url[:512],
                    price_amount=_quantize_money(price),
                    original_currency=currency,
                    list_price_amount=_quantize_money(list_price) if list_price else None,
                    discount_rate=discount_rate,
                    promo_tag=promo_tag,
                )
            )
            if len(offers) >= max_items:
                break
        return offers


class ShopifyPublicJsonAdapter(BaseCompetitorAdapter):
    """零成本兜底适配器：抓取配置好的出海 3C 品牌独立站公开 /products.json。"""

    name = "shopify_fallback"

    def __init__(self) -> None:
        self._catalog_cache: dict[str, list[dict[str, Any]]] = {}

    async def _fetch_store_products(
        self, base_url: str, client: httpx.AsyncClient
    ) -> list[dict[str, Any]]:
        normalized = base_url.rstrip("/")
        if normalized in self._catalog_cache:
            return self._catalog_cache[normalized]
        resp = await client.get(f"{normalized}/products.json", params={"limit": 60})
        resp.raise_for_status()
        products = resp.json().get("products") or []
        self._catalog_cache[normalized] = products
        return products

    async def fetch_for_sku(
        self,
        entry: dict[str, Any],
        max_items: int,
        client: httpx.AsyncClient,
    ) -> list[RawCompetitorOffer]:
        sku_id = entry["sku_id"]
        sources = entry.get("shopify_sources") or []
        if not sources:
            return []

        scored_offers: list[tuple[int, int, RawCompetitorOffer]] = []
        last_error: Optional[Exception] = None

        for src in sources:
            base_url = str(src.get("base_url") or "").rstrip("/")
            source_site = str(src.get("source_site") or "shopify_dtc")[:64]
            currency = str(src.get("currency") or "USD").upper()[:3]
            keywords = [str(k).lower() for k in (src.get("keywords") or [])]
            exclude_keywords = [str(k).lower() for k in (src.get("exclude_keywords") or [])]

            if not base_url:
                continue
            try:
                products = await self._fetch_store_products(base_url, client)
            except Exception as exc:
                last_error = exc
                logger.warning("Shopify 独立站 %s 拉取失败: %s", base_url, exc)
                continue

            for prod in products:
                title = str(prod.get("title") or "").strip()
                handle = str(prod.get("handle") or "").strip()
                if not title or not handle:
                    continue
                product_type = str(prod.get("product_type") or "")
                raw_tags = prod.get("tags") or []
                tags_list = (
                    [str(t).strip() for t in raw_tags]
                    if isinstance(raw_tags, list)
                    else [t.strip() for t in str(raw_tags).split(",") if t.strip()]
                )
                searchable = f"{title} {product_type} {' '.join(tags_list)}".lower()

                if any(ex in searchable for ex in exclude_keywords):
                    continue

                match_score = sum(1 for kw in keywords if kw in searchable) if keywords else 1
                if keywords and match_score == 0:
                    continue

                # 选取首个有效在售（或最低有效正价）variant
                variants = prod.get("variants") or []
                chosen_price: Optional[Decimal] = None
                chosen_list_price: Optional[Decimal] = None
                for var in variants:
                    p = _parse_decimal(var.get("price"))
                    if p is None or p < Decimal("5.00") or p > Decimal("500.00"):
                        continue
                    cmp_p = _parse_decimal(var.get("compare_at_price"))
                    if cmp_p is not None and cmp_p <= p:
                        cmp_p = None
                    if chosen_price is None or (var.get("available") and cmp_p is not None):
                        chosen_price = p
                        chosen_list_price = cmp_p
                        if var.get("available"):
                            break

                if chosen_price is None:
                    continue

                price_q = _quantize_money(chosen_price)
                list_q = _quantize_money(chosen_list_price) if chosen_list_price else None
                discount_rate = _compute_discount_rate(price_q, list_q)

                promo_parts: list[str] = []
                if discount_rate is not None:
                    promo_parts.append(f"限时立减 {int(round(float(discount_rate) * 100))}%")
                for tag in tags_list:
                    if ":" in tag or tag.startswith("_"):
                        continue
                    low = tag.lower()
                    if any(k in low for k in ("deal", "sale", "coupon", "flash", "promo", "hot", "best")):
                        if len(tag) <= 24:
                            promo_parts.append(tag)
                            break
                promo_tag = " · ".join(dict.fromkeys(promo_parts))[:128] or None

                comp_id = _normalize_id(source_site, str(prod.get("id") or handle))
                offer = RawCompetitorOffer(
                    sku_id=sku_id,
                    competitor_id=comp_id,
                    competitor_name=title[:255],
                    source_site=source_site,
                    product_url=f"{base_url}/products/{handle}"[:512],
                    price_amount=price_q,
                    original_currency=currency,
                    list_price_amount=list_q,
                    discount_rate=discount_rate,
                    promo_tag=promo_tag,
                )
                has_discount = 1 if discount_rate is not None else 0
                scored_offers.append((match_score, has_discount, offer))

        if not scored_offers and last_error is not None:
            raise last_error

        # 按关键词命中度 + 是否有促销折扣排序，兼顾不同来源站点多样性
        scored_offers.sort(key=lambda x: (x[0], x[1]), reverse=True)
        selected: list[RawCompetitorOffer] = []
        seen_ids: set[str] = set()
        for _, _, offer in scored_offers:
            if offer.competitor_id in seen_ids:
                continue
            seen_ids.add(offer.competitor_id)
            selected.append(offer)
            if len(selected) >= max_items:
                break
        return selected


# ---------- 适配器解析与数据库写入 ----------
def _resolve_adapter_chain(
    provider: str, settings: Settings
) -> tuple[list[BaseCompetitorAdapter], list[str]]:
    warnings: list[str] = []
    req = (provider or "auto").strip().lower()
    if req == "auto":
        req = (settings.competitor_provider or "serpapi").strip().lower()

    chain: list[BaseCompetitorAdapter] = []

    if req == "serpapi":
        if settings.serpapi_key.strip():
            chain.append(SerpApiAmazonAdapter(settings.serpapi_key))
        else:
            warnings.append("SERPAPI_KEY 未配置，已自动跳过 SerpAPI 并启用兜底适配器。")
        if settings.rainforest_api_key.strip():
            chain.append(RainforestAdapter(settings.rainforest_api_key))
        chain.append(ShopifyPublicJsonAdapter())
    elif req == "rainforest":
        if settings.rainforest_api_key.strip():
            chain.append(RainforestAdapter(settings.rainforest_api_key))
        else:
            warnings.append("RAINFOREST_API_KEY 未配置，已自动跳过 Rainforest 并启用兜底适配器。")
        if settings.serpapi_key.strip():
            chain.append(SerpApiAmazonAdapter(settings.serpapi_key))
        chain.append(ShopifyPublicJsonAdapter())
    else:
        chain.append(ShopifyPublicJsonAdapter())

    return chain, warnings


def _persist_offers(
    db: Session,
    offers: list[RawCompetitorOffer],
    rates_per_usd: dict[str, Decimal],
    collected_at: datetime,
) -> int:
    if not offers:
        return 0

    rows: list[dict[str, Any]] = []
    for offer in offers:
        if offer.price_amount < Decimal("0"):
            continue
        fx_rate, converted_amount, converted_currency = _fx_cache.convert_to_usd(
            offer.price_amount, offer.original_currency, rates_per_usd=rates_per_usd
        )
        list_price = (
            offer.list_price_amount
            if (offer.list_price_amount is not None and offer.list_price_amount >= Decimal("0"))
            else None
        )
        discount = (
            offer.discount_rate
            if (
                offer.discount_rate is not None
                and Decimal("0") <= offer.discount_rate <= Decimal("1")
            )
            else None
        )
        rows.append(
            {
                "sku_id": offer.sku_id,
                "competitor_id": offer.competitor_id[:64],
                "competitor_name": offer.competitor_name[:255],
                "source_site": offer.source_site[:64],
                "product_url": offer.product_url[:512],
                "collected_at": collected_at,
                "price_amount": offer.price_amount,
                "original_currency": offer.original_currency.upper()[:3],
                "fx_rate": fx_rate,
                "converted_amount": converted_amount,
                "converted_currency": converted_currency,
                "list_price_amount": list_price,
                "discount_rate": discount,
                "promo_tag": offer.promo_tag[:128] if offer.promo_tag else None,
                "data_source": "collector_fact",
            }
        )

    if not rows:
        return 0

    stmt = mysql_insert(OdsCompetitorPrice).values(rows)
    upsert_stmt = stmt.on_duplicate_key_update(
        competitor_name=stmt.inserted.competitor_name,
        product_url=stmt.inserted.product_url,
        price_amount=stmt.inserted.price_amount,
        original_currency=stmt.inserted.original_currency,
        fx_rate=stmt.inserted.fx_rate,
        converted_amount=stmt.inserted.converted_amount,
        converted_currency=stmt.inserted.converted_currency,
        list_price_amount=stmt.inserted.list_price_amount,
        discount_rate=stmt.inserted.discount_rate,
        promo_tag=stmt.inserted.promo_tag,
    )
    db.execute(upsert_stmt)
    db.commit()
    return len(rows)


async def sync_competitors(
    db: Session,
    sku_ids: Optional[list[str]] = None,
    provider: str = "auto",
    max_items_per_sku: int = 3,
    settings: Optional[Settings] = None,
    http_client: Optional[httpx.AsyncClient] = None,
) -> CompetitorSyncResponse:
    """后台/手动触发异步拉取最新竞品数据并幂等写入 ods_competitor_prices。

    任何外部超时、断网或配额耗尽均记录日志与 warnings，保留既有历史快照，绝不清空旧数据。
    """
    cfg = settings or get_settings()
    existing_count = int(
        db.scalar(select(func.count()).select_from(OdsCompetitorPrice)) or 0
    )

    watchlist = load_watchlist()
    if sku_ids:
        target_set = {s.strip() for s in sku_ids if s.strip()}
        watchlist = [entry for entry in watchlist if entry.get("sku_id") in target_set]

    # 仅保留 dim_sku 中真实存在的 SKU，防止触发外键约束异常
    valid_skus = set(db.scalars(select(DimSku.sku_id)).all())
    entries = [entry for entry in watchlist if entry.get("sku_id") in valid_skus]

    if not entries:
        return CompetitorSyncResponse(
            status="failed",
            provider_requested=provider,
            provider_used="none",
            synced_rows=0,
            skus_attempted=0,
            skus_succeeded=0,
            existing_snapshot_count=existing_count,
            synced_at=None,
            message="未匹配到可同步的监控清单 SKU，现有历史快照保持不变。",
            warnings=["competitor_watchlist.json 中未找到匹配的有效 SKU。"],
        )

    adapter_chain, warnings = _resolve_adapter_chain(provider, cfg)
    used_providers: list[str] = []
    collected_offers: list[RawCompetitorOffer] = []
    skus_succeeded = 0

    close_client = http_client is None
    client = http_client or httpx.AsyncClient(
        timeout=HTTP_TIMEOUT_SECONDS,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
    )

    try:
        rates_per_usd = await _fx_cache.get_rates_per_usd(cfg.fx_api_url, client=client)

        for entry in entries:
            sku_id = entry["sku_id"]
            sku_offers: list[RawCompetitorOffer] = []
            for adapter in adapter_chain:
                try:
                    sku_offers = await adapter.fetch_for_sku(entry, max_items_per_sku, client)
                    if sku_offers:
                        if adapter.name not in used_providers:
                            used_providers.append(adapter.name)
                        break
                    warnings.append(f"{sku_id}: {adapter.name} 未返回有效商品，尝试下一层适配器。")
                except Exception as exc:
                    msg = f"{sku_id}: {adapter.name} 拉取失败（{type(exc).__name__}: {exc}）"
                    logger.warning(msg)
                    warnings.append(msg)

            if sku_offers:
                skus_succeeded += 1
                collected_offers.extend(sku_offers)
    finally:
        if close_client:
            await client.aclose()

    collected_at = _utc_now_naive()
    synced_rows = 0
    if collected_offers:
        try:
            synced_rows = _persist_offers(db, collected_offers, rates_per_usd, collected_at)
        except Exception as exc:
            db.rollback()
            logger.exception("竞品快照写库失败，保留旧快照: %s", exc)
            warnings.append(f"写库异常，已回滚并保留旧快照: {exc}")
            return CompetitorSyncResponse(
                status="failed",
                provider_requested=provider,
                provider_used=",".join(used_providers) or "none",
                synced_rows=0,
                skus_attempted=len(entries),
                skus_succeeded=0,
                existing_snapshot_count=existing_count,
                synced_at=None,
                message="竞品写库失败，已保留历史快照不丢失。",
                warnings=warnings,
            )

    new_total = int(db.scalar(select(func.count()).select_from(OdsCompetitorPrice)) or 0)
    provider_used = ",".join(used_providers) if used_providers else "none"

    if synced_rows == 0:
        return CompetitorSyncResponse(
            status="failed",
            provider_requested=provider,
            provider_used=provider_used,
            synced_rows=0,
            skus_attempted=len(entries),
            skus_succeeded=0,
            existing_snapshot_count=new_total,
            synced_at=None,
            message="外部竞品源暂不可达或无新数据，已安全保留现有历史快照。",
            warnings=warnings,
        )

    effective_req = (
        cfg.competitor_provider.lower() if provider == "auto" else provider.lower()
    )
    if skus_succeeded < len(entries):
        status = "partial"
        message = (
            f"部分同步完成：成功更新 {skus_succeeded}/{len(entries)} 个 SKU、"
            f"写入 {synced_rows} 条实时竞品快照（来源：{provider_used}）。"
        )
    elif effective_req != "shopify_fallback" and used_providers == ["shopify_fallback"]:
        status = "fallback_completed"
        message = (
            f"已通过出海 3C 独立站公开接口兜底同步 {skus_succeeded} 个 SKU、"
            f"共 {synced_rows} 条 2026 实时竞品快照。"
        )
    else:
        status = "completed"
        message = (
            f"实时竞品同步完成：覆盖 {skus_succeeded} 个 SKU、"
            f"共写入 {synced_rows} 条最新快照（来源：{provider_used}）。"
        )

    return CompetitorSyncResponse(
        status=status,
        provider_requested=provider,
        provider_used=provider_used,
        synced_rows=synced_rows,
        skus_attempted=len(entries),
        skus_succeeded=skus_succeeded,
        existing_snapshot_count=new_total,
        synced_at=collected_at,
        message=message,
        warnings=warnings,
    )


async def run_background_sync(
    sku_ids: Optional[list[str]] = None,
    provider: str = "auto",
    max_items_per_sku: int = 3,
) -> None:
    """供 FastAPI BackgroundTasks 调用的独立会话后台同步入口。"""
    db = SessionLocal()
    try:
        res = await sync_competitors(
            db,
            sku_ids=sku_ids,
            provider=provider,
            max_items_per_sku=max_items_per_sku,
        )
        logger.info("后台竞品同步结束: status=%s synced_rows=%d", res.status, res.synced_rows)
    except Exception:
        logger.exception("后台竞品同步任务异常")
    finally:
        db.close()


# ---------- 查询与总览聚合 ----------
def _extract_latest_and_prev(
    db: Session,
    sku_id: Optional[str] = None,
    data_source: Optional[str] = None,
) -> list[tuple[OdsCompetitorPrice, Optional[OdsCompetitorPrice], DimSku]]:
    stmt = (
        select(OdsCompetitorPrice, DimSku)
        .join(DimSku, OdsCompetitorPrice.sku_id == DimSku.sku_id)
        .order_by(desc(OdsCompetitorPrice.collected_at))
    )
    if sku_id:
        stmt = stmt.where(OdsCompetitorPrice.sku_id == sku_id)
    if data_source:
        stmt = stmt.where(OdsCompetitorPrice.data_source == data_source)

    rows = db.execute(stmt).all()
    grouped: dict[tuple[str, str, str, str], list[tuple[OdsCompetitorPrice, DimSku]]] = {}
    for price_row, sku_row in rows:
        key = (
            price_row.sku_id,
            price_row.source_site,
            price_row.competitor_id,
            price_row.data_source,
        )
        bucket = grouped.setdefault(key, [])
        if len(bucket) < 2:
            bucket.append((price_row, sku_row))

    results: list[tuple[OdsCompetitorPrice, Optional[OdsCompetitorPrice], DimSku]] = []
    for bucket in grouped.values():
        latest_row, sku_row = bucket[0]
        prev_row = bucket[1][0] if len(bucket) > 1 else None
        results.append((latest_row, prev_row, sku_row))
    return results


def _effective_usd_price(row: OdsCompetitorPrice) -> Optional[float]:
    if row.converted_amount is not None and (row.converted_currency or "USD").upper() == "USD":
        return float(row.converted_amount)
    if row.original_currency.upper() == "USD":
        return float(row.price_amount)
    return None


def _build_monitor_item(
    latest: OdsCompetitorPrice,
    prev: Optional[OdsCompetitorPrice],
    sku: DimSku,
) -> CompetitorMonitorItem:
    our_ref = _to_float(sku.reference_price)
    our_cur = sku.currency
    comp_usd = _effective_usd_price(latest)

    price_diff_usd: Optional[float] = None
    price_diff_pct: Optional[float] = None
    is_below_our_price = False
    if our_ref is not None and our_ref > 0 and comp_usd is not None and (our_cur or "USD").upper() == "USD":
        price_diff_usd = round(comp_usd - our_ref, 2)
        price_diff_pct = round((comp_usd - our_ref) / our_ref, 4)
        is_below_our_price = comp_usd < our_ref

    recent_change: Optional[float] = None
    recent_change_pct: Optional[float] = None
    prev_collected_at: Optional[datetime] = None
    if prev is not None:
        prev_collected_at = prev.collected_at
        prev_usd = _effective_usd_price(prev)
        if comp_usd is not None and prev_usd is not None and prev_usd > 0:
            recent_change = round(comp_usd - prev_usd, 2)
            recent_change_pct = round((comp_usd - prev_usd) / prev_usd, 4)
        elif prev.original_currency == latest.original_currency and float(prev.price_amount) > 0:
            recent_change = round(float(latest.price_amount) - float(prev.price_amount), 2)
            recent_change_pct = round(
                (float(latest.price_amount) - float(prev.price_amount)) / float(prev.price_amount),
                4,
            )

    return CompetitorMonitorItem(
        sku_id=latest.sku_id,
        sku_title=sku.title,
        category=sku.category,
        category_zh=CATEGORY_LABELS.get(sku.category, sku.category),
        our_reference_price=our_ref,
        our_currency=our_cur,
        competitor_id=latest.competitor_id,
        competitor_name=latest.competitor_name,
        source_site=latest.source_site,
        product_url=latest.product_url,
        collected_at=latest.collected_at,
        price_amount=float(latest.price_amount),
        original_currency=latest.original_currency,
        fx_rate=_to_float(latest.fx_rate),
        converted_amount=_to_float(latest.converted_amount),
        converted_currency=latest.converted_currency,
        list_price_amount=_to_float(latest.list_price_amount),
        discount_rate=_to_float(latest.discount_rate),
        promo_tag=latest.promo_tag,
        data_source=latest.data_source,
        price_diff_usd=price_diff_usd,
        price_diff_pct=price_diff_pct,
        is_below_our_price=is_below_our_price,
        recent_price_change_usd=recent_change,
        recent_price_change_pct=recent_change_pct,
        previous_collected_at=prev_collected_at,
    )


def list_competitors(
    db: Session,
    sku_id: Optional[str] = None,
    only_promo: bool = False,
    data_source: Optional[str] = None,
    only_below_our_price: bool = False,
) -> CompetitorListResponse:
    pairs = _extract_latest_and_prev(db, sku_id=sku_id, data_source=data_source)
    items = [_build_monitor_item(latest, prev, sku) for latest, prev, sku in pairs]

    if only_promo:
        items = [
            it
            for it in items
            if (it.promo_tag and it.promo_tag.strip())
            or (it.discount_rate is not None and it.discount_rate > 0)
        ]
    if only_below_our_price:
        items = [it for it in items if it.is_below_our_price]

    # 真实采集优先展示，其次按最新采集时间倒序，再按低价威胁与 SKU 排序
    items.sort(
        key=lambda it: (
            0 if it.data_source == "collector_fact" else 1,
            -it.collected_at.timestamp(),
            0 if it.is_below_our_price else 1,
            it.sku_id,
        )
    )

    latest_ts = max((it.collected_at for it in items), default=None)
    return CompetitorListResponse(
        total=len(items),
        latest_collected_at=latest_ts,
        items=items,
    )


def get_competitor_summary(db: Session, settings: Optional[Settings] = None) -> CompetitorSummary:
    cfg = settings or get_settings()
    pairs = _extract_latest_and_prev(db)
    items = [_build_monitor_item(latest, prev, sku) for latest, prev, sku in pairs]

    covered_skus = {it.sku_id for it in items}
    below_count = sum(1 for it in items if it.is_below_our_price)
    promo_count = sum(
        1
        for it in items
        if (it.promo_tag and it.promo_tag.strip())
        or (it.discount_rate is not None and it.discount_rate > 0)
    )
    live_count = sum(1 for it in items if it.data_source == "collector_fact")
    mock_count = sum(1 for it in items if it.data_source == "mock_seed")
    latest_ts = max((it.collected_at for it in items), default=None)

    # 识别当前实际激活的采集策略（不泄露任何密钥内容）
    pref = (cfg.competitor_provider or "serpapi").strip().lower()
    if pref == "serpapi" and cfg.serpapi_key.strip():
        active_provider = "serpapi"
    elif pref == "rainforest" and cfg.rainforest_api_key.strip():
        active_provider = "rainforest"
    elif cfg.serpapi_key.strip():
        active_provider = "serpapi"
    elif cfg.rainforest_api_key.strip():
        active_provider = "rainforest"
    else:
        active_provider = "shopify_fallback"

    return CompetitorSummary(
        monitored_competitor_count=len(items),
        covered_sku_count=len(covered_skus),
        below_our_price_count=below_count,
        promo_competitor_count=promo_count,
        live_fact_count=live_count,
        mock_seed_count=mock_count,
        latest_collected_at=latest_ts,
        active_provider=active_provider,
        fx_base_currency="USD",
    )
