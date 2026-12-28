/**
 * 清洗种子库商品标题中冗余的 "· S1 01" / "· S1 02" 后缀，仅保留简洁中文商品名
 */
export function cleanSkuTitle(title: string | null | undefined): string {
  if (!title) return ''
  return title.replace(/\s*[·•-]\s*S\d+\s*\d+$/i, '').trim()
}

/**
 * 精简缺陷中文标签，仅保留 "/" 前最核心的短词（完整解释用于悬停提示）
 */
export function shortDefectLabel(label: string | null | undefined): string {
  if (!label) return '无缺陷'
  return label.split('/')[0].trim()
}

/**
 * 格式化时间字符串，去除 T 与 UTC 冗余字样，仅留简短月日时分
 */
export function shortTime(iso: string | null | undefined): string {
  if (!iso) return ''
  return iso.replace('T', ' ').slice(5, 16)
}

/**
 * 将工单/预警/补货说明中的研发规则编码与数据库字段名转换为卖家可读中文表述
 */
export function humanizeIssueText(text: string | null | undefined): string {
  if (!text) return ''
  return text
    .replace(/\[NEG_RATE_V1\]\s*/gi, '【差评率飙升】')
    .replace(/触发\s*NEG_RATE_V1\s*告警/gi, '触发差评率飙升预警')
    .replace(/\bNEG_RATE_V1\b/gi, '差评率飙升规则')
    .replace(/\bactual_sales_units\b/gi, '真实销量')
    .replace(/\bsimulated_sales_units\b/gi, '模拟基线销量')
    .replace(/\breview_demand_proxy\b/gi, '评论热度代理')
    .trim()
}

/**
 * 判断工单业务类别（品控差评 vs 断货补货 vs 运营综合）
 */
export function classifyTicketCategory(
  issueDescription: string,
  alertId?: string | null,
  ownerRole?: string | null,
): 'quality' | 'replenishment' | 'general' {
  if (alertId) return 'quality'
  const text = issueDescription || ''
  if (/库存|补货|断货|可售|安全库存|在途/.test(text)) return 'replenishment'
  if (/差评|破损|退货|告警|NEG_RATE|质量|续航|发烫|品控|实单/.test(text)) return 'quality'
  if (ownerRole === 'quality_assurance' || ownerRole === 'customer_support') return 'quality'
  return 'general'
}
