-- AmazonSellerIntelligence v1.0.0-rc.1. Select an isolated database before sourcing.
SET SESSION time_zone = '+00:00';
SET NAMES utf8mb4 COLLATE utf8mb4_0900_as_cs;

CREATE TABLE IF NOT EXISTS dim_sku (
    sku_id VARCHAR(32) NOT NULL COMMENT '内部分析标识|字符串，种子保留 SIM- 前缀|SIM-002',
    asin CHAR(10) NULL COMMENT '代表性子 ASIN|10 字符，可未知|SIMA000002',
    parent_asin CHAR(10) NOT NULL COMMENT '父 ASIN，默认分析粒度|10 字符，项目单市场|SIMP000002',
    title VARCHAR(255) NOT NULL COMMENT '商品标题|文本|65W USB-C 快充充电器',
    category VARCHAR(40) NOT NULL COMMENT '3C 商品分类|见指标口径|fast_charger',
    brand VARCHAR(100) NULL COMMENT '品牌|文本|S1 Demo',
    reference_price DECIMAL(12,2) NULL COMMENT '参考价格|原币，非负|29.99',
    currency CHAR(3) NULL COMMENT '参考价格币种|ISO 4217|USD',
    image_url VARCHAR(512) NULL COMMENT '商品主图地址|URL|https://example.invalid/sku/002.jpg',
    status VARCHAR(16) NOT NULL DEFAULT 'active' COMMENT '商品状态|active 或 inactive|active',
    data_source VARCHAR(24) NOT NULL COMMENT '记录来源|mock_seed 或 catalog_fact|mock_seed',
    created_at DATETIME(6) NOT NULL COMMENT '记录创建时间|UTC|2026-11-03T00:00:00Z',
    updated_at DATETIME(6) NOT NULL COMMENT '记录更新时间|UTC|2026-11-30T12:00:00Z',
    PRIMARY KEY (sku_id),
    UNIQUE KEY uq_sku_parent (parent_asin),
    KEY idx_sku_category_status (category, status, sku_id),
    CONSTRAINT ck_sku CHECK (status IN ('active','inactive')
        AND data_source IN ('mock_seed','catalog_fact') AND updated_at >= created_at
        AND ((reference_price IS NULL AND currency IS NULL)
          OR (reference_price IS NOT NULL AND reference_price >= 0 AND currency IS NOT NULL)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_cs;

-- Candidate: A/B review pending.
CREATE TABLE IF NOT EXISTS ods_reviews (
    review_id VARCHAR(64) NOT NULL COMMENT '数据接入层稳定评论标识|字符串，种子保留 SIM- 前缀|SIM-R-0001',
    sku_id VARCHAR(32) NOT NULL COMMENT '父体分析标识|字符串|SIM-002',
    asin CHAR(10) NULL COMMENT '评论实际关联子 ASIN|10 字符，可未知|SIMA000002',
    external_review_id VARCHAR(100) NOT NULL COMMENT '来源内评论标识|字符串|SIM-E-0001',
    review_text TEXT NOT NULL COMMENT '评论原文|文本|The box arrived crushed.',
    rating TINYINT UNSIGNED NOT NULL COMMENT '星级评分|1–5 星|1',
    verified_purchase TINYINT UNSIGNED NULL COMMENT '已验证购买标识|0 或 1，未知为 NULL|1',
    reviewed_at DATETIME(6) NOT NULL COMMENT '评论事件时间|UTC|2026-11-30T10:05:00Z',
    ingested_at DATETIME(6) NOT NULL COMMENT '接入时间|UTC|2026-11-30T10:06:00Z',
    data_source VARCHAR(24) NOT NULL COMMENT '记录来源|mock_seed 或 amazon_review_fact|mock_seed',
    PRIMARY KEY (review_id),
    UNIQUE KEY uq_review_source_external (data_source, external_review_id),
    UNIQUE KEY uq_review_sku_id (sku_id, review_id),
    KEY idx_review_sku_time (sku_id, reviewed_at),
    CONSTRAINT fk_review_sku FOREIGN KEY (sku_id) REFERENCES dim_sku(sku_id),
    CONSTRAINT ck_review CHECK (rating BETWEEN 1 AND 5 AND verified_purchase IN (0,1)
        AND ingested_at >= reviewed_at AND data_source IN ('mock_seed','amazon_review_fact'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_cs;

CREATE TABLE IF NOT EXISTS dws_sku_daily_metrics (
    sku_id VARCHAR(32) NOT NULL COMMENT '父体分析标识|字符串|SIM-002',
    metric_date DATE NOT NULL COMMENT '经营统计日|UTC 自然日|2026-11-30',
    review_count INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '日有效评论数量和评论热度代理|条|6',
    negative_review_count INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '日差评数量|条，评分门槛见指标口径|5',
    avg_rating DECIMAL(5,3) NULL COMMENT '日平均评分|1–5 星|1.667',
    negative_rate DECIMAL(9,6) NULL COMMENT '日差评率|0–1|0.833333',
    review_count_7d BIGINT UNSIGNED NULL COMMENT '近 7 日评论总量|条，完整日历窗|30',
    negative_review_count_7d BIGINT UNSIGNED NULL COMMENT '近 7 日差评总量|条，完整日历窗|5',
    avg_rating_7d DECIMAL(5,3) NULL COMMENT '近 7 日评论加权平均评分|1–5 星|4.167',
    negative_rate_7d DECIMAL(9,6) NULL COMMENT '近 7 日差评率|0–1|0.166667',
    review_count_14d BIGINT UNSIGNED NULL COMMENT '近 14 日评论总量|条，完整日历窗|58',
    negative_review_count_14d BIGINT UNSIGNED NULL COMMENT '近 14 日差评总量|条，完整日历窗|5',
    avg_rating_14d DECIMAL(5,3) NULL COMMENT '近 14 日评论加权平均评分|1–5 星|4.310',
    negative_rate_14d DECIMAL(9,6) NULL COMMENT '近 14 日差评率|0–1|0.086207',
    negative_rate_delta_7d DECIMAL(9,6) NULL COMMENT '最近与前一个 7 日差评率之差|−1 至 1|0.166667',
    actual_sales_units INT UNSIGNED NULL COMMENT '真实销量|件，仅 seller_join 来源|NULL',
    simulated_sales_units INT UNSIGNED NULL COMMENT '模拟销量历史|件，仅 mock_seed 来源|18',
    data_source VARCHAR(24) NOT NULL COMMENT '记录来源|mock_seed、derived_review 或 seller_join|mock_seed',
    computed_at DATETIME(6) NOT NULL COMMENT '统计生成时间|UTC|2026-12-01T00:00:00Z',
    PRIMARY KEY (sku_id, metric_date, data_source),
    KEY idx_daily_date (data_source, metric_date, sku_id),
    CONSTRAINT fk_daily_sku FOREIGN KEY (sku_id) REFERENCES dim_sku(sku_id),
    CONSTRAINT ck_daily_values CHECK (negative_review_count <= review_count
        AND ((review_count = 0 AND avg_rating IS NULL AND negative_rate IS NULL)
          OR (review_count > 0 AND avg_rating IS NOT NULL AND avg_rating BETWEEN 1 AND 5
              AND negative_rate IS NOT NULL AND negative_rate BETWEEN 0 AND 1))
        AND computed_at >= metric_date),
    CONSTRAINT ck_daily_7d CHECK (
        (review_count_7d IS NULL AND negative_review_count_7d IS NULL AND avg_rating_7d IS NULL AND negative_rate_7d IS NULL)
        OR (review_count_7d IS NOT NULL AND negative_review_count_7d IS NOT NULL
            AND review_count_7d >= review_count AND negative_review_count_7d >= negative_review_count
            AND negative_review_count_7d <= review_count_7d
            AND ((review_count_7d = 0 AND avg_rating_7d IS NULL AND negative_rate_7d IS NULL)
              OR (review_count_7d > 0 AND avg_rating_7d IS NOT NULL AND avg_rating_7d BETWEEN 1 AND 5
                  AND negative_rate_7d IS NOT NULL AND negative_rate_7d BETWEEN 0 AND 1)))),
    CONSTRAINT ck_daily_14d CHECK (
        (review_count_14d IS NULL AND negative_review_count_14d IS NULL AND avg_rating_14d IS NULL AND negative_rate_14d IS NULL)
        OR (review_count_14d IS NOT NULL AND negative_review_count_14d IS NOT NULL
            AND review_count_7d IS NOT NULL AND review_count_14d >= review_count_7d
            AND negative_review_count_14d >= negative_review_count_7d
            AND negative_review_count_14d <= review_count_14d
            AND ((review_count_14d = 0 AND avg_rating_14d IS NULL AND negative_rate_14d IS NULL)
              OR (review_count_14d > 0 AND avg_rating_14d IS NOT NULL AND avg_rating_14d BETWEEN 1 AND 5
                  AND negative_rate_14d IS NOT NULL AND negative_rate_14d BETWEEN 0 AND 1)))
        AND (negative_rate_delta_7d IS NULL OR (negative_rate_7d IS NOT NULL
             AND review_count_14d > review_count_7d AND negative_rate_delta_7d BETWEEN -1 AND 1))),
    CONSTRAINT ck_daily_source CHECK (data_source IN ('mock_seed','derived_review','seller_join')
        AND (actual_sales_units IS NULL OR data_source = 'seller_join')
        AND (simulated_sales_units IS NULL OR data_source = 'mock_seed'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_cs;

CREATE TABLE IF NOT EXISTS dws_realtime_alerts (
    alert_id CHAR(64) NOT NULL COMMENT '稳定告警键，标准字段的 SHA-256|64 个小写十六进制字符|见设计文档的完整键和原文',
    sku_id VARCHAR(32) NOT NULL COMMENT '父体分析标识|字符串|SIM-002',
    alert_type VARCHAR(40) NOT NULL COMMENT '告警类型|neg_review_spike 等|neg_review_spike',
    severity VARCHAR(16) NOT NULL COMMENT '告警等级|low、medium、high|high',
    rule_code VARCHAR(64) NOT NULL COMMENT '版本化触发规则|字符串|NEG_RATE_V1',
    window_start_at DATETIME(6) NOT NULL COMMENT '窗口开始，含边界|UTC|2026-11-30T10:00:00Z',
    window_end_at DATETIME(6) NOT NULL COMMENT '窗口结束，排除边界|UTC|2026-11-30T11:00:00Z',
    triggered_at DATETIME(6) NOT NULL COMMENT '首次触发时间|UTC|2026-11-30T11:00:00Z',
    metric_name VARCHAR(40) NOT NULL COMMENT '触发统计指标|见指标口径|negative_rate',
    metric_value DECIMAL(16,6) NOT NULL COMMENT '触发统计值|与 metric_name 同单位|0.833333',
    threshold_value DECIMAL(16,6) NOT NULL COMMENT '触发门槛|与 metric_name 同单位|0.600000',
    review_count INT UNSIGNED NULL COMMENT '窗口评论总量|条，非评论规则可空|6',
    negative_review_count INT UNSIGNED NULL COMMENT '窗口差评数量|条，非评论规则可空|5',
    status VARCHAR(16) NOT NULL DEFAULT 'open' COMMENT '处理状态|open、acknowledged、resolved|acknowledged',
    status_updated_at DATETIME(6) NULL COMMENT '核心 B 最近一次状态流转时间|UTC，尚未流转为空|2026-11-30T11:15:00Z',
    data_source VARCHAR(24) NOT NULL COMMENT '事件来源|mock_seed、stream_live 或 stream_replay|mock_seed',
    PRIMARY KEY (alert_id),
    UNIQUE KEY uq_alert_window (sku_id, data_source, alert_type, rule_code, window_start_at, window_end_at),
    UNIQUE KEY uq_alert_sku_id (sku_id, alert_id),
    KEY idx_alert_status_time (data_source, status, triggered_at),
    KEY idx_alert_latest (data_source, triggered_at),
    CONSTRAINT fk_alert_sku FOREIGN KEY (sku_id) REFERENCES dim_sku(sku_id),
    CONSTRAINT ck_alert CHECK (window_start_at < window_end_at AND triggered_at >= window_end_at
        AND severity IN ('low','medium','high') AND status IN ('open','acknowledged','resolved')
        AND data_source IN ('mock_seed','stream_live','stream_replay')
        AND metric_value >= 0 AND threshold_value >= 0
        AND (metric_name <> 'negative_rate' OR (metric_value <= 1 AND threshold_value <= 1))
        AND ((review_count IS NULL AND negative_review_count IS NULL)
          OR (review_count IS NOT NULL AND negative_review_count IS NOT NULL AND negative_review_count <= review_count))
        AND (status = 'open' OR status_updated_at IS NOT NULL)
        AND (status_updated_at IS NULL OR status_updated_at >= triggered_at))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_cs;

CREATE TABLE IF NOT EXISTS ml_demand_forecast (
    sku_id VARCHAR(32) NOT NULL COMMENT '父体分析标识|字符串|SIM-001',
    generated_at DATETIME(6) NOT NULL COMMENT '预测生成批次时间|UTC|2026-11-30T12:00:00Z',
    forecast_date DATE NOT NULL COMMENT '预测目标日期|UTC 自然日|2026-12-01',
    horizon_day TINYINT UNSIGNED NOT NULL COMMENT '生成日到目标日的日历天差|1–14 天|1',
    target_type VARCHAR(32) NOT NULL COMMENT '预测目标|评论热度代理、模拟销量或卖家销量预测|simulated_sales_units',
    predicted_value DECIMAL(14,3) NOT NULL COMMENT '点预测|条或件，取决于目标类型|30.000',
    lower_bound DECIMAL(14,3) NULL COMMENT '预测区间下界|与点预测同单位|26.000',
    upper_bound DECIMAL(14,3) NULL COMMENT '预测区间上界|与点预测同单位|35.000',
    model_version VARCHAR(64) NOT NULL COMMENT '预测器版本|字符串|mock-forecast-1.0.0',
    data_source VARCHAR(24) NOT NULL COMMENT '结果来源|mock_seed 或 model_prediction|mock_seed',
    PRIMARY KEY (sku_id, data_source, model_version, target_type, generated_at, forecast_date),
    KEY idx_forecast_batch (sku_id, data_source, target_type, generated_at, model_version, forecast_date),
    CONSTRAINT fk_forecast_sku FOREIGN KEY (sku_id) REFERENCES dim_sku(sku_id),
    CONSTRAINT ck_forecast CHECK (horizon_day BETWEEN 1 AND 14
        AND horizon_day = DATEDIFF(forecast_date, generated_at)
        AND predicted_value >= 0
        AND ((lower_bound IS NULL AND upper_bound IS NULL)
          OR (lower_bound IS NOT NULL AND upper_bound IS NOT NULL
              AND lower_bound BETWEEN 0 AND predicted_value AND upper_bound >= predicted_value))
        AND ((data_source = 'mock_seed' AND target_type IN ('simulated_sales_units','review_demand_proxy'))
          OR (data_source = 'model_prediction' AND target_type IN ('review_demand_proxy','actual_sales_units'))))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_cs;

CREATE TABLE IF NOT EXISTS ml_review_defects (
    review_id VARCHAR(64) NOT NULL COMMENT '已归因的评论标识|字符串|SIM-R-0001',
    sku_id VARCHAR(32) NOT NULL COMMENT '同一评论的父体分析标识|字符串|SIM-002',
    sentiment VARCHAR(16) NOT NULL COMMENT '情感分类|positive、neutral、negative|negative',
    defect_label VARCHAR(40) NOT NULL COMMENT '主缺陷标签，临时版本|见指标口径，可版本化扩展|packaging_damage',
    risk_level VARCHAR(16) NOT NULL COMMENT '单评论风险等级，临时口径|low、medium、high|high',
    confidence DECIMAL(9,6) NULL COMMENT '来源提供的置信度|0–1，人工和无评分规则可空|0.950000',
    attribution_source VARCHAR(24) NOT NULL COMMENT '归因方式|human_annotation、weak_supervision、rule_based、model_prediction|rule_based',
    model_version VARCHAR(64) NOT NULL COMMENT '模型、规则或标注版本|字符串|mock-rules-1.0.0',
    inferred_at DATETIME(6) NOT NULL COMMENT '推理或标注完成时间|UTC|2026-11-30T10:06:00Z',
    data_source VARCHAR(24) NOT NULL COMMENT '记录背景来源|mock_seed 或 review_analysis|mock_seed',
    PRIMARY KEY (review_id, data_source, attribution_source, model_version),
    KEY idx_defect_sku_review (sku_id, review_id),
    KEY idx_defect_rollup (sku_id, data_source, defect_label, inferred_at),
    CONSTRAINT fk_defect_review FOREIGN KEY (sku_id, review_id) REFERENCES ods_reviews(sku_id, review_id),
    CONSTRAINT ck_defect CHECK (sentiment IN ('positive','neutral','negative')
        AND risk_level IN ('low','medium','high') AND data_source IN ('mock_seed','review_analysis')
        AND attribution_source IN ('human_annotation','weak_supervision','rule_based','model_prediction')
        AND (confidence IS NULL OR confidence BETWEEN 0 AND 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_cs;

CREATE TABLE IF NOT EXISTS ods_competitor_prices (
    sku_id VARCHAR(32) NOT NULL COMMENT '关联自有商品分析标识|字符串|SIM-002',
    competitor_id VARCHAR(64) NOT NULL COMMENT '站点内竞品稳定标识|字符串|SIM-C-001',
    competitor_name VARCHAR(255) NOT NULL COMMENT '竞品名称|文本|Demo Charge A',
    source_site VARCHAR(64) NOT NULL COMMENT '来源站点代号|字符串|demo_shop',
    product_url VARCHAR(512) NOT NULL COMMENT '竞品商品地址|URL|https://example.invalid/charger-a',
    collected_at DATETIME(6) NOT NULL COMMENT '采集时间|UTC|2026-11-30T09:00:00Z',
    price_amount DECIMAL(12,2) NOT NULL COMMENT '采集到的价格|原币，非负|23.00',
    original_currency CHAR(3) NOT NULL COMMENT '原币|ISO 4217|EUR',
    fx_rate DECIMAL(14,8) NULL COMMENT '一单位原币可换目标币数量|正数，无法换算为空|1.10000000',
    converted_amount DECIMAL(14,2) NULL COMMENT '换算金额|目标币，非负|25.30',
    converted_currency CHAR(3) NULL COMMENT '目标币|ISO 4217|USD',
    list_price_amount DECIMAL(12,2) NULL COMMENT '划线原价|原币，非负',
    discount_rate DECIMAL(6,4) NULL COMMENT '折扣率|0–1，如 0.2000 表示 8 折',
    promo_tag VARCHAR(128) NULL COMMENT '营销标签|Coupon/Deal/Prime 等',
    data_source VARCHAR(24) NOT NULL COMMENT '记录来源|mock_seed 或 collector_fact|mock_seed',
    PRIMARY KEY (sku_id, source_site, competitor_id, data_source, collected_at),
    KEY idx_price_latest (sku_id, data_source, collected_at),
    CONSTRAINT fk_price_sku FOREIGN KEY (sku_id) REFERENCES dim_sku(sku_id),
    CONSTRAINT ck_price CHECK (price_amount >= 0 AND data_source IN ('mock_seed','collector_fact')
        AND (list_price_amount IS NULL OR list_price_amount >= 0)
        AND (discount_rate IS NULL OR discount_rate BETWEEN 0 AND 1)
        AND ((fx_rate IS NULL AND converted_amount IS NULL AND converted_currency IS NULL)
          OR (fx_rate IS NOT NULL AND fx_rate > 0 AND converted_amount IS NOT NULL
              AND converted_amount = ROUND(price_amount * fx_rate, 2) AND converted_currency IS NOT NULL
              AND (original_currency <> converted_currency OR fx_rate = 1))))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_cs;

CREATE TABLE IF NOT EXISTS biz_action_tickets (
    ticket_id VARCHAR(64) NOT NULL COMMENT '工单编号及创建幂等键|字符串，种子保留 SIM- 前缀|SIM-T-001',
    sku_id VARCHAR(32) NOT NULL COMMENT '父体分析标识|字符串|SIM-002',
    alert_id CHAR(64) NULL COMMENT '同商品来源告警|64 字符，允许主动建单|同场景 A 告警 ID',
    issue_description VARCHAR(1024) NOT NULL COMMENT '问题描述|文本|1 小时内出现 5 条包装破损差评',
    recommended_action TEXT NOT NULL COMMENT '当前整改措施|文本|抽检外箱并调整内衬',
    priority VARCHAR(16) NOT NULL COMMENT '工单优先级|low、medium、high|high',
    owner_role VARCHAR(32) NOT NULL COMMENT '责任角色|如 supply_chain、operations|supply_chain',
    status VARCHAR(16) NOT NULL DEFAULT 'pending' COMMENT '工单流程状态|pending、in_progress、closed|in_progress',
    agent_suggestion TEXT NULL COMMENT 'Agent 原始建议|文本|核查同一补货批次和外箱抗压',
    agent_model_version VARCHAR(64) NULL COMMENT 'Agent 生成版本|与原始建议同时提供|mock-agent-fixture-1',
    human_confirmation_status VARCHAR(16) NOT NULL DEFAULT 'unreviewed' COMMENT '人工确认状态|unreviewed、confirmed、rejected|confirmed',
    human_confirmed_at DATETIME(6) NULL COMMENT '人工确认或拒绝时间|UTC|2026-11-30T11:25:00Z',
    confirmation_note VARCHAR(512) NULL COMMENT '人工确认或拒绝记录|文本|同意先抽检',
    created_at DATETIME(6) NOT NULL COMMENT '工单创建时间|UTC|2026-11-30T11:20:00Z',
    updated_at DATETIME(6) NOT NULL COMMENT '工单最后业务更新时间|UTC|2026-11-30T11:25:00Z',
    closed_at DATETIME(6) NULL COMMENT '闭环时间|UTC，未闭环为 NULL|NULL',
    data_source VARCHAR(24) NOT NULL COMMENT '工单来源|mock_seed、agent_action 或 manual_action|mock_seed',
    PRIMARY KEY (ticket_id),
    KEY idx_ticket_alert (sku_id, alert_id),
    KEY idx_ticket_status (data_source, status, updated_at),
    CONSTRAINT fk_ticket_sku FOREIGN KEY (sku_id) REFERENCES dim_sku(sku_id),
    CONSTRAINT fk_ticket_alert FOREIGN KEY (sku_id, alert_id) REFERENCES dws_realtime_alerts(sku_id, alert_id),
    CONSTRAINT ck_ticket CHECK (priority IN ('low','medium','high')
        AND data_source IN ('mock_seed','agent_action','manual_action')
        AND updated_at >= created_at AND status IN ('pending','in_progress','closed')
        AND ((status = 'closed' AND closed_at IS NOT NULL AND closed_at BETWEEN created_at AND updated_at)
          OR (status <> 'closed' AND closed_at IS NULL))
        AND ((agent_suggestion IS NULL AND agent_model_version IS NULL)
          OR (agent_suggestion IS NOT NULL AND agent_model_version IS NOT NULL))
        AND ((human_confirmation_status = 'unreviewed' AND human_confirmed_at IS NULL)
          OR (human_confirmation_status IN ('confirmed','rejected') AND human_confirmed_at IS NOT NULL
              AND human_confirmed_at BETWEEN created_at AND updated_at)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_cs;

-- Candidate: A/B review pending.
CREATE TABLE IF NOT EXISTS rel_alert_reviews (
    alert_id CHAR(64) NOT NULL COMMENT '关联告警|64 个小写十六进制字符|同场景 A 告警 ID',
    review_id VARCHAR(64) NOT NULL COMMENT '原始评论|字符串|SIM-R-0001',
    sku_id VARCHAR(32) NOT NULL COMMENT '告警和评论共有的分析标识|字符串|SIM-002',
    evidence_role VARCHAR(16) NOT NULL COMMENT '评论作为触发贡献或对照背景|trigger 或 context|trigger',
    linked_at DATETIME(6) NOT NULL COMMENT '证据关联时间|UTC|2026-11-30T11:00:00Z',
    data_source VARCHAR(24) NOT NULL COMMENT '关联来源|mock_seed、stream_live 或 stream_replay|mock_seed',
    PRIMARY KEY (alert_id, review_id),
    KEY idx_evidence_sku_alert (sku_id, alert_id),
    KEY idx_evidence_sku_review (sku_id, review_id),
    CONSTRAINT fk_evidence_alert FOREIGN KEY (sku_id, alert_id) REFERENCES dws_realtime_alerts(sku_id, alert_id),
    CONSTRAINT fk_evidence_review FOREIGN KEY (sku_id, review_id) REFERENCES ods_reviews(sku_id, review_id),
    CONSTRAINT ck_evidence CHECK (evidence_role IN ('trigger','context')
        AND data_source IN ('mock_seed','stream_live','stream_replay'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_cs;

-- Candidate: A/B review pending.
CREATE TABLE IF NOT EXISTS biz_inventory_snapshot (
    sku_id VARCHAR(32) NOT NULL COMMENT '父体层聚合分析标识|字符串|SIM-001',
    snapshot_at DATETIME(6) NOT NULL COMMENT '库存快照时间|UTC|2026-11-30T12:00:00Z',
    on_hand_units INT UNSIGNED NOT NULL COMMENT '实物在库|件|108',
    reserved_units INT UNSIGNED NOT NULL COMMENT '在库已预留不可用部分|件|12',
    inbound_units INT UNSIGNED NULL COMMENT '单批在途数量|件|40',
    inbound_eta_date DATE NULL COMMENT '单批在途预计到仓日|UTC 日期|2026-12-09',
    lead_time_days SMALLINT UNSIGNED NULL COMMENT '新订单到仓交期|日历天，正数|7',
    safety_stock_units INT UNSIGNED NULL COMMENT '该场景安全库存输入|件，临时值|30',
    data_source VARCHAR(24) NOT NULL COMMENT '快照来源|mock_seed 或 seller_inventory_fact|mock_seed',
    PRIMARY KEY (sku_id, data_source, snapshot_at),
    CONSTRAINT fk_inventory_sku FOREIGN KEY (sku_id) REFERENCES dim_sku(sku_id),
    CONSTRAINT ck_inventory CHECK (reserved_units <= on_hand_units
        AND (lead_time_days IS NULL OR lead_time_days > 0)
        AND ((inbound_units IS NULL AND inbound_eta_date IS NULL)
          OR (inbound_units = 0 AND inbound_eta_date IS NULL)
          OR (inbound_units IS NOT NULL AND inbound_units > 0 AND inbound_eta_date IS NOT NULL
              AND inbound_eta_date >= DATE(snapshot_at)))
        AND data_source IN ('mock_seed','seller_inventory_fact'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_as_cs;
