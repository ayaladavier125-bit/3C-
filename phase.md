# 《面向亚马逊 3C 跨境卖家的商情预警与智能经营决策系统》单人全栈整改执行手册（phase.md）

> **开发模式**：单人全栈独立开发（不再涉及多人协作）  
> **核心原则**：保留现有约 85% 已跑通成果（10 表契约 + FastAPI 6 组接口 + Vue 3 五大驾驶舱），**推翻“仅靠日评论量预测销量”和“现场裸爬亚马逊”两个不合理假设**，逐步替换为 **2026 实时真数据 + BYOD 卖家经营数据 + 真 LLM Function Calling + PyTorch 真实模型 + Docker 批流一体**。

---

## 一、 当前环境与工程基线（已实测确认）

### 1. 本机环境体检快照
| 维度 | 状态 | 实测详情 | 对执行路径的约束 |
| :--- | :---: | :--- | :--- |
| **硬件与磁盘** | ✅ | 内存 `15.73 GB`、无 NVIDIA 独显；C 盘剩余 `39.38 GB`，D 盘剩余 `534.86 GB` | 无独显：轻量时序本地 CPU 训练足够；ABSA 微调可在本地 CPU 跑，或丢到 Colab/Kaggle 免费 GPU 训练后导出 `.onnx` 下回本地推理。 |
| **D 盘防爆缓存** | ✅ | `HF_HOME=D:\ai_cache\huggingface`<br>`TORCH_HOME=D:\ai_cache\torch`<br>`PIP_CACHE_DIR=D:\ai_cache\pip`<br>Docker 数据目录：`D:\DockerData\DockerDesktopWSL` | 后续模型权重、pip 缓存、Docker 镜像均落在 D 盘，基本不新增 C 盘占用。 |
| **基础工具** | ✅ | Python `3.12.6`、Node `v22.22.3`、npm `10.9.8`、Git `2.56.1` | 齐备。 |
| **数据库与容器** | ✅ | Windows `MySQL` 服务 `Running`（`3306`）；Docker `29.9.1` + Compose `v5.6.0` 正常运行（WSL 2 `docker-desktop` Running） | MySQL 直连开发；HDFS/Spark/Kafka 全部走 Docker 容器，**严禁在 Windows 宿主机折腾原生 Hadoop**。 |
| **宿主机 Java** | ❌ | `JAVA_HOME` 指向 `D:\dev\jdk-17.0.20+8` 但该路径不存在 | 不需修复，Phase 4 统一在 Docker Linux 容器内运行 Spark/HDFS/Kafka。 |
| **全局 Python ML 栈** | ✅ | 已预装 `torch 2.11.0`、`transformers 5.12.1`、`sentence-transformers 5.6.0`、`lightgbm 4.6.0`、`scikit-learn 1.6.1`、`pandas 2.3.0`、`numpy 2.3.0`、`onnx 1.23.2`、`onnxruntime 1.30.0`、`pyspark 4.1.2` | **无需重复下载数 GB 训练依赖**，`ml-pytorch/` 可直接使用全局 Python 训练与导出 ONNX。 |
| **后端 `.venv`** | 🟡 | 仅含 Web 依赖（FastAPI、SQLAlchemy、PyMySQL、httpx 等） | Phase 3 需补装轻量 `onnxruntime`、`tokenizers`（或对应分词器）与 `python-multipart`（支持 CSV 上传）。 |

