import re
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.schemas.api_schemas import (
    AlertDiagnosisResponse,
    CitationCard,
    CopilotChatRequest,
    CopilotChatResponse,
    CopilotToolSpec,
    TicketCreateRequest,
)
from app.services.alert_service import get_alert_detail, list_alerts
from app.services.forecast_service import get_sku_forecast_detail, list_replenishment_items
from app.services.metrics_service import get_dashboard_overview, get_defect_breakdown, get_sku_rankings
from app.services.sku_service import get_sku_detail


CONTROLLED_TOOLS: list[CopilotToolSpec] = [
    CopilotToolSpec(
        name="query_sku_overview",
        description="查询单个或多个 3C 商品的核心指标、日度差评率与竞品价格概览。",
        parameters={"sku_id": "可选，指定父体 SKU 标识（如 SIM-002）"},
    ),
    CopilotToolSpec(
        name="query_recent_alerts",
        description="查询实时商情预警雷达中的高危/中危告警及触发证据评论原文。",
        parameters={"status": "可选：open/acknowledged/resolved", "sku_id": "可选 SKU ID"},
    ),
    CopilotToolSpec(
        name="query_defect_breakdown",
        description="查询全盘或指定 SKU 的 3C 缺陷归因标签分布与高危占比。",
        parameters={"sku_id": "可选 SKU ID"},
    ),
    CopilotToolSpec(
        name="query_demand_forecast",
        description="查询指定 SKU 的未来 14 天销量预测置信区间、当前库存位置、安全库存与建议补货量。",
        parameters={"sku_id": "必填 SKU ID"},
    ),
    CopilotToolSpec(
        name="create_action_ticket",
        description="将诊断结论转化为整改工单落库至 biz_action_tickets，进入人工确认与流转闭环。",
        parameters={"sku_id": "商品 ID", "alert_id": "可选关联告警 ID", "issue_description": "问题描述", "recommended_action": "整改措施"},
    ),
]


def list_controlled_tools() -> list[CopilotToolSpec]:
    return CONTROLLED_TOOLS


