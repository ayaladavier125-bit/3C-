from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.constants import OWNER_ROLE_LABELS
from app.models.entities import DimSku, DwsRealtimeAlert
from app.schemas.api_schemas import (
    AlertDiagnosisResponse,
    CitationCard,
    CopilotChatRequest,
    CopilotChatResponse,
    CopilotToolSpec,
    TicketCreateRequest,
)
from app.services.alert_service import get_alert_detail, list_alerts
from app.services.competitor_service import get_competitor_summary, list_competitors
from app.services.forecast_service import get_sku_forecast_detail, list_replenishment_items
from app.services.llm_client import LlmClientError, OpenAICompatibleLlmClient
from app.services.metrics_service import get_dashboard_overview, get_defect_breakdown
from app.services.sku_service import get_sku_detail

logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 4

# DeepSeek 兼容接口在少数场景（尤其是 tool_choice="none" 后仍尝试调工具）
# 可能把内部 DSML 标签原样泄露到 message.content 中，这里统一检测与剥离。
_DSML_DETECT_RE = re.compile(r"<\s*/?\s*(?:[｜|]\s*)+DSML\s*(?:[｜|]\s*)+", re.IGNORECASE)
_DSML_BLOCK_RE = re.compile(
    r"<\s*(?:[｜|]\s*)+DSML\s*(?:[｜|]\s*)+(?:calls|function_calls|invoke)\b[\s\S]*?(?:<\s*/\s*(?:[｜|]\s*)+DSML\s*(?:[｜|]\s*)+(?:calls|function_calls|invoke)\s*>|$)",
    re.IGNORECASE,
)
_DSML_TAG_RE = re.compile(r"<\s*/?\s*(?:[｜|]\s*)+DSML\s*(?:[｜|]\s*)+[^>]*>", re.IGNORECASE)


def _contains_dsml_markup(text: str) -> bool:
    return bool(text and _DSML_DETECT_RE.search(text))


