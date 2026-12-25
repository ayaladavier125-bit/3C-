CATEGORY_LABELS: dict[str, str] = {
    "wireless_earbuds": "无线耳机",
    "fast_charger": "快充充电器",
    "data_cable": "数据线",
    "power_bank": "充电宝",
    "phone_accessory": "手机配件",
}

DEFECT_LABELS: dict[str, str] = {
    "battery_power": "续航虚标 / 无法充电",
    "connectivity": "蓝牙断连 / 接口接触不良",
    "packaging_damage": "包装破损 / 运输压坏",
    "quality_material": "做工粗糙 / 材质断裂",
    "heating_safety": "发烫 / 安全隐患",
    "logistics_delivery": "物流延误 / 错发漏发",
    "description_mismatch": "宣传与实物不符",
    "positive_praise": "纯正向好评 / 无缺陷",
}

SEVERITY_LABELS: dict[str, str] = {
    "high": "高危",
    "medium": "中危",
    "low": "低危",
}

ALERT_STATUS_LABELS: dict[str, str] = {
    "open": "待响应",
    "acknowledged": "已确认跟进",
    "resolved": "已解决",
}

TICKET_STATUS_LABELS: dict[str, str] = {
    "pending": "待处理",
    "in_progress": "处理中",
    "closed": "已闭环",
}

OWNER_ROLE_LABELS: dict[str, str] = {
    "supply_chain": "供应链团队",
    "operations": "跨境运营",
    "customer_support": "客服售后",
    "quality_assurance": "品控质检",
}

CONFIRMATION_STATUS_LABELS: dict[str, str] = {
    "unreviewed": "待人工确认",
    "confirmed": "已人工确认",
    "rejected": "已驳回",
}
