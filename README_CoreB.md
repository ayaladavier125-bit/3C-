# 核心 B 全栈开发与本地启动指南（第 1 周交付）

> 视觉风格：**方案 3 — AI 副驾驶协同风**（暖白画布 `#FAF9F6` + 青绿 `#0D9488` / 靛紫 `#6366F1` 双色 + 左侧极简图标栏 + 右侧常驻 FDE Agent 协同面板）

## 目录结构

```text
d:\淮大\大四\项目工程实训\
├── contracts/                  # 核心 A 契约与协作者 1 口径归档
│   ├── mysql_schema.sql        # 10 张表建表契约
│   ├── sample_mysql_seed.sql   # 50 SKU 模拟种子库
│   ├── 3C业务指标口径.md        # 差评率/安全库存/补货量/ROI 口径
│   └── openapi.json            # 自动导出的标准 OpenAPI 3.1 接口规范
├── backend-fastapi/            # FastAPI + SQLAlchemy 2.0 后端工程
│   ├── .env.example
│   ├── openapi.json
│   ├── app/
│   └── scripts/
│       ├── init_db.py          # 一键导入建表与种子 SQL
│       └── export_openapi.py   # 导出 openapi.json
└── frontend-vue/               # Vue 3 + Vite + Tailwind CSS + ECharts 前端驾驶舱
```

---

## 快速启动（3 步跑通）

### 1. 配置本地 MySQL 并一键导入契约与种子库

1. 打开 `backend-fastapi/.env`（若不存在请复制 `backend-fastapi/.env.example` 为 `.env`），填入你的本地 MySQL 密码：
   ```env
   MYSQL_HOST=127.0.0.1
   MYSQL_PORT=3306
   MYSQL_USER=root
   MYSQL_PASSWORD=你的MySQL密码
   MYSQL_DATABASE=amazon_3c_dss
   ```
2. 在 PowerShell 中执行一键导入脚本（将自动导入 10 张表结构与 50 SKU 种子数据）：
   ```powershell
   cd d:\淮大\大四\项目工程实训\backend-fastapi
   .\.venv\Scripts\python.exe scripts\init_db.py
   ```
   *(若你更习惯在 MySQL Workbench 中手动导入，也可直接依次执行 `contracts/mysql_schema.sql` 与 `contracts/sample_mysql_seed.sql`。)*

### 2. 启动 FastAPI 后端服务

```powershell
cd d:\淮大\大四\项目工程实训\backend-fastapi
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
```

* Swagger 在线接口文档：`http://127.0.0.1:8000/docs`
* 数据库健康检查：`http://127.0.0.1:8000/health`

### 3. 启动 Vue 3 驾驶舱前端

```powershell
cd d:\淮大\大四\项目工程实训\frontend-vue
npm run dev
```

* 访问驾驶舱：`http://localhost:5173`

---

## 已实现的核心接口与 5 大页面

| 页面 | 路由 | 后端核心接口 |
| :--- | :--- | :--- |
| 经营总览驾驶舱 | `/` | `GET /api/v1/dashboard/overview`、`GET /api/v1/forecasts/SIM-001` |
| 实时商情预警雷达 | `/alerts` | `GET /api/v1/alerts`、`GET /api/v1/alerts/{id}`、`PATCH /api/v1/alerts/{id}/status` |
| 销量预测与智能补货台 | `/forecasts` | `GET /api/v1/forecasts/replenishment`、`GET /api/v1/forecasts/{sku_id}` |
| AI 经营决策副驾驶 | `/copilot` + 右侧常驻栏 | `GET /api/v1/copilot/tools`、`POST /api/v1/copilot/diagnose-alert/{id}`、`POST /api/v1/copilot/chat` |
| 供应链/运营整改工单看板 | `/tickets` | `GET/POST /api/v1/tickets`、`PATCH/DELETE /api/v1/tickets/{id}` |
