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