### 2. 已确认保留的现有成果（不推倒重来）
* **数据契约**：[contracts/mysql_schema.sql](file:///d:/淮大/大四/项目工程实训/contracts/mysql_schema.sql)（10 张表，已预留 `actual_sales_units`、`seller_inventory_fact`、`ods_competitor_prices.product_url` 及 `biz_action_tickets` 人工确认字段）、[contracts/3C业务指标口径.md](file:///d:/淮大/大四/项目工程实训/contracts/3C业务指标口径.md)。
* **后端骨架**：`backend-fastapi/` 下 6 组已通路由（`dashboard`、`skus`、`alerts`、`forecasts`、`tickets`、`copilot`），[forecast_service.py](file:///d:/淮大/大四/项目工程实训/backend-fastapi/app/services/forecast_service.py) 已内置 `model_prediction > mock_seed` 与 `seller_join > derived_review > mock_seed` 优先级。
* **前端骨架**：`frontend-vue/` 下 5 大页面（`/`、`/alerts`、`/forecasts`、`/copilot`、`/tickets`）及右侧常驻 AI 副驾驶面板。

### 3. 本次整改的 4 个已拍板决策
1. **竞品监控入口**：在总览页（`/`）设置竞品监控摘要卡片，点击跳转至独立页面 `/competitors`。
2. **大模型 API**：采用标准 **OpenAI 兼容格式**（任意兼容 `{base_url}/chat/completions` 的服务均可即插即用，不绑定厂商）。
3. **竞品与新评论采集策略**：**SerpAPI（或 Rainforest API）免费额度 + 免费汇率 API + 出海 3C 独立站 `/products.json` 兜底**，后台定时异步拉取写库，前端只读库展示并附带可点击直达链接 `product_url`。
4. **“真商用”数据边界与建模铁律**：
   * 研发验证期：`Amazon Reviews'23` 训练 ABSA 语义底座；`Olist / M5` 真实交易集验证时序销量模型架构；
   * 真实运行期：**外部商情跑 2026 实时拉回的竞品价/促销标/最新评论**；**内部销量与补货通过 BYOD（Bring Your Own Data，上传卖家自有 CSV 经营/库存报表）驱动轻量本地重训**，严禁再把“单靠日评论量预测未来销量”当成最终商用逻辑。

---

## 二、 总体推进路线图

```mermaid
flowchart LR
    P0["Phase 0<br/>基线与配置<br/>(0.5 天)"] --> P1["Phase 1<br/>2026 实时竞品监控<br/>(1–2 天)"]
    P1 --> P2["Phase 2<br/>真 LLM Function Calling<br/>+ 人工审核增强<br/>(1–2 天)"]
    P2 --> P3["Phase 3<br/>PyTorch 双模型<br/>+ BYOD 上传重训<br/>(3–4 天)"]
    P3 --> P4["Phase 4<br/>Docker Lambda 批流合体<br/>+ 端到端验收<br/>(2–3 天)"]
```

| 阶段 | 预计耗时 | 核心交付目标 | 里程碑 Tag |
| :--- | :---: | :--- | :--- |
| **Phase 0** | 0.5 天 | Git 版本保护、`.gitignore`、数据目录、`.env` 密钥占位 | `v0-baseline` |
| **Phase 1** | 1–2 天 | 竞品表扩展、异步采集（API+汇率+独立站兜底）、`/competitors` 独立页 + 总览跳转卡片 | `v1-competitor-live` |
| **Phase 2** | 1–2 天 | OpenAI 兼容多轮 Tool Calling（6 个受控工具 + 规则降级）、工单人工审核/驳回/改写弹窗 | `v2-llm-hitl` |
| **Phase 3** | 3–4 天 | ABSA 缺陷模型 + ONNX 在线推理；Olist 验证时序模型；BYOD 报表导入 & 本地重训闭环 | `v3-ml-byod` |
| **Phase 4** | 2–3 天 | Docker Compose（HDFS + Spark + KRaft Kafka + MySQL + 前后端）、实时流闭环与验收 | `v4-lambda-final` |

---

## 三、 分阶段详细执行清单

### Phase 0：工程基线保护与配置准备（预计 0.5 天）

#### 目标
建立安全回退点、规范目录结构、隔离大文件与密钥，避免后续迭代覆盖已有成果。

#### 任务清单
- [ ] **0.1 初始化 Git 仓库**：在 `d:\淮大\大四\项目工程实训` 执行 `git init` 并配置 `.gitignore`（排除 `.venv/`、`node_modules/`、`dist/`、`__pycache__/`、`*.env`、`data/raw/`、`data/parquet/`、`*.pt`、`*.onnx` 等）。
- [ ] **0.2 创建数据与模块预留目录**（全部位于 D 盘项目目录下）：
  ```text
  data/
  ├── raw/           # Amazon Reviews'23、Olist 原始切片
  ├── processed/     # 清洗后的训练/验证样本与 CSV 导入缓存
  └── templates/     # BYOD 标准亚马逊 CSV 上传模板
  ml-pytorch/
  ├── absa/          # 缺陷归因模型训练、基线对比、ONNX 导出
  ├── forecast/      # 多变量分位数时序模型训练、Olist 验证、重训脚本
  └── artifacts/     # 导出的 .onnx / tokenizer / 指标图
  batch-spark/       # Phase 4 PySpark 离线批处理
  collector-stream/  # Phase 4 Kafka Producer + Spark Streaming 告警
  infra/             # Phase 4 docker-compose.yml 与容器配置
  ```
- [ ] **0.3 更新环境变量模板与本地 `.env`**：在 [backend-fastapi/.env.example](file:///d:/淮大/大四/项目工程实训/backend-fastapi/.env.example) 和 `.env` 中补充以下字段（保持 `.env` 不进 Git）：
  ```env
  # OpenAI 兼容大模型接口
  LLM_API_BASE_URL=https://api.openai.com/v1
  LLM_API_KEY=你的密钥
  LLM_MODEL=你的模型名

  # 亚马逊实时竞品与最新评论采集接口（二选一或留空自动走独立站兜底）
  COMPETITOR_PROVIDER=serpapi   # serpapi / rainforest / shopify_fallback
  SERPAPI_KEY=
  RAINFOREST_API_KEY=

  # 免费汇率 API（免 Key）
  FX_API_URL=https://open.er-api.com/v6/latest/USD
  ```
- [ ] **0.4 提交初始基线**：`git add . && git commit -m "chore: baseline week1 fastapi + vue3 + contracts"` 并打标签 `git tag v0-baseline`。

#### 验收标准
* `git status` 干净且确认 `.env` 未被跟踪；
* 确认新打开的 PowerShell 中 `echo $env:HF_HOME` 返回 `D:\ai_cache\huggingface`。

---

### Phase 1：2026 实时竞品监控闭环（预计 1–2 天）

#### 目标
实现后台异步定时/手动采集 **2026 真实在售同类 3C 产品价格、划线原价、折扣率、Coupon/Deal 促销标及可点击直达链接**，并在 **总览页放置摘要卡片 → 点击跳转独立 `/competitors` 监控页**。

#### 任务清单
- [ ] **1.1 数据库契约增量迁移（零破坏扩展 3 个可空字段）**
  * 更新 [contracts/mysql_schema.sql](file:///d:/淮大/大四/项目工程实训/contracts/mysql_schema.sql) 中 `ods_competitor_prices`，新增：
    * `list_price_amount DECIMAL(12,2) NULL COMMENT '划线原价|原币，非负'`
    * `discount_rate DECIMAL(6,4) NULL COMMENT '折扣率|0–1，如 0.2000 表示 8 折'`
    * `promo_tag VARCHAR(128) NULL COMMENT '营销标签|Coupon/Deal/Prime 等'`
  * 新增幂等迁移脚本 `backend-fastapi/scripts/migrate_p1_competitor.py` 对本地运行中的 MySQL 执行 `ALTER TABLE`（不清空既有数据）。
  * 同步更新 [entities.py](file:///d:/淮大/大四/项目工程实训/backend-fastapi/app/models/entities.py) 和 [api_schemas.py](file:///d:/淮大/大四/项目工程实训/backend-fastapi/app/schemas/api_schemas.py)（`CompetitorPriceItem` 增补上述字段 + 新增 `CompetitorSummary` / `CompetitorSyncResponse`）。
- [ ] **1.2 编写异步采集服务 `backend-fastapi/app/services/competitor_service.py`**
  * **汇率转换模块**：调用免费免 Key 的 `open.er-api.com` 拉取最新汇率并做内存 TTL 缓存（如 6 小时），严格满足表约束 `converted_amount = ROUND(price_amount * fx_rate, 2)`。
  * **三层采集适配器（禁止前端实时裸爬亚马逊官网）**：
    1. `SerpApiAmazonAdapter`（优先）：调用 Amazon Search/Product API，提取现价、划线价、Coupon/Deal 标签、`https://www.amazon.com/dp/{ASIN}` 链接；
    2. `RainforestAdapter`（备选）：结构化返回同上字段；
    3. `ShopifyPublicJsonAdapter`（零成本兜底）：抓取配置好的出海 3C 品牌独立站公开 `/products.json`，自带 `price`、`compare_at_price`（自动算折扣率）和真实商品 URL。
  * **容错与快照保底**：若某次外部请求超时或额度耗尽，记录日志并保留上次数据库快照，**绝不清空旧数据或报错阻塞前端**。
  * 维护一份轻量监控清单配置 `backend-fastapi/app/core/competitor_watchlist.json`（绑定 `sku_id` → 搜索关键词 / 目标 ASIN / 独立站域名）。
- [ ] **1.3 新增路由 `backend-fastapi/app/api/routes/competitors.py`**（注册至 [router.py](file:///d:/淮大/大四/项目工程实训/backend-fastapi/app/api/router.py)）
  * `GET /api/v1/competitors`：支持按 `sku_id`、`only_promo`、`data_source` 筛选，返回每组竞品最新快照与近期降价对比。
  * `GET /api/v1/competitors/summary`：返回给总览页卡片用的聚合指标（监控竞品总数、低于我方参考价的威胁数、含促销活动竞品数、最近同步时间）。
  * `POST /api/v1/competitors/sync`：后台异步（`BackgroundTasks`）或可控限量同步写入 `ods_competitor_prices`（`data_source='collector_fact'`），返回同步状态。
  * 同步更新 [dashboard.py](file:///d:/淮大/大四/项目工程实训/backend-fastapi/app/api/routes/dashboard.py) 或由前端并行请求 `/competitors/summary`。
- [ ] **1.4 前端改造（总览入口卡片 + 独立监控页）**
  * 更新 [frontend-vue/src/types/api.ts](file:///d:/淮大/大四/项目工程实训/frontend-vue/src/types/api.ts)、[client.ts](file:///d:/淮大/大四/项目工程实训/frontend-vue/src/api/client.ts) 与 [router/index.ts](file:///d:/淮大/大四/项目工程实训/frontend-vue/src/router/index.ts)（新增 `/competitors` 路由）。
  * 修改 [OverviewView.vue](file:///d:/淮大/大四/项目工程实训/frontend-vue/src/views/OverviewView.vue)：新增 **「竞品价格与促销监控」摘要卡片**（展示竞品数 / 低价威胁 / 促销异动 / 最新采集时间），点击整卡或按钮跳转 `/competitors`。
  * 新建 `frontend-vue/src/views/CompetitorMonitorView.vue`：
    * 顶部：筛选栏 + 「立即同步最新竞品」按钮（带加载态与最近采集时间提示）；
    * 中部：我方参考价 vs 竞品 USD 折算价对比柱状图（ECharts）；
    * 下部：竞品明细表格（含 `sku_id` 关联、竞品名、原币价格与汇率折算 USD、划线原价、折扣率徽章、`promo_tag` 促销标签、**可点击 `target="_blank" rel="noopener"` 直达核验链接**、数据来源标签 `collector_fact` / `mock_seed`）。
- [ ] **1.5 导出契约 & 提交里程碑**：运行 `scripts/export_openapi.py` 同步 `openapi.json`，提交并打标签 `git tag v1-competitor-live`。

#### 验收标准
* 总览页可以看到实时竞品摘要卡片，点击顺利跳转 `/competitors`；
* `/competitors` 页面能正确显示现价、划线价、促销标签及真实来源标识；点击商品链接能在新标签页正常打开核对；
* 断开外网或清空 API Key 时点击同步，系统能优雅兜底或报错提示，旧快照不丢失。

---

### Phase 2：真 LLM Function Calling 副驾驶 + 人工审核兜底增强（预计 1–2 天）

#### 目标
将副驾驶从关键词模板模式升级为 **OpenAI 兼容多轮 Tool Calling 受控智能体**，同时把前端工单看板的 **Human-in-the-Loop（人工确认/驳回/改写）** 做成可实际填写理由并审计追责的闭环。

#### 任务清单
- [ ] **2.1 注册 6 个标准受控工具 Schema**（修改 [copilot_service.py](file:///d:/淮大/大四/项目工程实训/backend-fastapi/app/services/copilot_service.py)）
  * 原有 5 个：`query_sku_overview`、`query_recent_alerts`、`query_defect_breakdown`、`query_demand_forecast`、`create_action_ticket`；
  * **新增第 6 个**：`query_competitor_intel(sku_id?: str, only_promo?: bool)`，调用 Phase 1 的竞品服务，让 AI 在归因与问答时能主动引用最新竞品售价、折扣率与促销标。
  * **安全红线**：`create_action_ticket` 在对话中默认**只生成工单草稿（`suggested_ticket_payload`）**供前端用户点击确认后才落库，严禁大模型静默自动建单或编造不存在的 `sku_id`。
- [ ] **2.2 实现 OpenAI 兼容多轮 Tool Calling 客户端**
  * 新建 `backend-fastapi/app/services/llm_client.py`：使用已安装的 `httpx` 调用 `{LLM_API_BASE_URL}/chat/completions`（带超时控制与结构化日志）。
  * 在 `copilot_service.py` 中实现闭环调度：
    * 若 `.env` 已配置完整 `LLM_API_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` → 进入 `mode="llm_tool_grounded"`，执行最多 **3 轮** Tool Calling，将每次真实工具返回的 JSON 组装成前端可展示的 `citations` 溯源卡片；
    * System Prompt 强制约束：**“所有数字、日期、比率、竞品价必须 100% 来自工具返回值；工具返回为空时明确回答‘暂无数据’，严禁编造”**；
    * 若未配置 Key、额度耗尽或请求超时 → **自动平滑降级**至原有 `mode="rule_tool_grounded"` 规则引擎，并在响应中标注 `mode` 便于前端透明提示。
- [ ] **2.3 强化前端人工审核与干预弹窗**（修改 [TicketsKanbanView.vue](file:///d:/淮大/大四/项目工程实训/frontend-vue/src/views/TicketsKanbanView.vue)）
  * **确认 / 驳回弹窗**：不再使用写死的备注字符串，点击「人工确认」或「驳回」弹出输入框，支持运营填写具体复核意见（如“核实为恶意差评攻击，无需抽检外箱”），写入 `confirmation_note` 与 `human_confirmed_at`。
  * **编辑整改方案弹窗**：支持运营直接改写 AI 生成的 `recommended_action`、调整 `priority`（高/中/低）、改派 `owner_role`（供应链/运营/客服/品控），调用现有 `PATCH /api/v1/tickets/{ticket_id}`。
  * **溯源标识**：在工单卡片上清晰区分 `agent_action`（AI 建议并保留原始 `agent_suggestion` 只读对比）与 `manual_action`（人工新建）。
- [ ] **2.4 幻觉与功能自测**
  * 用 10–15 个典型问题实测副驾驶（含“查询不存在的 SKU”“某 SKU 缺库存/缺预测”“问竞品促销对比”“问高风险 Top 3”），逐一核对数字与页面图表是否 100% 一致。
  * 提交并打标签 `git tag v2-llm-hitl`。

#### 验收标准
* 配好任意 OpenAI 兼容 Key 后，`POST /api/v1/copilot/chat` 返回 `mode: "llm_tool_grounded"`，且工具调用列表与溯源卡片准确；
* 故意填错 Key 时，系统不报 500，自动降级为 `rule_tool_grounded`；
* 在工单看板可输入自定义理由驳回 AI 工单，也可改写整改措施并刷新保留。

---

### Phase 3：PyTorch 双模型真训练 + BYOD 卖家报表上传重训（预计 3–4 天）

#### 目标
彻底替换规则归因与模拟预测：用真实公开集把 **ABSA 缺陷分类模型（ONNX）** 和 **多变量分位数时序预测模型（经 Olist 真实交易验证）** 跑通，并上线 **BYOD 卖家经营/库存 CSV 上传 + 本地触发重训** 闭环。

#### 环境隔离策略（零 C 盘增量）
* **训练侧（`ml-pytorch/`）**：直接调用本机已预装 PyTorch / Transformers / LightGBM / ONNX 的全局 Python 3.12（模型缓存已指向 `D:\ai_cache\*`）。
* **推理侧（`backend-fastapi/.venv`）**：仅补装轻量推理与上传包：
  ```powershell
  d:\淮大\大四\项目工程实训\backend-fastapi\.venv\Scripts\pip.exe install onnxruntime tokenizers python-multipart
  ```

#### 子任务 A：ABSA 细粒度缺陷归因模型（`ml-pytorch/absa/`）
- [ ] **3A.1 准备真实语料**：
  * 从 `Amazon Reviews'23`（`Cell_Phones_and_Accessories`）流式切片出 2022–2023 头部 3C 评论写入 `data/raw/`；
  * 混入 Phase 1 已采集的 **2026 年新鲜亚马逊评论**（若有），补足新产品词汇（如 GaN、Qi2、磁吸等）。
- [ ] **3A.2 单兵高效半自动标注**：
  * 写脚本 `ml-pytorch/absa/llm_prelabel.py`：调用 OpenAI 兼容大模型 API 对 1200–1500 条以 1–3 星为主、兼顾 4–5 星的真实评论批量打标（严格输出 8 类 `defect_label` + `sentiment` + `risk_level` JSON），作为训练集；
  * 你自己**人工精审 150–200 条**保存为 `data/processed/absa_gold_eval.csv`，作为**独立黄金验证/测试集**（绝不混入训练集）。
- [ ] **3A.3 多模型对比训练与 ONNX 导出**：
  * **基线 1**：关键词规则匹配（复现 `mock-rules-1.0.0`）；
  * **基线 2**：`TF-IDF + LogisticRegression`；
  * **PyTorch 主模型**：微调轻量 `sentence-transformers/all-MiniLM-L6-v2`（或 `distilbert-base-uncased`）+ 双任务头（8 类 `defect_label` + 3 类 `sentiment`，类别加权 CrossEntropyLoss 缓解少数类如 `heating_safety` 不平衡）；*若本地 CPU 偏慢，可将脚本丢至 Colab/Kaggle 免费 GPU 跑 1–2 分钟再下载权重*。
  * 输出指标报告（Precision / Recall / **Macro-F1** / 8 类混淆矩阵图）存入 `ml-pytorch/artifacts/absa/`。
  * 导出 `absa_model.onnx` + `tokenizer.json` + `label_map.json`。
- [ ] **3A.4 后端接入在线推理 & 批量回写**
  * 新增 `backend-fastapi/app/services/ml_inference_service.py`（懒加载 `onnxruntime.InferenceSession`）。
  * 新增路由 `POST /api/v1/ml/analyze-review`（支持单条英文评论实时返回 `defect_label`、`sentiment`、`risk_level`、`confidence`）。
  * 运行一次性脚本 `ml-pytorch/absa/batch_infer_to_mysql.py`，将 MySQL `ods_reviews` 中的真实评论推理写入 `ml_review_defects`（`attribution_source='model_prediction'`、`data_source='review_analysis'`）。

#### 子任务 B：多变量时序销量预测（Olist 验证 + BYOD 实战重训）
- [ ] **3B.1 算法台架验证（`ml-pytorch/forecast/validate_olist.py`）**
  * 下载 Kaggle 免费 **Olist 巴西真实电商数据集** 放入 `data/raw/olist/`，按 `商品/品类 × 日期` 聚合成真实日销量、均价、运费、日均评分、差评率特征（严格按时间切分训练/测试集，防未来泄漏）。
  * 训练并横向对比 3 个模型，输出 **MAE / RMSE / sMAPE / 80% 区间覆盖率（PICP）**：
    1. `7 日移动平均`（传统卖家经验基线）；
    2. `LightGBM`（表格时序强基线）；
    3. **PyTorch `LSTM/GRU + Attention` + 多分位数回归头（Pinball Loss，$q \in \{0.1, 0.5, 0.9\}$）**（主模型，直接多步输出未来 14 天，推理后执行非负截断与 $q_{0.1} \le q_{0.5} \le q_{0.9}$ 单调修正，100% 满足 `ck_forecast`）。
  * 将验证对比图与指标 JSON 存入 `ml-pytorch/artifacts/forecast/`（*注意：Olist 模型仅用于证明算法架构有效，其权重不直接拿去预测 2026 商品*）。
- [ ] **3B.2 上线 BYOD 卖家报表导入接口**
  * 在 `data/templates/` 生成两份标准模板（对照亚马逊 Seller Central `Business Report` 与 `FBA Inventory`）：
    * `seller_sales_template.csv`：`sku_id, metric_date, actual_sales_units, unit_price`（可选带评分区间，否则后端自动关联外部 `ods_reviews` 差评率）；
    * `seller_inventory_template.csv`：`sku_id, snapshot_at, on_hand_units, reserved_units, inbound_units, inbound_eta_date, lead_time_days, safety_stock_units`。
  * 新增路由 `backend-fastapi/app/api/routes/ingest.py`：
    * `GET /api/v1/ingest/seller-csv/template`（下载标准 CSV 模板）；
    * `POST /api/v1/ingest/seller-csv`（校验表头、非负约束、日期格式，幂等写入 `dws_sku_daily_metrics`（`data_source='seller_join'`）和 `biz_inventory_snapshot`（`data_source='seller_inventory_fact'`））。
- [ ] **3B.3 上线本地轻量在线重训接口**
  * 编写可复用训练函数 `ml-pytorch/forecast/retrain_from_mysql.py`：读取 `seller_join` 近期真实销量（建议 ≥ 30–90 天）并 left join 外部最新 `negative_rate`、`avg_rating` 作为协变量，在本地 CPU 现场训练轻量 `GRU/LSTM + Attention` 分位数模型（预计耗时十几秒至 1 分钟），把预测结果写入 `ml_demand_forecast`（`data_source='model_prediction'`、**`target_type='actual_sales_units'`**）。
  * 新增路由 `POST /api/v1/ml/retrain-forecast`：触发上述重训并返回最新 `model_version`、训练集 MAE/sMAPE 及更新的 SKU 数。
  * *(同步准备一份标注清晰的 90 天仿真测试 CSV 放在 `data/templates/`，方便没有真实店铺的演示者也能 1 分钟体验完整 BYOD 上传重训流程。)*
- [ ] **3B.4 前端预测台升级**（修改 [ForecastReplenishmentView.vue](file:///d:/淮大/大四/项目工程实训/frontend-vue/src/views/ForecastReplenishmentView.vue)）
  * 新增 **「导入经营/库存报表（BYOD）」** 弹窗（含模板下载、拖拽上传、字段校验结果回显）与 **「重训 14 天预测模型」** 按钮；
  * 当某 SKU 仅存外部评论、尚未上传内部销量 CSV 时，清晰提示“待上传卖家销量报表以启用真实补货预测”，不拿评论数伪造件数。
- [ ] **3B.5 提交里程碑**：`git tag v3-ml-byod`。

#### 验收标准
* 调用 `POST /api/v1/ml/analyze-review` 能用 ONNX 毫秒级返回准确缺陷标签与置信度；
* `ml-pytorch/artifacts/` 下有完整的 ABSA（Macro-F1/混淆矩阵）与 Olist 时序预测（MAE/RMSE/PICP）基线对比实验记录；
* 前端上传一份 90 天经营 CSV 并点击重训后，`ml_demand_forecast` 新增 `data_source='model_prediction'` + `target_type='actual_sales_units'` 记录，图表和补货建议自动切换为新结果。

---

### Phase 4：Docker 简化版 Lambda 批流合体与验收（预计 2–3 天）

#### 目标
在 Docker Desktop（WSL 2，数据已迁至 D 盘）内完成 **HDFS + Spark 批处理 + KRaft Kafka + Spark Structured Streaming** 全链路合体，适配 16 GB 内存弹性运行模式，完成最终端到端验收。

#### 任务清单
- [ ] **4.1 编写容器编排 `infra/docker-compose.yml`（双 Profile 省内存设计）**
  * **核心常驻组（`realtime`）**：
    * `kafka`（单节点 KRaft 模式，无 ZooKeeper，省内存）；
    * `spark-streaming`（轻量容器执行 `spark_streaming_alerts.py`）；
    * 宿主机已有的 `MySQL 8`（容器通过 `host.docker.internal:3306` 连接，省去重复起 MySQL 容器的内存）或可选容器化 MySQL；
    * 可选容器化 `backend-fastapi` / `frontend-vue`（或开发调试时宿主机直跑）。
  * **离线批处理组（`batch`）**：
    * `hdfs-namenode` + `hdfs-datanode`（单节点伪分布式 HDFS，仅在跑离线清洗和特征工程时拉起，写完 Parquet 与 MySQL 后可 `docker compose --profile batch stop` 释放约 3–4 GB 内存！）。
  * 所有持久化 Volume 均映射到 **D 盘**。
- [ ] **4.2 编写离线批处理 `batch-spark/spark_batch_features.py`**
  * 读取 HDFS Raw 层历史数据（融合 `ods_reviews` 评论与 `seller_join` 经营数据）；
  * 计算按 `sku_id × metric_date` 的日评论数、差评率、7d/14d 滑动平均评分与差评率变化斜率 `negative_rate_delta_7d`；
  * 输出 Parquet 特征宽表至 HDFS Clean/Feature 层，并幂等写入 MySQL `dws_sku_daily_metrics`（`derived_review` 或 `seller_join`）。
- [ ] **4.3 编写双模式实时流采集与预警（`collector-stream/`）**
  * `kafka_producer.py`：
    * **实时模式**：定期将 Phase 1 拉回的 **2026 年最新亚马逊评论**推送到 Kafka `amazon_reviews_stream` Topic；
    * **危机回放演练模式**：支持 `--inject-crisis <sku_id>` 参数，一键向指定 SKU 推送浓缩版“包装破损/无法充电”1 星差评流，用于验证与演示。
  * `spark_streaming_alerts.py`：
    * 从 Kafka 消费事件，按 **15 分钟 / 1 小时滑动窗口** 计算差评率；
    * 当满足 `NEG_RATE_V1`（窗口评论数达最小门槛且差评率超阈值，如 `> 0.60`，可结合批处理 `negative_rate_14d` 基线过滤冷门误报）时：
      1. 幂等生成 SHA-256 `alert_id` 写入 MySQL `dws_realtime_alerts`；
      2. 将触发评论写入 `ods_reviews` 并建立 `rel_alert_reviews` 证据关联；
      3. 调用 `POST http://host.docker.internal:8000/api/v1/ml/analyze-review` 完成实时 ABSA 打标写入 `ml_review_defects`。
- [ ] **4.4 全链路压测与 3 大剧本端到端验收**
  * **剧本 1（实时商情止损闭环）**：运行 `--inject-crisis SIM-002` → Kafka → Spark Streaming 写入告警 & 调用 ONNX 归因 → 预警雷达弹窗 → 点击「AI 根因诊断」（LLM 调用 6 工具含竞品价格）→ 一键生成工单 → 人工填写理由确认/驳回并改写执行。
  * **剧本 2（BYOD 真实预测补货闭环）**：在 `/forecasts` 下载模板 → 上传 90 天经营/库存 CSV → 点击触发本地 PyTorch 重训 → 图表自动切为 `actual_sales_units` 80% 置信区间并更新建议补货量。
  * **剧本 3（实时竞品核验闭环）**：总览点竞品卡片 → `/competitors` 触发同步 → 核对现价/划线价/促销标签 → 点击 `product_url` 跳转真实商品页人工核验。
- [ ] **4.5 最终收尾**：清理无效临时文件，更新 `README.md` 启动指南，提交并打标签 `git tag v4-lambda-final`。

#### 验收标准
* 16 GB 内存主机在 `realtime` 常驻模式下流畅运行（无 OOM / 卡死）；
* `batch` 离线任务能正常写入 HDFS Parquet 与 MySQL `dws_sku_daily_metrics`；
* 3 大商业闭环剧本全部一次跑通，无控制台报错、无数字幻觉、无假数据冒充真数据。

---

## 四、 开发过程防踩坑备忘录

1. **严格遵守数据库 `CHECK` 约束**：
   * `ml_demand_forecast` 在 `data_source='model_prediction'` 时，`target_type` 只能写 `'actual_sales_units'` 或 `'review_demand_proxy'`，不能写 `'simulated_sales_units'`；且必须满足 `0 <= lower_bound <= predicted_value <= upper_bound` 及 `horizon_day = DATEDIFF(forecast_date, generated_at)`。
   * `biz_action_tickets` 中 `agent_suggestion` 与 `agent_model_version` 必须同时为空或同时非空。
   * `ods_competitor_prices` 若 `fx_rate` 非空，必须满足 `converted_amount = ROUND(price_amount * fx_rate, 2)`。
2. **绝不让外部 API 故障拖垮系统**：竞品 API 配额用尽 → 保留旧快照并支持独立站 `/products.json` 兜底；LLM API 超时/缺 Key → 自动降级 `rule_tool_grounded`。
3. **坚持先小步验证再全量跑**：ABSA 模型先用 200 条跑通训练和 ONNX 导出链路，再放大到 1500 条；Docker 镜像先确保 D 盘存储正常，再逐个拉起服务观察内存占用。
4. **C 盘保护检查**：每阶段完成后顺手用 `Get-PSDrive C, D` 留意空间，及时清理无用构建缓存（`docker builder prune`）。