def diagnose_alert(db: Session, alert_id: str) -> AlertDiagnosisResponse:
    """
    FDE 受控工具链一键根因诊断：
    严格串联 query_recent_alerts -> query_defect_breakdown -> query_demand_forecast -> query_sku_overview，
    确保输出中的每一个数字 100% 忠于数据库查询结果。
    """
    detail = get_alert_detail(db, alert_id)
    if not detail:
        raise HTTPException(status_code=404, detail=f"告警 {alert_id} 不存在")

    alert = detail.alert
    sku_detail = get_sku_detail(db, alert.sku_id)
    defects = get_defect_breakdown(db, sku_id=alert.sku_id, include_positive=False)
    forecast_detail = get_sku_forecast_detail(db, alert.sku_id)

    tools_invoked = [
        "query_recent_alerts",
        "query_defect_breakdown",
        "query_sku_overview",
        "query_demand_forecast",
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

    if sku_detail and sku_detail.competitor_prices:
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
        f"- **库存与补货状态**：{inv_text}\n"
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
        agent_suggestion=f"基于 {alert.negative_review_count or 0} 条触发差评证据与库存状态生成：优先核查同批次质量/包装并执行止损。",
        agent_model_version="fde-copilot-tool-v1.0",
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


def chat_with_copilot(db: Session, payload: CopilotChatRequest) -> CopilotChatResponse:
    """
    第 1 周受控工具驱动对话服务：
    自动识别用户问题意图（高风险产品排行 / 指定 SKU / 补货库存 / 实时预警），调用对应受控工具并基于真实数据库返回严格有据的回复。
    第 2 周接入真实 LLM API 后，无缝复用同一组受控工具。
    """
    msg = payload.message.strip()
    sku_match = re.search(r"SIM-\d{3}", msg.upper())
    target_sku = payload.sku_id or (sku_match.group(0) if sku_match else None)

    tools_invoked: list[str] = []
    citations: list[CitationCard] = []
    suggested_ticket: Optional[TicketCreateRequest] = None

    # 场景 A：用户携带 alert_id，直接走告警根因诊断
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

    # 场景 B：询问补货 / 断货 / 库存 / 预测
    if any(k in msg for k in ("补货", "断货", "库存", "安全库存", "预测", "stock", "restock")):
        tools_invoked.append("query_demand_forecast")
        rep_items = list_replenishment_items(db, only_with_data=True)
        if target_sku:
            rep_items = [x for x in rep_items if x.sku_id == target_sku] or rep_items[:3]
        top_items = rep_items[:3]
        lines = ["### 销量预测与库存补货核查结果（来自受控工具 `query_demand_forecast`）"]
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
                agent_model_version="fde-copilot-tool-v1.0",
                data_source="agent_action",
            )
        return CopilotChatResponse(
            mode="rule_tool_grounded",
            reply_markdown="\n".join(lines),
            tools_invoked=tools_invoked,
            citations=citations,
            suggested_ticket_payload=suggested_ticket,
        )

    # 场景 C：指定了具体 SKU
    if target_sku:
        tools_invoked.extend(["query_sku_overview", "query_defect_breakdown", "query_recent_alerts"])
        detail = get_sku_detail(db, target_sku)
        if not detail:
            return CopilotChatResponse(
                mode="rule_tool_grounded",
                reply_markdown=f"未在商品库 `dim_sku` 中找到 **{target_sku}**，请核对商品编号（示例：`SIM-001`、`SIM-002`、`SIM-004`）。",
                tools_invoked=tools_invoked,
                citations=[],
            )
        s = detail.sku
        top_def = detail.defect_breakdown[0] if detail.defect_breakdown else None
        neg_pct = f"{s.negative_rate * 100:.1f}%" if s.negative_rate is not None else "无数据（分母为 0）"
        citations.append(
            CitationCard(
                label=f"{s.sku_id} 近期差评率",
                value=neg_pct,
                source_table="dws_sku_daily_metrics",
                detail=f"当日 {s.negative_review_count}/{s.review_count} 条，均分 {s.avg_rating or '-'}",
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
        reply = (
            f"### {s.sku_id} · {s.title} 经营体检结论\n"
            f"- **类目与售价**：{s.category_zh} | 参考价 `{s.reference_price or '-'} {s.currency or ''}`\n"
            f"- **口碑表现**：最新统计日（{s.latest_metric_date}）评论 **{s.review_count}** 条，差评 **{s.negative_review_count}** 条，差评率 **{neg_pct}**，均分 **{s.avg_rating or '-'}**\n"
            f"- **首要缺陷**：{top_def.defect_name_zh if top_def else '暂无非好评缺陷聚类'}\n"
            f"- **在途告警数**：当前活跃告警 **{s.active_alert_count}** 条"
        )
        return CopilotChatResponse(
            mode="rule_tool_grounded",
            reply_markdown=reply,
            tools_invoked=tools_invoked,
            citations=citations,
        )

    # 场景 D：默认管理层全景问答（如“退货风险最高的 3 款产品及主要差评原因是什么？”）
    tools_invoked.extend(["query_sku_overview", "query_defect_breakdown", "query_recent_alerts"])
    overview = get_dashboard_overview(db)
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

    lines = [
        f"### 跨境 3C 退货高风险 Top 3 产品与主因汇总（基准日：{overview.kpi.reference_date}）"
    ]
    for idx, item in enumerate(top3, start=1):
        nr = f"{item.negative_rate * 100:.1f}%" if item.negative_rate is not None else "无数据"
        lines.append(
            f"{idx}. **{item.sku_id}（{item.title} / {item.category_zh}）**：当日差评 **{item.negative_review_count}/{item.review_count}** 条（差评率 **{nr}**，均分 {item.avg_rating}），"
            f"首要缺陷归因为 **{item.primary_defect_zh or '待进一步归因'}**。"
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
            agent_model_version="fde-copilot-tool-v1.0",
            data_source="agent_action",
        )

    return CopilotChatResponse(
        mode="rule_tool_grounded",
        reply_markdown="\n".join(lines),
        tools_invoked=tools_invoked,
        citations=citations,
        suggested_ticket_payload=suggested_ticket,
    )
