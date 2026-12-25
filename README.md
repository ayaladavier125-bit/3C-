# 面向亚马逊 3C 跨境卖家的商情预警与智能经营决策系统

> 单人全栈重构最终版（已完成 **Phase 0 – Phase 4** 全部里程碑：`v0-baseline` → `v1-competitor-live` → `v2-llm-hitl` → `v3-ml-byod` → `v4-lambda-final`）。

## 一、 核心架构与里程碑总览

| 阶段 | 标签 | 核心交付 |
| :--- | :--- | :--- |
| **Phase 0** | `v0-baseline` | Git 版本基线、`.gitignore` 隔离密钥与大文件、标准目录骨架、D 盘模型缓存规范 |
| **Phase 1** | `v1-competitor-live` | `ods_competitor_prices` 增量扩展、`SerpAPI / Rainforest / 出海 3C 独立站 /products.json` 三层竞品采集、实时汇率换算、`Overview` 摘要卡 + `/competitors` 独立监控页 |
| **Phase 2** | `v2-llm-hitl` | 6 个受控工具（含 `query_competitor_intel`）、OpenAI 兼容多轮 Tool Calling（无 Key/错误 Key/超时自动平滑降级规则引擎）、工单 HITL 人工确认/驳回理由/改写方案弹窗与 AI 原始建议只读溯源 |
| **Phase 3** | `v3-ml-byod` | PyTorch 双任务 ABSA 缺陷分类模型（ONNX 在线推理 + `ods_reviews` 批量回写）、14 天多变量分位数预测台架对比（`MA7` vs `LightGBM` vs `PyTorch GRU+Attention`）、BYOD 卖家经营/库存 CSV 模板与上传接口、本地 CPU 轻量重训闭环 |
| **Phase 4** | `v4-lambda-final` | 双 Profile Docker Compose（`realtime` KRaft Kafka + 实时流告警；按需 `batch` HDFS）、离线批处理特征工程、危机流注入演练与三大商业闭环端到端验收 |

## 二、 目录结构

```text
├── contracts/          # 10 表 SQL 契约、业务指标口径、OpenAPI 3.1 规范
├── backend-fastapi/    # FastAPI 后端（dashboard / skus / alerts / forecasts / tickets / copilot / competitors / ml / ingest）
├── frontend-vue/       # Vue 3 + Vite + Tailwind + ECharts 驾驶舱（6 大视图 + 右侧 AI 副驾驶抽屉）
├── ml-pytorch/         # ABSA 缺陷归因模型、多变量时序预测台架、BYOD 本地重训脚本与导出产物
├── batch-spark/        # Phase 4 离线批处理特征工程（derived_review）
├── collector-stream/   # Phase 4 Kafka Producer、实时告警消费者、ONNX 联动落库与 E2E 验证脚本
├── data/               # raw / processed / templates（含 BYOD 标准 CSV 模板与 90 天演示包）
└── infra/              # 双 Profile docker-compose.yml（D 盘持久化卷，适配 16 GB 内存）
```

## 三、 快速启动指南

### 1. 配置环境变量（不提交真实密钥）
复制 `backend-fastapi/.env.example` 为 `backend-fastapi/.env`，按需填入 MySQL 密码及任意 OpenAI 兼容大模型密钥（`LLM_API_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL`）；竞品 `SERPAPI_KEY` 可留空自动走独立站公开 `/products.json` 兜底。

### 2. 启动后端与前端
```powershell
# 终端 1：后端 FastAPI（http://127.0.0.1:8000/docs）
cd backend-fastapi
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000

# 终端 2：前端 Vue 3（http://localhost:5173）
cd frontend-vue
npm run dev
```

### 3. 启动 Phase 4 简化版 Lambda（按需省内存）
```powershell
# 日常核心实时流（KRaft Kafka + 实时告警消费者，约 1.2 GB 内存）
docker compose -f infra/docker-compose.yml --profile realtime up -d

# 注入危机演练差评流（如 SIM-002）
python collector-stream/kafka_producer.py --inject-crisis SIM-002

# 运行离线批处理特征工程
python batch-spark/spark_batch_features.py

# 按需启停 HDFS 批处理集群（跑完立即释放内存）
docker compose -f infra/docker-compose.yml --profile batch up -d
docker compose -f infra/docker-compose.yml --profile batch stop
```

## 四、 自动化测试与端到端验收

```powershell
# 1) 后端 Phase 1–3 全量单元测试（19 项）
backend-fastapi\.venv\Scripts\python.exe -m unittest discover -s backend-fastapi/tests -v

# 2) 三大商业闭环剧本 E2E 验收（实时止损 / BYOD 预测补货 / 实时竞品核验）
python collector-stream/verify_e2e_lambda.py

# 3) 前端类型检查与生产构建
cd frontend-vue
npm run build
```

## 五、 主要前端页面入口
* 经营总览驾驶舱：`http://localhost:5173/`
* 2026 实时竞品监控：`http://localhost:5173/competitors`
* 实时商情预警雷达：`http://localhost:5173/alerts`
* 销量预测与智能补货台（BYOD 导入 / 重训）：`http://localhost:5173/forecasts`
* AI 经营决策副驾驶工作台：`http://localhost:5173/copilot`
* 供应链/运营整改工单看板（HITL 人工复核/改写）：`http://localhost:5173/tickets`
