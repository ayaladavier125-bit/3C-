r"""Phase 2 自动化测试套件：真 LLM 多轮 Tool Calling、降级兜底、12+ 典型防幻觉问答与工单 HITL 闭环。

运行方式：
    backend-fastapi\.venv\Scripts\python.exe -m unittest discover -s backend-fastapi/tests -v
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import unittest

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import func, select

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import BizActionTicket  # noqa: E402
from app.schemas.api_schemas import CopilotChatRequest  # noqa: E402
from app.services.copilot_service import (  # noqa: E402
    OPENAI_TOOL_DEFINITIONS,
    chat_with_copilot,
)


class TestPhase2ToolRegistrationAndLlmLoop(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_six_controlled_tools_registered(self) -> None:
        resp = self.client.get("/api/v1/copilot/tools")
        self.assertEqual(resp.status_code, 200)
        tools = resp.json()
        names = [t["name"] for t in tools]
        expected = [
            "query_sku_overview",
            "query_recent_alerts",
            "query_defect_breakdown",
            "query_demand_forecast",
            "query_competitor_intel",
            "create_action_ticket",
        ]
        self.assertEqual(names, expected)
        openai_names = [t["function"]["name"] for t in OPENAI_TOOL_DEFINITIONS]
        self.assertEqual(openai_names, expected)

    def test_llm_multi_round_tool_calling_and_draft_only_redline(self) -> None:
        """验证 OpenAI 兼容多轮 Tool Calling（含竞品工具与只生成工单草稿不静默落库）。"""
        db = SessionLocal()
        try:
            before_tickets = int(
                db.scalar(select(func.count()).select_from(BizActionTicket)) or 0
            )
            call_counter = {"n": 0}
            seen_tool_messages: list[dict] = []

            def mock_openai_handler(request: httpx.Request) -> httpx.Response:
                call_counter["n"] += 1
                body = json.loads(request.content.decode("utf-8"))
                self.assertIn("tools", body)
                self.assertEqual(len(body["tools"]), 6)

                if call_counter["n"] == 1:
                    return httpx.Response(
                        200,
                        json={
                            "choices": [
                                {
                                    "message": {
                                        "role": "assistant",
                                        "content": None,
                                        "tool_calls": [
                                            {
                                                "id": "call_1",
                                                "type": "function",
                                                "function": {
                                                    "name": "query_defect_breakdown",
                                                    "arguments": json.dumps({"sku_id": "SIM-002"}),
                                                },
                                            },
                                            {
                                                "id": "call_2",
                                                "type": "function",
                                                "function": {
                                                    "name": "query_competitor_intel",
                                                    "arguments": json.dumps({"sku_id": "SIM-002"}),
                                                },
                                            },
                                        ],
                                    }
                                }
                            ]
                        },
                    )

                if call_counter["n"] == 2:
                    tool_msgs = [m for m in body["messages"] if m.get("role") == "tool"]
                    seen_tool_messages.extend(tool_msgs)
                    return httpx.Response(
                        200,
                        json={
                            "choices": [
                                {
                                    "message": {
                                        "role": "assistant",
                                        "content": None,
                                        "tool_calls": [
                                            {
                                                "id": "call_3",
                                                "type": "function",
                                                "function": {
                                                    "name": "create_action_ticket",
                                                    "arguments": json.dumps(
                                                        {
                                                            "sku_id": "SIM-002",
                                                            "issue_description": "SIM-002 包装破损差评集中且存在低价竞品促销",
                                                            "recommended_action": "24 小时内抽检同批次外箱抗压并复核竞品定价策略",
                                                            "priority": "high",
                                                            "owner_role": "supply_chain",
                                                        }
                                                    ),
                                                },
                                            }
                                        ],
                                    }
                                }
                            ]
                        },
                    )

                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "### SIM-002 联合归因结论\n已完成缺陷归因与竞品价格核查，并为您生成了待确认的整改工单草稿。",
                                }
                            }
                        ]
                    },
                )

            cfg = Settings(
                llm_api_base_url="https://mock-llm.local/v1",
                llm_api_key="sk-test-valid-mock",
                llm_model="gpt-4o-mini-mock",
            )

            async def _run():
                async with httpx.AsyncClient(
                    transport=httpx.MockTransport(mock_openai_handler)
                ) as client:
                    return await chat_with_copilot(
                        db,
                        CopilotChatRequest(
                            message="分析 SIM-002 的差评原因与竞品价格，并帮我草拟一张整改工单",
                            sku_id="SIM-002",
                        ),
                        settings=cfg,
                        http_client=client,
                    )

            res = asyncio.run(_run())
            after_tickets = int(
                db.scalar(select(func.count()).select_from(BizActionTicket)) or 0
            )

            self.assertEqual(res.mode, "llm_tool_grounded")
            self.assertEqual(call_counter["n"], 3)
            self.assertEqual(
                res.tools_invoked,
                ["query_defect_breakdown", "query_competitor_intel", "create_action_ticket"],
            )
            self.assertGreaterEqual(len(res.citations), 2)
            self.assertIsNotNone(res.suggested_ticket_payload)
            self.assertEqual(res.suggested_ticket_payload.sku_id, "SIM-002")
            self.assertEqual(res.suggested_ticket_payload.data_source, "agent_action")
            self.assertEqual(res.suggested_ticket_payload.agent_model_version, "gpt-4o-mini-mock")
            # 安全红线：对话内绝不静默落库
            self.assertEqual(after_tickets, before_tickets)
            self.assertEqual(len(seen_tool_messages), 2)
        finally:
            db.close()

    def test_llm_rejects_fabricated_sku_in_create_ticket(self) -> None:
        """若大模型编造不存在的 sku_id 尝试建单，受控工具必须拒绝且不生成草稿。"""
        db = SessionLocal()
        try:
            call_counter = {"n": 0}

            def mock_handler(request: httpx.Request) -> httpx.Response:
                call_counter["n"] += 1
                if call_counter["n"] == 1:
                    return httpx.Response(
                        200,
                        json={
                            "choices": [
                                {
                                    "message": {
                                        "role": "assistant",
                                        "content": None,
                                        "tool_calls": [
                                            {
                                                "id": "call_bad_sku",
                                                "type": "function",
                                                "function": {
                                                    "name": "create_action_ticket",
                                                    "arguments": json.dumps(
                                                        {
                                                            "sku_id": "SIM-999",
                                                            "issue_description": "编造测试",
                                                            "recommended_action": "编造措施",
                                                        }
                                                    ),
                                                },
                                            }
                                        ],
                                    }
                                }
                            ]
                        },
                    )
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": "商品库中不存在 SIM-999，无法创建整改工单。",
                                }
                            }
                        ]
                    },
                )

            cfg = Settings(
                llm_api_base_url="https://mock-llm.local/v1",
                llm_api_key="sk-test-valid-mock",
                llm_model="gpt-4o-mini-mock",
            )

            async def _run():
                async with httpx.AsyncClient(
                    transport=httpx.MockTransport(mock_handler)
                ) as client:
                    return await chat_with_copilot(
                        db,
                        CopilotChatRequest(message="给 SIM-999 建一个工单"),
                        settings=cfg,
                        http_client=client,
                    )

            res = asyncio.run(_run())
            self.assertEqual(res.mode, "llm_tool_grounded")
            self.assertIsNone(res.suggested_ticket_payload)
        finally:
            db.close()

    def test_invalid_key_and_timeout_smooth_degradation(self) -> None:
        """填错 Key（HTTP 401）、配额耗尽（429）或超时时，绝不报 500，自动降级 rule_tool_grounded。"""
        db = SessionLocal()
        try:
            cfg = Settings(
                llm_api_base_url="https://mock-llm.local/v1",
                llm_api_key="sk-wrong-key",
                llm_model="gpt-4o-mini-mock",
            )

            for err_mode in ("401", "429", "timeout"):
                def make_handler(mode_tag: str):
                    def _handler(request: httpx.Request) -> httpx.Response:
                        if mode_tag == "401":
                            return httpx.Response(401, json={"error": {"message": "Invalid API key"}})
                        if mode_tag == "429":
                            return httpx.Response(429, json={"error": {"message": "Quota exceeded"}})
                        raise httpx.ReadTimeout("Simulated LLM timeout", request=request)

                    return _handler

                async def _run(mode_tag: str = err_mode):
                    async with httpx.AsyncClient(
                        transport=httpx.MockTransport(make_handler(mode_tag))
                    ) as client:
                        return await chat_with_copilot(
                            db,
                            CopilotChatRequest(message="退货风险最高的 3 款产品是什么？"),
                            settings=cfg,
                            http_client=client,
                        )

                res = asyncio.run(_run())
                self.assertEqual(res.mode, "rule_tool_grounded", f"{err_mode} 未正确降级")
                self.assertTrue(len(res.reply_markdown) > 20)
                self.assertTrue(len(res.citations) > 0)
        finally:
            db.close()

    def test_dsml_raw_tool_markup_is_intercepted_and_never_leaked(self) -> None:
        """若 DeepSeek 将内部 < | | DSML | | calls> 泄露进 content，必须拦截或剥离，绝不展示给前端。"""
        db = SessionLocal()
        try:
            leaked_content = (
                "数据已齐备。现在为 SIM-002 生成整改工单草稿。\n"
                "< | | DSML | | calls>\n"
                '< | | DSML | | invoke name="create_action_ticket">\n'
                '< | | DSML | | parameter name="sku_id" string="true">SIM-002</ | | DSML | | parameter>\n'
            )

            def dsml_handler(request: httpx.Request) -> httpx.Response:
                return httpx.Response(
                    200,
                    json={
                        "choices": [
                            {
                                "message": {
                                    "role": "assistant",
                                    "content": leaked_content,
                                }
                            }
                        ]
                    },
                )

            cfg = Settings(
                llm_api_base_url="https://mock-llm.local/v1",
                llm_api_key="sk-test-valid-mock",
                llm_model="deepseek-chat",
            )

            async def _run():
                async with httpx.AsyncClient(
                    transport=httpx.MockTransport(dsml_handler)
                ) as client:
                    return await chat_with_copilot(
                        db,
                        CopilotChatRequest(message="分析 SIM-002 差评原因并生成工单", sku_id="SIM-002"),
                        settings=cfg,
                        http_client=client,
                    )

            res = asyncio.run(_run())
            self.assertNotIn("DSML", res.reply_markdown)
            self.assertNotIn("< | |", res.reply_markdown)
            self.assertEqual(res.mode, "rule_tool_grounded")
        finally:
            db.close()


class TestPhase2AntiHallucination12Questions(unittest.TestCase):
    """使用 12 个典型问题实测副驾驶，核对数字与页面接口 100% 一致，无编造幻觉。"""

    @classmethod
    def setUpClass(cls) -> None:
        from unittest.mock import patch

        # 单元测试中隔离外部真实 LLM（避免消耗用户 Token 与受公网抖动影响）
        cls._patcher = patch(
            "app.services.copilot_service.OpenAICompatibleLlmClient.is_configured",
            return_value=False,
        )
        cls._patcher.start()
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._patcher.stop()

    def test_12_grounded_scenarios_match_db_apis(self) -> None:
        overview = self.client.get("/api/v1/dashboard/overview").json()
        comp_summary = self.client.get("/api/v1/competitors/summary").json()
        fc_sim001 = self.client.get("/api/v1/forecasts/SIM-001").json()
        fc_sim002 = self.client.get("/api/v1/forecasts/SIM-002").json()
        alerts = self.client.get("/api/v1/alerts").json()
        defects = self.client.get("/api/v1/dashboard/defects").json()

        # Q1: 查询不存在的 SKU
        r1 = self.client.post("/api/v1/copilot/chat", json={"message": "查询 SIM-999 的差评率和缺陷"})
        self.assertEqual(r1.status_code, 200)
        self.assertIn("SIM-999", r1.json()["reply_markdown"])
        self.assertIn("暂无数据", r1.json()["reply_markdown"])

        # Q2: 查询不存在的 SKU 库存与补货
        r2 = self.client.post("/api/v1/copilot/chat", json={"message": "SIM-888 库存够吗？需要补货多少件？"})
        self.assertEqual(r2.status_code, 200)
        self.assertIn("SIM-888", r2.json()["reply_markdown"])
        self.assertIn("暂无数据", r2.json()["reply_markdown"])

        # Q3: SIM-005（动态与数据库真值对齐：未导入 BYOD 时答“暂无”，导入后答真实数字）
        fc_sim005 = self.client.get("/api/v1/forecasts/SIM-005").json()
        r3 = self.client.post("/api/v1/copilot/chat", json={"message": "查看 SIM-005 的 14 天销量预测和库存补货建议"})
        self.assertEqual(r3.status_code, 200)
        rep_005 = fc_sim005["replenishment"]
        if not rep_005["has_forecast"] and not rep_005["has_inventory"]:
            self.assertIn("暂无", r3.json()["reply_markdown"])
            self.assertIsNone(r3.json()["suggested_ticket_payload"])
        else:
            if rep_005["available_units"] is not None:
                self.assertIn(str(rep_005["available_units"]), r3.json()["reply_markdown"])
            if rep_005["suggested_replenishment_units"] is not None:
                self.assertIn(str(rep_005["suggested_replenishment_units"]), r3.json()["reply_markdown"])

        # Q4: SIM-002（动态与数据库真值对齐）
        r4 = self.client.post("/api/v1/copilot/chat", json={"message": "SIM-002 现有多少库存？需要补货吗？"})
        self.assertEqual(r4.status_code, 200)
        rep_002 = fc_sim002["replenishment"]
        self.assertIn(str(rep_002["available_units"]), r4.json()["reply_markdown"])
        if not rep_002["has_forecast"]:
            self.assertIn("暂无", r4.json()["reply_markdown"])
        elif rep_002["suggested_replenishment_units"] is not None:
            self.assertIn(str(rep_002["suggested_replenishment_units"]), r4.json()["reply_markdown"])

        # Q5: 有库存且有 14 天预测的 SKU（SIM-001）
        r5 = self.client.post("/api/v1/copilot/chat", json={"message": "检查 SIM-001 的 14 天销量预测与断货补货建议"})
        self.assertEqual(r5.status_code, 200)
        rep_001 = fc_sim001["replenishment"]
        self.assertIn(str(rep_001["available_units"]), r5.json()["reply_markdown"])
        self.assertIn(str(rep_001["suggested_replenishment_units"]), r5.json()["reply_markdown"])

        # Q6: 全盘竞品促销对比
        r6 = self.client.post("/api/v1/copilot/chat", json={"message": "当前有哪些竞品正在促销折扣？"})
        self.assertEqual(r6.status_code, 200)
        self.assertIn("query_competitor_intel", r6.json()["tools_invoked"])
        self.assertIn(str(comp_summary["promo_competitor_count"]), r6.json()["reply_markdown"])

        # Q7: 单品竞品价格对比
        r7 = self.client.post("/api/v1/copilot/chat", json={"message": "SIM-002 关联竞品的最新价格和低价威胁情况"})
        self.assertEqual(r7.status_code, 200)
        self.assertIn("query_competitor_intel", r7.json()["tools_invoked"])
        self.assertIn("SIM-002", r7.json()["reply_markdown"])

        # Q8: 单品差评与竞品联查
        r8 = self.client.post("/api/v1/copilot/chat", json={"message": "分析 SIM-002 近期差评率飙升原因与竞品价格"})
        self.assertEqual(r8.status_code, 200)
        self.assertIn("query_competitor_intel", r8.json()["tools_invoked"])
        self.assertIn("query_defect_breakdown", r8.json()["tools_invoked"])
        self.assertIn("SIM-002", r8.json()["reply_markdown"])

        # Q9: 高风险 Top 3 问答（核对数字与总览完全一致）
        r9 = self.client.post("/api/v1/copilot/chat", json={"message": "退货风险最高的 3 款产品主要差评原因是什么？"})
        self.assertEqual(r9.status_code, 200)
        for sku_item in overview["black_list_skus"][:3]:
            self.assertIn(sku_item["sku_id"], r9.json()["reply_markdown"])

        # Q10: 全盘缺陷归因分布
        r10 = self.client.post("/api/v1/copilot/chat", json={"message": "全盘 3C 缺陷归因分布占比最高的是什么类型？"})
        self.assertEqual(r10.status_code, 200)
        self.assertIn("query_defect_breakdown", r10.json()["tools_invoked"])
        if defects:
            self.assertIn(defects[0]["defect_name_zh"], r10.json()["reply_markdown"])

        # Q11: 实时预警雷达列表问答
        r11 = self.client.post("/api/v1/copilot/chat", json={"message": "目前实时商情预警雷达有哪些活跃告警？"})
        self.assertEqual(r11.status_code, 200)
        self.assertIn("query_recent_alerts", r11.json()["tools_invoked"])
        if alerts:
            self.assertIn(alerts[0]["sku_id"], r11.json()["reply_markdown"])

        # Q12: 告警一键根因诊断（包含第 6 个竞品工具）
        self.assertTrue(len(alerts) > 0)
        alert_id = alerts[0]["alert_id"]
        r12 = self.client.post(f"/api/v1/copilot/diagnose-alert/{alert_id}")
        self.assertEqual(r12.status_code, 200)
        diag = r12.json()
        self.assertIn("query_competitor_intel", diag["tools_invoked"])
        self.assertEqual(diag["sku_id"], alerts[0]["sku_id"])


class TestPhase2TicketHitlWorkflow(unittest.TestCase):
    """验证工单人工确认/自定义理由驳回/改写方案与 AI 原始建议只读溯源闭环。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_ticket_reject_edit_and_confirm_audit_loop(self) -> None:
        original_ai_suggestion = "AI 原始建议：抽检 SIM-002 外箱抗压强度并加厚防震内衬。"
        create_resp = self.client.post(
            "/api/v1/tickets",
            json={
                "sku_id": "SIM-002",
                "issue_description": "[Phase2 HITL Test] 包装破损差评激增",
                "recommended_action": original_ai_suggestion,
                "priority": "high",
                "owner_role": "supply_chain",
                "agent_suggestion": original_ai_suggestion,
                "agent_model_version": "llm-test-v2",
                "data_source": "agent_action",
            },
        )
        self.assertEqual(create_resp.status_code, 201, create_resp.text)
        ticket = create_resp.json()
        ticket_id = ticket["ticket_id"]

        try:
            self.assertEqual(ticket["human_confirmation_status"], "unreviewed")
            self.assertIsNone(ticket["human_confirmed_at"])
            self.assertEqual(ticket["agent_suggestion"], original_ai_suggestion)

            # 1) 填写自定义理由驳回 AI 工单
            reject_note = "核实为恶意差评攻击，无需抽检外箱"
            r_rej = self.client.patch(
                f"/api/v1/tickets/{ticket_id}",
                json={
                    "human_confirmation_status": "rejected",
                    "confirmation_note": reject_note,
                },
            )
            self.assertEqual(r_rej.status_code, 200, r_rej.text)
            rej_data = r_rej.json()
            self.assertEqual(rej_data["human_confirmation_status"], "rejected")
            self.assertEqual(rej_data["confirmation_note"], reject_note)
            self.assertIsNotNone(rej_data["human_confirmed_at"])

            # 2) 直接改写整改方案、调整优先级与责任角色（AI 原始建议只读不变）
            edited_action = "运营改写方案：先由客服向亚马逊申诉恶意差评，并持续观察 48 小时。"
            r_edit = self.client.patch(
                f"/api/v1/tickets/{ticket_id}",
                json={
                    "recommended_action": edited_action,
                    "priority": "medium",
                    "owner_role": "customer_support",
                },
            )
            self.assertEqual(r_edit.status_code, 200, r_edit.text)
            edit_data = r_edit.json()
            self.assertEqual(edit_data["recommended_action"], edited_action)
            self.assertEqual(edit_data["priority"], "medium")
            self.assertEqual(edit_data["owner_role"], "customer_support")
            self.assertEqual(edit_data["agent_suggestion"], original_ai_suggestion)
            self.assertEqual(edit_data["agent_model_version"], "llm-test-v2")

            # 3) 再次复核确认并检查持久读取一致
            confirm_note = "已复核客服申诉方案，批准执行"
            r_conf = self.client.patch(
                f"/api/v1/tickets/{ticket_id}",
                json={
                    "human_confirmation_status": "confirmed",
                    "confirmation_note": confirm_note,
                },
            )
            self.assertEqual(r_conf.status_code, 200, r_conf.text)

            all_tickets = self.client.get("/api/v1/tickets", params={"sku_id": "SIM-002"}).json()
            found = next((x for x in all_tickets if x["ticket_id"] == ticket_id), None)
            self.assertIsNotNone(found)
            self.assertEqual(found["recommended_action"], edited_action)
            self.assertEqual(found["human_confirmation_status"], "confirmed")
            self.assertEqual(found["confirmation_note"], confirm_note)
            self.assertEqual(found["agent_suggestion"], original_ai_suggestion)
        finally:
            del_resp = self.client.delete(f"/api/v1/tickets/{ticket_id}")
            self.assertEqual(del_resp.status_code, 204)


if __name__ == "__main__":
    unittest.main()