def _strip_dsml_markup(text: str) -> str:
    if not text:
        return ""
    cleaned = _DSML_BLOCK_RE.sub("", text)
    cleaned = _DSML_TAG_RE.sub("", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned
VALID_PRIORITIES = {"low", "medium", "high"}
VALID_OWNER_ROLES = set(OWNER_ROLE_LABELS.keys())

SYSTEM_PROMPT = """你是「面向亚马逊 3C 跨境卖家的商情预警与智能经营决策系统」的 AI 经营决策副驾驶（FDE Copilot）。
你必须严格遵守以下零幻觉与安全红线：
1. 所有数字、日期、比率、评论数、差评率、库存件数、销量预测值、建议补货量、竞品售价、划线原价、折扣率与促销标签，必须 100% 来自受控工具返回值。
2. 当工具返回为空、`exists=false` 或某项指标为 `null` 时，必须明确回答“暂无数据”或“未在商品库中查到该 SKU”，严禁猜测、推算或编造任何数字、日期或不存在的 `sku_id`。
3. 如需给运营建议整改工单，必须先查询真实 SKU/告警数据确认存在，再调用 `create_action_ticket` 生成工单草稿；工单草稿需要用户在前端点击确认后才落库，严禁声称工单已经自动落库或自动执行。
4. 涉及竞品价格对比、促销分析或差评归因时，主动结合 `query_competitor_intel`、`query_defect_breakdown`、`query_recent_alerts` 等工具交叉验证。
5. 输出排版规范（便于跨境卖家快速扫读）：
   - **结论先行**：先用 1～2 句话直接给出核心结论与关键数字，再展开表格或分点说明。
   - **表格精简克制**：使用标准 GFM Markdown 表格，**最多 5 列**，禁止输出超过 6 列的超宽表；可合并关联信息（如「现价 / 折算USD」「价差 (USD / %)」各占 1 列），数值列使用右对齐（`---:`）。
   - **列名与术语卖家化**：多币种混合时列名写「现价 / 折算USD」而非「现价(USD)」；禁止直接向用户暴露 `collector_fact`、`mock_seed`、`fx_rate 为 null`、`actual_sales_units` 等底层字段名，统一写「实时采集」「基线数据」「待补汇率」「真实销量」，无数据单元格统一填 `—`。
   - **层次清晰**：使用简短 `###` 小标题与无序列表区分「核心结论 / 数据对比 / 可执行建议」，必要处用 `---` 分隔，避免大段密不透风的文字墙。"""

# ---------- 6 个标准受控工具（供 GET /copilot/tools 展示） ----------
CONTROLLED_TOOLS: list[CopilotToolSpec] = [
    CopilotToolSpec(
        name="query_sku_overview",
        description="查询全盘经营总览（含高危黑榜/稳健红榜）或指定 3C SKU 的核心指标、日度差评率与商品基本信息。",
        parameters={"sku_id": "可选，指定父体 SKU 标识（如 SIM-002）；留空则返回全盘总览与红黑榜"},
    ),
    CopilotToolSpec(
        name="query_recent_alerts",
        description="查询实时商情预警雷达中的高危/中危告警、窗口差评率及关联触发证据评论。",
        parameters={"status": "可选：open/acknowledged/resolved", "sku_id": "可选 SKU ID"},
    ),
    CopilotToolSpec(
        name="query_defect_breakdown",
        description="查询全盘或指定 SKU 的 3C 缺陷归因标签分布与高危占比。",
        parameters={"sku_id": "可选 SKU ID"},
    ),
    CopilotToolSpec(
        name="query_demand_forecast",
        description="查询指定 SKU（或重点待补货 SKU）的未来 14 天销量预测区间、当前库存位置、安全库存与建议补货量。",
        parameters={"sku_id": "可选 SKU ID；指定时返回精确单品预测与库存状态"},
    ),
    CopilotToolSpec(
        name="query_competitor_intel",
        description="查询 2026 实时竞品监测价格、USD 折算价、划线原价、折扣率、Coupon/Deal 促销标签及与我方参考价的价差。",
        parameters={
            "sku_id": "可选，指定关联我方 SKU ID（如 SIM-002）",
            "only_promo": "可选布尔值，为 true 时仅返回含促销或折扣活动的竞品",
        },
    ),
    CopilotToolSpec(
        name="create_action_ticket",
        description="生成整改工单草稿（suggested_ticket_payload）交由前端人工确认后再落库，对话中严禁静默自动建单或编造不存在的 sku_id。",
        parameters={
            "sku_id": "必填，已存在于 dim_sku 的商品 ID",
            "issue_description": "必填，基于实证数据的问题描述",
            "recommended_action": "必填，可执行整改措施",
            "priority": "可选：high / medium / low（默认 high）",
            "owner_role": "可选：supply_chain / operations / customer_support / quality_assurance",
            "alert_id": "可选，同商品关联的 64 位告警 ID",
        },
    ),
]

# ---------- OpenAI Function Calling JSON Schema ----------
OPENAI_TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "query_sku_overview",
            "description": "查询全盘经营总览（含高风险黑榜 Top 5、稳健红榜）或指定 SKU 的口碑、参考价与活跃告警。",
            "parameters": {
                "type": "object",
                "properties": {
                    "sku_id": {
                        "type": "string",
                        "description": "可选，商品编号（如 SIM-002）。留空则返回全盘概览与风险排行。",
                    }
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_recent_alerts",
            "description": "查询实时商情预警雷达中的告警列表及关联触发评论摘要。",
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": ["open", "acknowledged", "resolved"],
                        "description": "可选，按处理状态筛选。",
                    },
                    "sku_id": {
                        "type": "string",
                        "description": "可选，按指定 SKU ID 筛选。",
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_defect_breakdown",
            "description": "查询全盘或指定 SKU 的非好评缺陷归因标签分布与高危条数。",
            "parameters": {
                "type": "object",
                "properties": {
                    "sku_id": {
                        "type": "string",
                        "description": "可选，指定 SKU ID。",
                    }
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_demand_forecast",
            "description": "查询指定 SKU（或全部有预测/库存记录的重点 SKU）的 14 天销量预测、可用库存、安全库存与建议补货量。",
            "parameters": {
                "type": "object",
                "properties": {
                    "sku_id": {
                        "type": "string",
                        "description": "可选，指定 SKU ID。若指定但缺预测或库存，将明确返回无数据标志。",
                    }
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_competitor_intel",
            "description": "查询最新竞品价格、USD 折算价、划线原价、折扣率、促销标签、低价威胁汇总及可核验链接。",
            "parameters": {
                "type": "object",
                "properties": {
                    "sku_id": {
                        "type": "string",
                        "description": "可选，按关联我方 SKU ID 筛选（如 SIM-002）。",
                    },
                    "only_promo": {
                        "type": "boolean",
                        "description": "可选，为 true 时仅返回有促销或折扣活动的竞品。",
                    },
                },
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_action_ticket",
            "description": "为已确认存在的 SKU 生成整改工单草稿（供前端人工点击确认后入库，不会静默写入数据库）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "sku_id": {"type": "string", "description": "必填，已存在的 SKU ID"},
                    "issue_description": {"type": "string", "description": "必填，问题描述"},
                    "recommended_action": {"type": "string", "description": "必填，整改方案"},
                    "priority": {
                        "type": "string",
                        "enum": ["low", "medium", "high"],
                        "description": "工单优先级，默认 high",
                    },
                    "owner_role": {
                        "type": "string",
                        "enum": [
                            "supply_chain",
                            "operations",
                            "customer_support",
                            "quality_assurance",
                        ],
                        "description": "责任团队角色，默认 supply_chain",
                    },
                    "alert_id": {
                        "type": "string",
                        "description": "可选，64 位关联告警 ID（须属于同一 sku_id）",
                    },
                },
                "required": ["sku_id", "issue_description", "recommended_action"],
                "additionalProperties": False,
            },
        },
    },
]


def list_controlled_tools() -> list[CopilotToolSpec]:
    return CONTROLLED_TOOLS


# ---------- 受控工具执行器与溯源卡片提取 ----------
def _append_unique_citation(citations: list[CitationCard], card: CitationCard) -> None:
    if len(citations) >= 6:
        return
    key = (card.label, card.value, card.source_table)
    for existing in citations:
        if (existing.label, existing.value, existing.source_table) == key:
            return
    citations.append(card)


def _execute_controlled_tool(
    db: Session,
    tool_name: str,
    arguments: dict[str, Any],
    citations: list[CitationCard],
    model_version: str,
) -> tuple[dict[str, Any], Optional[TicketCreateRequest]]:
    """执行单个受控工具并返回结构化 JSON 字典 + 可选工单草稿（不静默写库）。"""
    sku_id_arg = arguments.get("sku_id")
    sku_id = str(sku_id_arg).strip().upper() if isinstance(sku_id_arg, str) and sku_id_arg.strip() else None

    if tool_name == "query_sku_overview":
        if sku_id:
            detail = get_sku_detail(db, sku_id)
            if not detail:
                return {"exists": False, "sku_id": sku_id, "message": f"商品库 dim_sku 中不存在 {sku_id}"}, None
            s = detail.sku
            neg_pct = f"{s.negative_rate * 100:.1f}%" if s.negative_rate is not None else "暂无数据"
            _append_unique_citation(
                citations,
                CitationCard(
                    label=f"{s.sku_id} 近期差评率",
                    value=neg_pct,
                    source_table="dws_sku_daily_metrics",
                    detail=f"当日 {s.negative_review_count}/{s.review_count} 条，均分 {s.avg_rating if s.avg_rating is not None else '-'}",
                ),
            )
            return {
                "exists": True,
                "sku": s.model_dump(mode="json"),
                "defect_breakdown": [d.model_dump(mode="json") for d in detail.defect_breakdown[:5]],
                "competitor_count": len(detail.competitor_prices),
                "has_inventory": detail.inventory is not None,
            }, None

        overview = get_dashboard_overview(db)
        kpi = overview.kpi
        _append_unique_citation(
            citations,
            CitationCard(
                label="当前统计日全盘差评率",
                value=f"{kpi.overall_negative_rate * 100:.1f}%"
                if kpi.overall_negative_rate is not None
                else "暂无数据",
                source_table="dws_sku_daily_metrics",
                detail=f"差评 {kpi.negative_reviews_window} / 有效评论 {kpi.total_reviews_window}（{kpi.reference_date}）",
            ),
        )
        return {
            "kpi": kpi.model_dump(mode="json"),
            "black_list_top5": [x.model_dump(mode="json") for x in overview.black_list_skus[:5]],
            "red_list_top3": [x.model_dump(mode="json") for x in overview.red_list_skus[:3]],
        }, None

    if tool_name == "query_recent_alerts":
        status_arg = arguments.get("status")
        status = str(status_arg).strip().lower() if isinstance(status_arg, str) and status_arg.strip() else None
        if sku_id and not db.get(DimSku, sku_id):
            return {"exists": False, "sku_id": sku_id, "alerts": [], "message": f"SKU {sku_id} 不存在"}, None
        alerts = list_alerts(db, status=status, sku_id=sku_id, limit=10)
        if alerts:
            top = alerts[0]
            _append_unique_citation(
                citations,
                CitationCard(
                    label=f"{top.sku_id} 实时告警差评率",
                    value=f"{top.metric_value * 100:.1f}%",
                    source_table="dws_realtime_alerts",
                    detail=f"规则 {top.rule_code}，状态 {top.status_zh}，共 {len(alerts)} 条匹配告警",
                ),
            )
        return {
            "total": len(alerts),
            "alerts": [a.model_dump(mode="json") for a in alerts[:6]],
        }, None

    if tool_name == "query_defect_breakdown":
        if sku_id and not db.get(DimSku, sku_id):
            return {"exists": False, "sku_id": sku_id, "defects": [], "message": f"SKU {sku_id} 不存在"}, None
        defects = get_defect_breakdown(db, sku_id=sku_id, include_positive=False)
        if defects:
            top_d = defects[0]
            _append_unique_citation(
                citations,
                CitationCard(
                    label=f"{sku_id or '全盘'} 首要缺陷",
                    value=f"{top_d.defect_name_zh} ({top_d.ratio * 100:.1f}%)",
                    source_table="ml_review_defects",
                    detail=f"共 {top_d.review_count} 条，高危 {top_d.high_risk_count} 条",
                ),
            )
        return {
            "sku_id": sku_id,
            "total_categories": len(defects),
            "defects": [d.model_dump(mode="json") for d in defects],
        }, None

    if tool_name == "query_demand_forecast":
        if sku_id:
            detail = get_sku_forecast_detail(db, sku_id)
            if not detail:
                return {
                    "exists": False,
                    "sku_id": sku_id,
                    "message": f"商品库 dim_sku 中不存在 {sku_id}，暂无销量预测与库存数据",
                }, None
            rep = detail.replenishment
            _append_unique_citation(
                citations,
                CitationCard(
                    label=f"{rep.sku_id} 建议补货",
                    value=(
                        f"+{rep.suggested_replenishment_units} 件"
                        if rep.suggested_replenishment_units is not None
                        else ("暂无预测" if not rep.has_forecast else "暂无库存")
                    ),
                    source_table="ml_demand_forecast + biz_inventory_snapshot",
                    detail=rep.calculation_note[:90],
                ),
            )
            return {
                "exists": True,
                "replenishment": rep.model_dump(mode="json"),
                "forecast_days_count": len(detail.forecast_points),
                "forecast_points_sample": [
                    p.model_dump(mode="json") for p in detail.forecast_points[:5]
                ],
            }, None

        rep_items = list_replenishment_items(db, only_with_data=True)
        if rep_items:
            first = rep_items[0]
            _append_unique_citation(
                citations,
                CitationCard(
                    label=f"{first.sku_id} 补货核查",
                    value=(
                        f"+{first.suggested_replenishment_units} 件"
                        if first.suggested_replenishment_units is not None
                        else "暂缺预测"
                    ),
                    source_table="ml_demand_forecast + biz_inventory_snapshot",
                    detail=f"可用 {first.available_units or 0} 件 / 在途 {first.inbound_units or 0} 件",
                ),
            )
        return {
            "total_with_data": len(rep_items),
            "items": [x.model_dump(mode="json") for x in rep_items[:6]],
        }, None

    if tool_name == "query_competitor_intel":
        only_promo = bool(arguments.get("only_promo", False))
        if sku_id and not db.get(DimSku, sku_id):
            return {
                "exists": False,
                "sku_id": sku_id,
                "total": 0,
                "items": [],
                "message": f"商品库 dim_sku 中不存在 {sku_id}，暂无竞品监测数据",
            }, None
        summary = get_competitor_summary(db)
        comp_list = list_competitors(db, sku_id=sku_id, only_promo=only_promo)
        if comp_list.items:
            top_c = comp_list.items[0]
            price_str = (
                f"${top_c.converted_amount:.2f} USD"
                if top_c.converted_amount is not None
                else f"{top_c.price_amount:.2f} {top_c.original_currency}"
            )
            _append_unique_citation(
                citations,
                CitationCard(
                    label=f"{sku_id or '全盘'} 竞品监测",
                    value=f"{comp_list.total} 款 · 示例 {price_str}",
                    source_table="ods_competitor_prices",
                    detail=f"低价威胁 {summary.below_our_price_count} 款，含促销 {summary.promo_competitor_count} 款",
                ),
            )
        return {
            "summary": summary.model_dump(mode="json"),
            "filter": {"sku_id": sku_id, "only_promo": only_promo},
            "total": comp_list.total,
            "items": [it.model_dump(mode="json") for it in comp_list.items[:10]],
        }, None

    if tool_name == "create_action_ticket":
        # 安全红线：对话内仅生成草稿，校验 SKU 与 alert_id 真实性，绝不静默落库
        if not sku_id:
            return {"status": "rejected", "reason": "缺少必填字段 sku_id"}, None
        sku = db.get(DimSku, sku_id)
        if not sku:
            return {
                "status": "rejected",
                "reason": f"SKU {sku_id} 不存在于 dim_sku，严禁编造不存在的商品编号。",
            }, None

        # 兼容部分大模型偶发输出的常见别名参数名，防止因字段名偏差导致草稿被拒
        issue_desc = str(
            arguments.get("issue_description")
            or arguments.get("description")
            or arguments.get("issue")
            or arguments.get("title")
            or ""
        ).strip()
        rec_action = str(
            arguments.get("recommended_action")
            or arguments.get("action")
            or arguments.get("suggestion")
            or arguments.get("plan")
            or arguments.get("solution")
            or ""
        ).strip()
        if len(issue_desc) < 2 or len(rec_action) < 2:
            return {
                "status": "rejected",
                "reason": "issue_description 与 recommended_action 不能为空",
            }, None

        priority = str(arguments.get("priority") or "high").strip().lower()
        if priority not in VALID_PRIORITIES:
            priority = "high"

        owner_role = str(arguments.get("owner_role") or "supply_chain").strip().lower()
        if owner_role not in VALID_OWNER_ROLES:
            owner_role = "supply_chain"

        alert_id_raw = arguments.get("alert_id")
        valid_alert_id: Optional[str] = None
        if isinstance(alert_id_raw, str) and len(alert_id_raw.strip()) == 64:
            cand = alert_id_raw.strip()
            alert_obj = db.get(DwsRealtimeAlert, cand)
            if alert_obj and alert_obj.sku_id == sku_id:
                valid_alert_id = cand

        draft = TicketCreateRequest(
            sku_id=sku_id,
            alert_id=valid_alert_id,
            issue_description=issue_desc[:1024],
            recommended_action=rec_action,
            priority=priority,  # type: ignore[arg-type]
            owner_role=owner_role,
            agent_suggestion=rec_action,
            agent_model_version=(model_version or "llm-tool-copilot-v2")[:64],
            data_source="agent_action",
        )
        return {
            "status": "draft_created",
            "requires_human_confirmation": True,
            "message": "已生成整改工单草稿（未自动落库），请引导用户在前端点击「一键派发整改工单」确认落库。",
            "draft": draft.model_dump(mode="json"),
        }, draft

    return {"error": f"未知工具: {tool_name}"}, None


# ---------- 一键告警根因诊断（集成第 6 个竞品工具） ----------
def diagnose_alert(db: Session, alert_id: str) -> AlertDiagnosisResponse:
    """
    FDE 受控工具链一键根因诊断：
    严格串联 query_recent_alerts -> query_defect_breakdown -> query_sku_overview
    -> query_demand_forecast -> query_competitor_intel，
    确保输出中的每一个数字 100% 忠于数据库查询结果。
    """
    detail = get_alert_detail(db, alert_id)
    if not detail:
        raise HTTPException(status_code=404, detail=f"告警 {alert_id} 不存在")

    alert = detail.alert
    sku_detail = get_sku_detail(db, alert.sku_id)
    defects = get_defect_breakdown(db, sku_id=alert.sku_id, include_positive=False)
    forecast_detail = get_sku_forecast_detail(db, alert.sku_id)
    comp_intel = list_competitors(db, sku_id=alert.sku_id)

    tools_invoked = [
        "query_recent_alerts",
        "query_defect_breakdown",
        "query_sku_overview",
        "query_demand_forecast",
        "query_competitor_intel",
    ]

    top_defect = defects[0] if defects else None
    top_defect_name = top_defect.defect_name_zh if top_defect else (alert.top_defect_name_zh or "待模型归因")
    top_defect_ratio = f"{top_defect.ratio * 100:.1f}%" if top_defect else "暂无占比"

    trigger_reviews = [r for r in detail.evidence_reviews if r.evidence_role == "trigger"]
    sample_quotes = [r.review_text for r in trigger_reviews[:3]]

    citations: list[CitationCard] = [
        CitationCard(
            label="窗口触发差评率",
            value=f"{alert.metric_value * 100:.1f}%",
            source_table="dws_realtime_alerts",
            detail=f"窗口内 {alert.negative_review_count or 0}/{alert.review_count or 0} 条差评（阈值 {alert.threshold_value * 100:.0f}%）",
        ),
        CitationCard(
            label="主因缺陷归因",
            value=f"{top_defect_name} ({top_defect_ratio})",
            source_table="ml_review_defects",
            detail=f"高危缺陷记录 {top_defect.high_risk_count if top_defect else 0} 条",
        ),
    ]

    inv_text = "暂无该 SKU 库存快照，请运营核对当前 FBA 可售库存。"
    if forecast_detail and forecast_detail.replenishment.has_inventory:
        rep = forecast_detail.replenishment
        citations.append(
            CitationCard(
                label="当前可用库存 / 安全库存",
                value=f"{rep.available_units} 件 / {rep.safety_stock_units or 0} 件",
                source_table="biz_inventory_snapshot",
                detail=f"在途 {rep.inbound_units or 0} 件，库存位置 {rep.inventory_position} 件",
            )
        )
        if rep.suggested_replenishment_units is not None:
            inv_text = (
                f"当前可用库存 {rep.available_units} 件（预留 {rep.reserved_units} 件，在途 {rep.inbound_units} 件），"
                f"预计可售 {rep.days_of_supply} 天；建议补货量 **{rep.suggested_replenishment_units} 件**。"
            )
        else:
            inv_text = (
                f"当前可用库存 {rep.available_units} 件（安全库存 {rep.safety_stock_units} 件，在库 {rep.on_hand_units} 件，"
                f"交期 {rep.lead_time_days} 天），暂缺 14 天销量预测曲线；建议先冻结待发批次质检，避免带病入仓扩大退货。"
            )

    comp_plan_line = ""
    if comp_intel.items:
        latest_comp = comp_intel.items[0]
        comp_val = (
            f"${latest_comp.converted_amount:.2f} USD"
            if latest_comp.converted_amount is not None
            else f"{latest_comp.price_amount:.2f} {latest_comp.original_currency}"
        )
        promo_suffix = f"（{latest_comp.promo_tag}）" if latest_comp.promo_tag else ""
        citations.append(
            CitationCard(
                label="竞品最新监测价",
                value=comp_val,
                source_table="ods_competitor_prices",
                detail=f"{latest_comp.competitor_name} ({latest_comp.source_site}){promo_suffix}",
            )
        )
        below_count = sum(1 for c in comp_intel.items if c.is_below_our_price)
        promo_count = sum(
            1 for c in comp_intel.items if c.promo_tag or (c.discount_rate or 0) > 0
        )
        comp_plan_line = (
            f"\n- **竞品商情联动（来自 `ods_competitor_prices`）**：当前同品类监测到 **{comp_intel.total}** 款竞品，"
            f"其中 **{below_count}** 款低于我方参考价，**{promo_count}** 款正在促销（如 `{latest_comp.competitor_name}` 现价 **{comp_val}**{promo_suffix}）；"
            "建议口碑止损期间避免盲目降价，待包装/质量整改稳定后再评估 Coupon 对冲。"
        )
    elif sku_detail and sku_detail.competitor_prices:
        latest_comp = sku_detail.competitor_prices[0]
        comp_val = (
            f"${latest_comp.converted_amount:.2f} USD"
            if latest_comp.converted_amount is not None
            else f"{latest_comp.price_amount:.2f} {latest_comp.original_currency}"
        )
        citations.append(
            CitationCard(
                label="竞品最新监测价",
                value=comp_val,
                source_table="ods_competitor_prices",
                detail=f"{latest_comp.competitor_name} ({latest_comp.source_site})",
            )
        )

    evidence_md = "\n".join(f'  - "{q}"' for q in sample_quotes) if sample_quotes else "  - （暂无关联触发评论原文）"

    root_cause_report = (
        f"### 1. 根因定性报告（{alert.sku_id} · {alert.sku_title}）\n"
        f"- **告警触发事实**：在统计窗口内共监测到 **{alert.review_count or 0}** 条有效评论，其中 1–2 星差评 **{alert.negative_review_count or 0}** 条，"
        f"窗口差评率飙升至 **{alert.metric_value * 100:.1f}%**（远超规则 `{alert.rule_code}` 阈值 **{alert.threshold_value * 100:.0f}%**）。\n"
        f"- **核心缺陷聚类**：受控缺陷归因表指向主因 **{top_defect_name}**（占非好评归因 **{top_defect_ratio}**）。\n"
        f"- **触发证据摘录（来自 `rel_alert_reviews` + `ods_reviews`）**：\n{evidence_md}"
    )

    issue_en = (
        "damaged packaging upon arrival"
        if (top_defect and top_defect.defect_label == "packaging_damage")
        else "the product issue you experienced"
    )
    apology_email_en = (
        f"Subject: Sincere Apologies & Immediate Resolution for Your {alert.sku_title} Order\n\n"
        f"Dear Valued Customer,\n\n"
        f"Thank you for bringing {issue_en} to our attention. We sincerely apologize for the disappointing "
        f"experience—this is far below the quality standard we hold ourselves to.\n\n"
        f"We have already flagged this fulfillment batch with our logistics and quality assurance team for immediate "
        f"inspection and reinforced protective packaging. To make this right for you right away, please reply with "
        f"your order ID so we can arrange either a priority replacement shipment or a full hassle-free refund—no return needed.\n\n"
        f"Warm regards,\nCustomer Care Team"
    )

    restock_and_loss_stop_plan = (
        f"### 3. 量化止损与补货建议\n"
        f"- **库存与补货状态**：{inv_text}{comp_plan_line}\n"
        f"- **短期止损动作（24 小时内）**：立即暂停受影响批次的广告放量，对 FBA 在库同批次抽检外箱抗压与缓冲内衬，并主动联系差评买家发送上方安抚方案。\n"
        f"- **中长期供应链整改（7 天内）**：升级双层瓦楞外箱与防震气泡袋，要求工厂出货前执行跌落测试留档。"
    )

    recommended_action = (
        f"针对【{top_defect_name}】在 24 小时内抽检同批次 FBA 外箱与内衬、暂停高风险广告组，并对受影响买家执行主动安抚与换新。"
    )
    suggested_ticket = TicketCreateRequest(
        sku_id=alert.sku_id,
        alert_id=alert.alert_id,
        issue_description=(
            f"[{alert.rule_code}] 窗口差评率 {alert.metric_value * 100:.1f}%（{alert.negative_review_count or 0}/{alert.review_count or 0}），"
            f"主因聚焦 {top_defect_name}"
        ),
        recommended_action=recommended_action,
        priority="high" if alert.severity == "high" else "medium",
        owner_role="supply_chain"
        if (top_defect and top_defect.defect_label in ("packaging_damage", "quality_material", "heating_safety", "battery_power"))
        else "operations",
        agent_suggestion=f"基于 {alert.negative_review_count or 0} 条触发差评证据与库存/竞品状态生成：优先核查同批次质量/包装并执行止损。",
        agent_model_version="fde-copilot-tool-v2.0",
        data_source="agent_action",
    )

    return AlertDiagnosisResponse(
        mode="rule_tool_grounded",
        alert_id=alert.alert_id,
        sku_id=alert.sku_id,
        sku_title=alert.sku_title,
        tools_invoked=tools_invoked,
        citations=citations,
        root_cause_report=root_cause_report,
        apology_email_en=apology_email_en,
        restock_and_loss_stop_plan=restock_and_loss_stop_plan,
        suggested_ticket_payload=suggested_ticket,
    )


# ---------- OpenAI 兼容多轮 Tool Calling 主流程（最多 3 轮） ----------
async def _run_llm_tool_chat(
    db: Session,
    payload: CopilotChatRequest,
    llm_client: OpenAICompatibleLlmClient,
    http_client: Optional[httpx.AsyncClient] = None,
) -> CopilotChatResponse:
    context_hints: list[str] = []
    if payload.sku_id:
        context_hints.append(f"当前聚焦 SKU: {payload.sku_id.strip().upper()}")
    if payload.alert_id:
        context_hints.append(f"当前关联告警 ID: {payload.alert_id.strip()}")

    user_content = payload.message.strip()
    if context_hints:
        user_content = f"【页面上下文：{'；'.join(context_hints)}】\n{user_content}"

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]

    tools_invoked: list[str] = []
    citations: list[CitationCard] = []
    suggested_ticket: Optional[TicketCreateRequest] = None

    for round_idx in range(MAX_TOOL_ROUNDS):
        assistant_msg = await llm_client.chat_completions(
            messages=messages,
            tools=OPENAI_TOOL_DEFINITIONS,
            tool_choice="auto",
            http_client=http_client,
        )

        raw_tool_calls = assistant_msg.get("tool_calls") or []
        if not raw_tool_calls:
            content = str(assistant_msg.get("content") or "").strip()
            if _contains_dsml_markup(content):
                logger.warning("检测到 LLM 返回包含未解析 DSML 标签，触发清洗重试或降级")
                cleaned = _strip_dsml_markup(content)
                if len(cleaned) >= 40:
                    return CopilotChatResponse(
                        mode="llm_tool_grounded",
                        reply_markdown=cleaned,
                        tools_invoked=tools_invoked,
                        citations=citations,
                        suggested_ticket_payload=suggested_ticket,
                    )
                raise LlmClientError("LLM 返回了未解析的 DSML 工具调用文本，已拦截并降级")
            if not content:
                raise LlmClientError("LLM 返回空文本响应")
            return CopilotChatResponse(
                mode="llm_tool_grounded",
                reply_markdown=content,
                tools_invoked=tools_invoked,
                citations=citations,
                suggested_ticket_payload=suggested_ticket,
            )

        # 将助手的 tool_calls 消息原样追加回上下文
        messages.append(
            {
                "role": "assistant",
                "content": assistant_msg.get("content"),
                "tool_calls": raw_tool_calls,
            }
        )

        for call in raw_tool_calls:
            call_id = str(call.get("id") or f"call_{round_idx}")
            fn_obj = call.get("function") or {}
            fn_name = str(fn_obj.get("name") or "").strip()
            raw_args = fn_obj.get("arguments")
            parsed_args: dict[str, Any] = {}
            if isinstance(raw_args, dict):
                parsed_args = raw_args
            elif isinstance(raw_args, str) and raw_args.strip():
                try:
                    loaded = json.loads(raw_args)
                    if isinstance(loaded, dict):
                        parsed_args = loaded
                except json.JSONDecodeError:
                    parsed_args = {}

            if fn_name and fn_name not in tools_invoked:
                tools_invoked.append(fn_name)

            tool_result, draft_ticket = _execute_controlled_tool(
                db=db,
                tool_name=fn_name,
                arguments=parsed_args,
                citations=citations,
                model_version=llm_client.model,
            )
            if draft_ticket is not None:
                suggested_ticket = draft_ticket

            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "name": fn_name,
                    "content": json.dumps(tool_result, ensure_ascii=False),
                }
            )

    # 达到工具调用轮数上限后，明确禁止继续输出任何工具调用/DSML 标签，要求做最终中文 Markdown 汇总
    summary_messages = [
        *messages,
        {
            "role": "system",
            "content": (
                "已达到工具调用上限，请停止调用任何工具。"
                "严禁输出任何 XML、DSML、`<｜DSML｜...>` 或函数调用标记。"
                "请仅基于上述已获取的工具返回结果，用精炼的中文 Markdown 直接输出最终分析与建议。"
            ),
        },
    ]
    final_msg = await llm_client.chat_completions(
        messages=summary_messages,
        tools=OPENAI_TOOL_DEFINITIONS,
        tool_choice="none",
        http_client=http_client,
    )
    final_content = str(final_msg.get("content") or "").strip()
    if _contains_dsml_markup(final_content):
        logger.warning("最终汇总阶段检测到 DeepSeek DSML 标签泄露，执行剥离拦截")
        cleaned = _strip_dsml_markup(final_content)
        if len(cleaned) < 40:
            raise LlmClientError("LLM 最终汇总包含未解析 DSML 标签且正文过短，已拦截并降级")
        final_content = cleaned
    if not final_content:
        raise LlmClientError("LLM 最终汇总返回空文本")

    return CopilotChatResponse(
        mode="llm_tool_grounded",
        reply_markdown=final_content,
        tools_invoked=tools_invoked,
        citations=citations,
        suggested_ticket_payload=suggested_ticket,
    )


# ---------- 规则受控工具引擎（零幻觉降级兜底） ----------
def _extract_target_sku(payload: CopilotChatRequest) -> Optional[str]:
    if payload.sku_id and payload.sku_id.strip():
        return payload.sku_id.strip().upper()
    msg_upper = payload.message.upper()
    match = re.search(r"\b(SIM-\d+|SKU-[A-Z0-9-]+)\b", msg_upper)
    if match:
        return match.group(1)
    return None


def _run_rule_tool_chat(db: Session, payload: CopilotChatRequest) -> CopilotChatResponse:
    """
    受控工具确定性规则引擎（未配置 LLM Key / 额度耗尽 / 超时时平滑降级）：
    严格遵守零幻觉原则，所有数字 100% 来自数据库真实查询结果。
    """
    msg = payload.message.strip()
    msg_lower = msg.lower()
    target_sku = _extract_target_sku(payload)

    tools_invoked: list[str] = []
    citations: list[CitationCard] = []
    suggested_ticket: Optional[TicketCreateRequest] = None

    # 场景 A：携带 alert_id，直接走告警根因诊断
    if payload.alert_id:
        diag = diagnose_alert(db, payload.alert_id)
        reply = (
            f"{diag.root_cause_report}\n\n"
            f"### 2. 英文高共情安抚邮件模板\n```text\n{diag.apology_email_en}\n```\n\n"
            f"{diag.restock_and_loss_stop_plan}"
        )
        return CopilotChatResponse(
            mode=diag.mode,
            reply_markdown=reply,
            tools_invoked=diag.tools_invoked,
            citations=diag.citations,
            suggested_ticket_payload=diag.suggested_ticket_payload,
        )

    # 优先校验指定 SKU 是否存在于 dim_sku，防止对不存在 SKU 产生任何幻觉数据
    if target_sku and not db.get(DimSku, target_sku):
        tools_invoked.append("query_sku_overview")
        return CopilotChatResponse(
            mode="rule_tool_grounded",
            reply_markdown=(
                f"未在商品库 `dim_sku` 中找到 **{target_sku}**，**暂无数据**。"
                "请核对商品编号（当前库内有效示例：`SIM-001`、`SIM-002`、`SIM-003`、`SIM-004`、`SIM-005`）。"
            ),
            tools_invoked=tools_invoked,
            citations=[],
        )

    ask_forecast = any(
        k in msg_lower
        for k in ("补货", "断货", "库存", "安全库存", "预测", "可售天数", "stock", "restock", "forecast")
    )
    ask_competitor = any(
        k in msg_lower
        for k in ("竞品", "促销", "折扣", "划线价", "低价", "比价", "降价", "coupon", "deal", "competitor", "promo", "price")
    )
    ask_reviews_or_defects = any(
        k in msg_lower
        for k in ("差评", "缺陷", "归因", "退货", "破损", "发热", "评分", "口碑", "defect", "rating")
    )
    ask_alerts = any(k in msg_lower for k in ("告警", "预警", "雷达", "alert"))
    ask_top_ranking = any(
        k in msg_lower
        for k in ("top", "前三", "前 3", "最高", "黑榜", "红榜", "排行", "全盘", "总览")
    )

    # 场景 B：询问补货 / 断货 / 库存 / 预测
    if ask_forecast:
        tools_invoked.append("query_demand_forecast")
        if target_sku:
            detail = get_sku_forecast_detail(db, target_sku)
            assert detail is not None
            rep = detail.replenishment
            citations.append(
                CitationCard(
                    label=f"{rep.sku_id} 补货与库存",
                    value=(
                        f"+{rep.suggested_replenishment_units} 件"
                        if rep.suggested_replenishment_units is not None
                        else ("暂无预测" if not rep.has_forecast else "暂无库存")
                    ),
                    source_table="ml_demand_forecast + biz_inventory_snapshot",
                    detail=rep.calculation_note[:90],
                )
            )
            lines = [f"### {rep.sku_id}（{rep.title}）销量预测与库存补货核查"]
            if not rep.has_inventory and not rep.has_forecast:
                lines.append(
                    f"- **核查结论**：该 SKU 当前**暂无销量预测数据，也暂无库存快照**（`has_forecast=false, has_inventory=false`），无法估算建议补货量。"
                )
            else:
                if rep.has_inventory:
                    lines.append(
                        f"- **当前库存**：在库 **{rep.on_hand_units}** 件，预留 **{rep.reserved_units}** 件，可用 **{rep.available_units}** 件，"
                        f"在途 **{rep.inbound_units or 0}** 件"
                        + (f"（预计到仓 `{rep.inbound_eta_date}`）" if rep.inbound_eta_date else "")
                        + f"，安全库存 **{rep.safety_stock_units or 0}** 件。"
                    )
                else:
                    lines.append("- **当前库存**：暂无库存快照。")
                if rep.has_forecast:
                    lines.append(
                        f"- **未来预测**：未来 7 天预测 **{rep.forecast_7d_sum:.1f}**，未来 14 天预测 **{rep.forecast_14d_sum:.1f}**（口径 `{rep.target_type}`）。"
                    )
                else:
                    lines.append("- **未来预测**：暂无 14 天销量预测曲线。")
                if rep.suggested_replenishment_units is not None:
                    lines.append(
                        f"- **补货建议**：保护期（{rep.protection_days} 天）预测需求 **{rep.protection_demand:.1f}**，目标库存 **{rep.target_stock_units:.1f}**，"
                        f"**建议补货 {rep.suggested_replenishment_units} 件**（预计可售 **{rep.days_of_supply}** 天）。"
                    )
                else:
                    lines.append(f"- **说明**：{rep.calculation_note}")

            if (rep.suggested_replenishment_units or 0) > 0:
                suggested_ticket = TicketCreateRequest(
                    sku_id=rep.sku_id,
                    issue_description=f"{rep.sku_id} 可用库存 {rep.available_units} 件，预计可售仅 {rep.days_of_supply} 天，存在断货风险",
                    recommended_action=f"向供应链发起 {rep.suggested_replenishment_units} 件补货单，并跟进在途 {rep.inbound_units or 0} 件。",
                    priority="high",
                    owner_role="supply_chain",
                    agent_suggestion=rep.calculation_note,
                    agent_model_version="fde-copilot-tool-v2.0",
                    data_source="agent_action",
                )
            return CopilotChatResponse(
                mode="rule_tool_grounded",
                reply_markdown="\n".join(lines),
                tools_invoked=tools_invoked,
                citations=citations,
                suggested_ticket_payload=suggested_ticket,
            )

        rep_items = list_replenishment_items(db, only_with_data=True)
        top_items = rep_items[:3]
        lines = ["### 销量预测与库存补货核查结果（来自受控工具 `query_demand_forecast`）"]
        if not top_items:
            lines.append("- 当前暂无已录入预测或库存快照的 SKU 数据。")
        for item in top_items:
            citations.append(
                CitationCard(
                    label=f"{item.sku_id} 建议补货",
                    value=(
                        f"+{item.suggested_replenishment_units} 件"
                        if item.suggested_replenishment_units is not None
                        else "暂缺预测"
                    ),
                    source_table="ml_demand_forecast + biz_inventory_snapshot",
                    detail=f"可用 {item.available_units or 0} 件 / 在途 {item.inbound_units or 0} 件 / 安全库存 {item.safety_stock_units or 0} 件",
                )
            )
            lines.append(
                f"- **{item.sku_id}（{item.title}）**：当前可用库存 **{item.available_units}** 件，在途 **{item.inbound_units}** 件"
                + (f"（预计到仓 {item.inbound_eta_date}）" if item.inbound_eta_date else "")
                + (
                    f"，未来 14 天预测需求 **{item.forecast_14d_sum:.0f}** 件，保护期（{item.protection_days} 天）预测需求 **{item.protection_demand:.0f}** 件，"
                    f"目标库存 **{item.target_stock_units:.0f}** 件，**建议立即补货 {item.suggested_replenishment_units} 件**（预计可售仅 {item.days_of_supply} 天）。"
                    if item.suggested_replenishment_units is not None
                    else f"。{item.calculation_note}"
                )
            )
        if top_items and (top_items[0].suggested_replenishment_units or 0) > 0:
            first = top_items[0]
            suggested_ticket = TicketCreateRequest(
                sku_id=first.sku_id,
                issue_description=f"{first.sku_id} 可用库存 {first.available_units} 件，预计可售仅 {first.days_of_supply} 天，存在断货高危风险",
                recommended_action=f"立即向供应链发起 {first.suggested_replenishment_units} 件补货单，并加急跟进在途 {first.inbound_units} 件（ETA {first.inbound_eta_date}）。",
                priority="high",
                owner_role="supply_chain",
                agent_suggestion=first.calculation_note,
                agent_model_version="fde-copilot-tool-v2.0",
                data_source="agent_action",
            )
        return CopilotChatResponse(
            mode="rule_tool_grounded",
            reply_markdown="\n".join(lines),
            tools_invoked=tools_invoked,
            citations=citations,
            suggested_ticket_payload=suggested_ticket,
        )

    # 场景 C：竞品价格与促销对比（支持单品或全盘）
    if ask_competitor and not (target_sku and ask_reviews_or_defects):
        tools_invoked.append("query_competitor_intel")
        only_promo = any(k in msg_lower for k in ("促销", "折扣", "coupon", "deal", "promo"))
        summary = get_competitor_summary(db)
        comp_list = list_competitors(db, sku_id=target_sku, only_promo=only_promo)

        citations.append(
            CitationCard(
                label="竞品监控总数",
                value=f"{summary.monitored_competitor_count} 款",
                source_table="ods_competitor_prices",
                detail=f"实时采集 {summary.live_fact_count} 款 / 演示种子 {summary.mock_seed_count} 款",
            )
        )
        citations.append(
            CitationCard(
                label="低价威胁 / 促销活动",
                value=f"{summary.below_our_price_count} / {summary.promo_competitor_count} 款",
                source_table="ods_competitor_prices",
                detail=f"覆盖 {summary.covered_sku_count} 个重点 SKU",
            )
        )

        scope_title = f"{target_sku} 关联" if target_sku else "全盘"
        promo_label = "（仅促销/折扣）" if only_promo else ""
        lines = [f"### {scope_title} 2026 竞品价格与促销核查{promo_label}"]
        if not comp_list.items:
            lines.append(f"- 当前筛选条件下（`sku_id={target_sku or '全部'}`, `only_promo={only_promo}`）暂无竞品监测记录。")
        else:
            lines.append(
                f"- **汇总指标**：当前共监测 **{comp_list.total}** 款匹配竞品（全盘低价威胁 **{summary.below_our_price_count}** 款，含促销活动 **{summary.promo_competitor_count}** 款）。"
            )
            for it in comp_list.items[:6]:
                usd_str = (
                    f"${it.converted_amount:.2f} USD"
                    if it.converted_amount is not None
                    else f"{it.price_amount:.2f} {it.original_currency}"
                )
                diff_str = (
                    f"，较我方参考价（${it.our_reference_price:.2f}）{'低' if it.price_diff_usd < 0 else '高'} **${abs(it.price_diff_usd):.2f}**"
                    if (it.price_diff_usd is not None and it.our_reference_price is not None)
                    else ""
                )
                disc_str = (
                    f"，划线原价 {it.list_price_amount:.2f}（-{it.discount_rate * 100:.0f}%）"
                    if (it.list_price_amount is not None and it.discount_rate is not None)
                    else ""
                )
                promo_str = f"，促销标 `{it.promo_tag}`" if it.promo_tag else ""
                lines.append(
                    f"- **{it.sku_id} · {it.competitor_name}**（`{it.source_site}` / `{it.data_source}`）："
                    f"现价 **{usd_str}**{disc_str}{promo_str}{diff_str}。"
                )

        return CopilotChatResponse(
            mode="rule_tool_grounded",
            reply_markdown="\n".join(lines),
            tools_invoked=tools_invoked,
            citations=citations,
        )

    # 场景 D：指定了具体 SKU（支持口碑 + 缺陷 + 告警 + 竞品联合体检）
    if target_sku:
        tools_invoked.extend(["query_sku_overview", "query_defect_breakdown", "query_recent_alerts"])
        detail = get_sku_detail(db, target_sku)
        assert detail is not None
        s = detail.sku
        top_def = detail.defect_breakdown[0] if detail.defect_breakdown else None
        neg_pct = f"{s.negative_rate * 100:.1f}%" if s.negative_rate is not None else "无数据（分母为 0）"
        citations.append(
            CitationCard(
                label=f"{s.sku_id} 近期差评率",
                value=neg_pct,
                source_table="dws_sku_daily_metrics",
                detail=f"当日 {s.negative_review_count}/{s.review_count} 条，均分 {s.avg_rating if s.avg_rating is not None else '-'}",
            )
        )
        if top_def:
            citations.append(
                CitationCard(
                    label="首要缺陷类型",
                    value=f"{top_def.defect_name_zh} ({top_def.ratio * 100:.1f}%)",
                    source_table="ml_review_defects",
                    detail=f"共 {top_def.review_count} 条非好评记录",
                )
            )

        comp_section = ""
        comp_list = list_competitors(db, sku_id=target_sku)
        if ask_competitor or comp_list.items:
            tools_invoked.append("query_competitor_intel")
            if comp_list.items:
                top_c = comp_list.items[0]
                usd_str = (
                    f"${top_c.converted_amount:.2f} USD"
                    if top_c.converted_amount is not None
                    else f"{top_c.price_amount:.2f} {top_c.original_currency}"
                )
                below_cnt = sum(1 for c in comp_list.items if c.is_below_our_price)
                promo_cnt = sum(
                    1 for c in comp_list.items if c.promo_tag or (c.discount_rate or 0) > 0
                )
                citations.append(
                    CitationCard(
                        label=f"{s.sku_id} 竞品监测",
                        value=f"{comp_list.total} 款（{below_cnt} 低价）",
                        source_table="ods_competitor_prices",
                        detail=f"示例 {top_c.competitor_name}: {usd_str}",
                    )
                )
                comp_section = (
                    f"\n- **竞品价格与促销**：关联 **{comp_list.total}** 款竞品（**{below_cnt}** 款低于我方参考价，**{promo_cnt}** 款含促销）；"
                    f"最新监测 `{top_c.competitor_name}` 现价 **{usd_str}**"
                    + (f"（{top_c.promo_tag}）" if top_c.promo_tag else "")
                )
            else:
                comp_section = "\n- **竞品价格与促销**：暂无该 SKU 的竞品监测快照。"

        reply = (
            f"### {s.sku_id} · {s.title} 经营体检结论\n"
            f"- **类目与售价**：{s.category_zh} | 参考价 `{s.reference_price or '-'} {s.currency or ''}`\n"
            f"- **口碑表现**：最新统计日（{s.latest_metric_date or '暂无'}）评论 **{s.review_count}** 条，差评 **{s.negative_review_count}** 条，差评率 **{neg_pct}**，均分 **{s.avg_rating if s.avg_rating is not None else '-'}**\n"
            f"- **首要缺陷**：{top_def.defect_name_zh if top_def else '暂无非好评缺陷聚类'}\n"
            f"- **在途告警数**：当前活跃告警 **{s.active_alert_count}** 条{comp_section}"
        )
        # 若用户明确要求生成/派发工单，兜底规则引擎同样生成待确认工单草稿
        if any(k in msg_lower for k in ("工单", "派发", "建单", "草拟", "ticket")):
            sku_alerts = list_alerts(db, sku_id=target_sku, limit=1)
            linked_alert_id = sku_alerts[0].alert_id if sku_alerts else None
            defect_text = top_def.defect_name_zh if top_def else "综合口碑/经营风险"
            suggested_ticket = TicketCreateRequest(
                sku_id=s.sku_id,
                alert_id=linked_alert_id,
                issue_description=f"{s.sku_id}（{s.title}）差评率 {neg_pct}，首要缺陷聚焦：{defect_text}",
                recommended_action=f"围绕【{defect_text}】在 24 小时内安排抽检、复核详情页表述并跟进买家安抚与库存止损。",
                priority="high" if ((s.negative_rate or 0) >= 0.4 or s.active_alert_count > 0) else "medium",
                owner_role="supply_chain"
                if (top_def and top_def.defect_label in ("packaging_damage", "quality_material", "heating_safety", "battery_power"))
                else "operations",
                agent_suggestion=f"由规则兜底引擎基于 {s.sku_id} 实时差评与缺陷数据生成，待人工确认后落库。",
                agent_model_version="fde-copilot-tool-v2.0",
                data_source="agent_action",
            )
        return CopilotChatResponse(
            mode="rule_tool_grounded",
            reply_markdown=reply,
            tools_invoked=tools_invoked,
            citations=citations,
            suggested_ticket_payload=suggested_ticket,
        )

    # 场景 E：明确询问实时告警列表
    if ask_alerts and not ask_top_ranking:
        tools_invoked.append("query_recent_alerts")
        alerts = list_alerts(db, limit=10)
        lines = ["### 实时商情预警雷达核查结果"]
        if not alerts:
            lines.append("- 当前无活跃商情告警，全盘商情平稳。")
        else:
            citations.append(
                CitationCard(
                    label="实时告警总数",
                    value=f"{len(alerts)} 条",
                    source_table="dws_realtime_alerts",
                    detail=f"高危 {sum(1 for a in alerts if a.severity == 'high')} 条",
                )
            )
            for a in alerts[:5]:
                lines.append(
                    f"- **{a.sku_id}（{a.sku_title}）**｜`{a.severity_zh}`｜状态：**{a.status_zh}**｜"
                    f"窗口差评率 **{a.metric_value * 100:.1f}%**（阈值 {a.threshold_value * 100:.0f}%，{a.negative_review_count or 0}/{a.review_count or 0} 条）｜"
                    f"主因：**{a.top_defect_name_zh or '待归因'}**"
                )
        return CopilotChatResponse(
            mode="rule_tool_grounded",
            reply_markdown="\n".join(lines),
            tools_invoked=tools_invoked,
            citations=citations,
        )

    # 场景 F：全盘缺陷归因分布
    if ask_reviews_or_defects and any(k in msg_lower for k in ("分布", "占比", "类型", "defect")) and not any(k in msg_lower for k in ("top", "前三", "前 3", "黑榜", "红榜", "排行")):
        tools_invoked.append("query_defect_breakdown")
        defects = get_defect_breakdown(db, include_positive=False)
        lines = ["### 全盘 3C 非好评缺陷归因分布"]
        if not defects:
            lines.append("- 暂无非好评缺陷归因记录。")
        else:
            top_d = defects[0]
            citations.append(
                CitationCard(
                    label="全盘第一大缺陷",
                    value=f"{top_d.defect_name_zh} ({top_d.ratio * 100:.1f}%)",
                    source_table="ml_review_defects",
                    detail=f"共 {top_d.review_count} 条，高危 {top_d.high_risk_count} 条",
                )
            )
            for d in defects[:6]:
                lines.append(
                    f"- **{d.defect_name_zh}**（`{d.defect_label}`）：共 **{d.review_count}** 条，占比 **{d.ratio * 100:.1f}%**，其中高危 **{d.high_risk_count}** 条。"
                )
        return CopilotChatResponse(
            mode="rule_tool_grounded",
            reply_markdown="\n".join(lines),
            tools_invoked=tools_invoked,
            citations=citations,
        )

    # 场景 G：默认管理层全景问答（如“退货风险最高的 3 款产品及主要差评原因是什么？”）
    tools_invoked.extend(
        ["query_sku_overview", "query_defect_breakdown", "query_recent_alerts", "query_competitor_intel"]
    )
    overview = get_dashboard_overview(db)
    comp_summary = get_competitor_summary(db)
    top3 = overview.black_list_skus[:3]
    alerts = list_alerts(db, limit=5)

    citations.append(
        CitationCard(
            label="当前统计日全盘差评率",
            value=f"{overview.kpi.overall_negative_rate * 100:.1f}%"
            if overview.kpi.overall_negative_rate is not None
            else "无数据",
            source_table="dws_sku_daily_metrics",
            detail=f"差评 {overview.kpi.negative_reviews_window} / 总评论 {overview.kpi.total_reviews_window}（{overview.kpi.reference_date}）",
        )
    )
    if overview.kpi.recoverable_return_loss_usd is not None:
        citations.append(
            CitationCard(
                label="预计可挽回退货损失",
                value=f"${overview.kpi.recoverable_return_loss_usd:,.2f} USD",
                source_table="KPI 情景假设模型",
                detail=f"预计 ROI {overview.kpi.estimated_roi:.2f}x",
            )
        )
    citations.append(
        CitationCard(
            label="竞品低价威胁 / 促销",
            value=f"{comp_summary.below_our_price_count} / {comp_summary.promo_competitor_count} 款",
            source_table="ods_competitor_prices",
            detail=f"共监测 {comp_summary.monitored_competitor_count} 款（{comp_summary.live_fact_count} 实时）",
        )
    )

    lines = [
        f"### 跨境 3C 退货高风险 Top 3 产品与主因汇总（基准日：{overview.kpi.reference_date}）"
    ]
    for idx, item in enumerate(top3, start=1):
        nr = f"{item.negative_rate * 100:.1f}%" if item.negative_rate is not None else "无数据"
        lines.append(
            f"{idx}. **{item.sku_id}（{item.title} / {item.category_zh}）**：当日差评 **{item.negative_review_count}/{item.review_count}** 条（差评率 **{nr}**，均分 {item.avg_rating}），"
            f"首要缺陷归因为 **{item.primary_defect_zh or '待进一步归因'}**。"
        )
    lines.append(
        f"\n- **竞品商情概览**：当前共监测 **{comp_summary.monitored_competitor_count}** 款竞品，"
        f"其中 **{comp_summary.below_our_price_count}** 款低于我方参考价，**{comp_summary.promo_competitor_count}** 款正在促销。"
    )
    if alerts:
        lines.append(
            f"\n> **实时雷达提醒**：目前共 **{overview.kpi.open_or_active_alerts}** 条活跃告警，建议优先对 `{alerts[0].sku_id}` 执行「AI 根因诊断」并一键派发整改工单。"
        )
        suggested_ticket = TicketCreateRequest(
            sku_id=alerts[0].sku_id,
            alert_id=alerts[0].alert_id,
            issue_description=f"{alerts[0].sku_id} 触发 {alerts[0].rule_code} 告警（差评率 {alerts[0].metric_value * 100:.1f}%）",
            recommended_action=f"核查 {alerts[0].top_defect_name_zh or '主因缺陷'} 并启动供应链抽检与买家安抚。",
            priority="high" if alerts[0].severity == "high" else "medium",
            owner_role="supply_chain",
            agent_suggestion="由 AI 经营副驾驶基于黑榜与实时告警联动建议生成。",
            agent_model_version="fde-copilot-tool-v2.0",
            data_source="agent_action",
        )

    return CopilotChatResponse(
        mode="rule_tool_grounded",
        reply_markdown="\n".join(lines),
        tools_invoked=tools_invoked,
        citations=citations,
        suggested_ticket_payload=suggested_ticket,
    )


async def chat_with_copilot(
    db: Session,
    payload: CopilotChatRequest,
    settings: Optional[Settings] = None,
    http_client: Optional[httpx.AsyncClient] = None,
) -> CopilotChatResponse:
    """
    Phase 2 受控智能体主入口：
    1. 若 .env 已配置完整 OpenAI 兼容 LLM 参数，优先进入 `mode="llm_tool_grounded"`，执行最多 3 轮 Tool Calling；
    2. 若未配置 Key、额度耗尽、Key 错误或网络超时，自动平滑降级至 `mode="rule_tool_grounded"`，绝不抛出 500。
    """
    # 若显式携带 alert_id 且消息为空或通用诊断请求，仍允许走 LLM（若已配置），否则走规则降级
    llm_client = OpenAICompatibleLlmClient.from_settings(settings or get_settings())
    if llm_client.is_configured():
        try:
            return await _run_llm_tool_chat(
                db=db,
                payload=payload,
                llm_client=llm_client,
                http_client=http_client,
            )
        except Exception as exc:
            logger.warning(
                "LLM Tool Calling 调用异常，自动平滑降级为 rule_tool_grounded: %s", exc
            )

    return _run_rule_tool_chat(db, payload)
