function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

/**
 * 将后端底层字段/枚举值转换为跨境卖家直观可读的中文短标
 */
function humanizeInlineBadges(text: string): string {
  return text
    .replace(/(?:<code>)?\bcollector_fact\b(?:<\/code>)?/g, '<span class="md-badge md-badge-live">实时采集</span>')
    .replace(/(?:<code>)?\bmock_seed\b(?:<\/code>)?/g, '<span class="md-badge md-badge-muted">基线数据</span>')
    .replace(/(?:<code>)?\bactual_sales_units\b(?:<\/code>)?/g, '<span class="md-badge md-badge-live">真实销量</span>')
    .replace(/(?:<code>)?\bsimulated_sales_units\b(?:<\/code>)?/g, '<span class="md-badge md-badge-muted">模拟销量</span>')
    .replace(/(?:<code>)?\breview_demand_proxy\b(?:<\/code>)?/g, '<span class="md-badge md-badge-warn">热度代理</span>')
    .replace(/(?:<code>)?\bNEG_RATE_V1\b(?:<\/code>)?/g, '<span class="md-badge md-badge-danger">差评率飙升</span>')
    .replace(
      /暂无数据\s*[（(]\s*(?:<code>)?fx_rate(?:<\/code>)?\s*为\s*(?:<code>)?null(?:<\/code>)?\s*[）)]/gi,
      '<span class="md-muted-cell">待补汇率</span>',
    )
    .replace(/(?:<code>)?fx_rate(?:<\/code>)?\s*为\s*(?:<code>)?null(?:<\/code>)?/gi, '待补汇率')
    .replace(/（(?:<code>)?null(?:<\/code>)?）/gi, '')
}

function formatInline(text: string): string {
  const formatted = text
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/(?<!\*)\*([^*\n]+?)\*(?!\*)/g, '<em>$1</em>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
  return humanizeInlineBadges(formatted)
}

function splitTableRow(line: string): string[] {
  let trimmed = line.trim()
  if (trimmed.startsWith('|')) trimmed = trimmed.slice(1)
  if (trimmed.endsWith('|') && !trimmed.endsWith('\\|')) trimmed = trimmed.slice(0, -1)

  const cells: string[] = []
  let current = ''
  for (let i = 0; i < trimmed.length; i += 1) {
    const ch = trimmed[i]
    if (ch === '\\' && trimmed[i + 1] === '|') {
      current += '|'
      i += 1
    } else if (ch === '|') {
      cells.push(current.trim())
      current = ''
    } else {
      current += ch
    }
  }
  cells.push(current.trim())
  return cells
}

function isTableSeparator(line: string): boolean {
  const s = line.trim()
  if (!s.includes('|') || !s.includes('-')) return false
  return /^\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)+\|?$/.test(s)
}

type CellAlign = 'left' | 'center' | 'right'

function parseSeparatorAlignments(line: string): CellAlign[] {
  return splitTableRow(line).map((cell) => {
    const c = cell.replace(/\s+/g, '')
    if (c.startsWith(':') && c.endsWith(':')) return 'center'
    if (c.endsWith(':')) return 'right'
    return 'left'
  })
}

function stripMdForDetect(raw: string): string {
  return raw
    .replace(/\*\*/g, '')
    .replace(/`/g, '')
    .replace(/<[^>]+>/g, '')
    .trim()
}

function looksNumericCell(raw: string): boolean {
  const s = stripMdForDetect(raw)
  if (!s || s === '—' || s === '-' || s === '无' || s === '暂无数据' || s === '待补汇率') return true
  return /^[-+−≈约]?\s*[$€¥£]?\s*\d[\d.,]*\s*(?:USD|EUR|JPY|GBP|CNY|%|天|件|条|倍)?(?:\s*[（(][-+\d.,%]+[）)])?$/i.test(
    s,
  )
}

function resolveColumnAlignments(
  headers: string[],
  rows: string[][],
  explicitAligns: CellAlign[],
  rawSepLine: string,
): CellAlign[] {
  const sepCells = splitTableRow(rawSepLine)
  return headers.map((header, colIdx) => {
    const sepRaw = sepCells[colIdx] || ''
    if (sepRaw.includes(':')) {
      return explicitAligns[colIdx] || 'left'
    }

    const h = stripMdForDetect(header)
    if (/^(是否|状态|等级|风险|数据源|来源|类型)/.test(h) || h.includes('是否')) {
      return 'center'
    }

    if (/促销|说明|描述|原因|建议|备注|名称|竞品|商品/.test(h)) {
      return 'left'
    }

    const nonEmpty = rows.map((r) => stripMdForDetect(r[colIdx] ?? '')).filter(Boolean)
    if (!nonEmpty.length) return 'left'

    const numericCount = nonEmpty.filter((v) => looksNumericCell(v)).length
    const hasActualDigit = nonEmpty.some((v) => /\d/.test(v))
    if (hasActualDigit && numericCount / nonEmpty.length >= 0.75) {
      return 'right'
    }
    return 'left'
  })
}

function formatTableCell(raw: string, headerText: string, align: CellAlign): string {
  const clean = stripMdForDetect(raw)

  // 空值 / 缺汇率优雅降噪
  if (!clean || clean === '—' || clean === '-') {
    return '<span class="md-muted-cell">—</span>'
  }
  if (/暂无数据\s*[（(]\s*fx_rate/i.test(clean)) {
    return '<span class="md-muted-cell">待补汇率</span>'
  }
  if (clean === '暂无数据') {
    return '<span class="md-muted-cell">暂无</span>'
  }

  // 布尔状态胶囊（如 “✅ 是” / “❌ 否”）
  if (/^✅\s*是$/.test(clean) || clean === '是') {
    return '<span class="md-badge md-badge-yes">是</span>'
  }
  if (/^❌\s*否$/.test(clean) || clean === '否') {
    return '<span class="md-badge md-badge-no">否</span>'
  }

  let html = formatInline(raw)

  // 价差/涨跌列自动红绿语义着重（正数绿、负数红）
  if (/(价差|涨跌|变化|差额|环比|同比)/.test(headerText)) {
    if (/^[-−]\s*[$€¥£]?\d/.test(clean)) {
      html = `<span class="md-delta-down">${html}</span>`
    } else if (/^\+\s*[$€¥£]?\d/.test(clean)) {
      html = `<span class="md-delta-up">${html}</span>`
    }
  } else if (align === 'right' && /^[-+−]?[$€¥£]?\d/.test(clean)) {
    html = `<span class="tabular-nums">${html}</span>`
  }

  return html
}

function renderTable(headers: string[], rows: string[][], sepLine: string): string {
  const explicit = parseSeparatorAlignments(sepLine)
  const aligns = resolveColumnAlignments(headers, rows, explicit, sepLine)
  const colCount = headers.length
  const useStickyFirstCol = colCount >= 5

  const thHtml = headers
    .map((h, i) => {
      const classes = [
        `align-${aligns[i]}`,
        i === 0 && useStickyFirstCol ? 'is-sticky' : '',
        aligns[i] === 'right' ? 'whitespace-nowrap' : '',
      ]
        .filter(Boolean)
        .join(' ')
      return `<th class="${classes}">${formatInline(h)}</th>`
    })
    .join('')

  const bodyHtml = rows
    .map((row) => {
      const tds = headers
        .map((h, i) => {
          const val = row[i] ?? ''
          const classes = [
            `align-${aligns[i]}`,
            i === 0 && useStickyFirstCol ? 'is-sticky' : '',
            i === 0 ? 'col-entity' : '',
            aligns[i] === 'right' ? 'tabular-nums whitespace-nowrap' : '',
            aligns[i] === 'center' ? 'whitespace-nowrap' : '',
          ]
            .filter(Boolean)
            .join(' ')
          return `<td class="${classes}">${formatTableCell(val, stripMdForDetect(h), aligns[i])}</td>`
        })
        .join('')
      return `<tr>${tds}</tr>`
    })
    .join('')

  const compactCls = colCount >= 6 ? ' is-wide' : ''
  return `<div class="md-table-wrap${compactCls}"><table><thead><tr>${thHtml}</tr></thead><tbody>${bodyHtml}</tbody></table></div>`
}

export function renderMarkdown(source: string): string {
  const safe = escapeHtml(source || '')
  const lines = safe.split(/\r?\n/)
  const out: string[] = []
  let inUl = false
  let inOl = false
  let inCode = false
  const codeBuf: string[] = []

  const closeLists = () => {
    if (inUl) {
      out.push('</ul>')
      inUl = false
    }
    if (inOl) {
      out.push('</ol>')
      inOl = false
    }
  }

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i]
    const trimmed = line.trim()

    if (trimmed.startsWith('```')) {
      closeLists()
      if (!inCode) {
        inCode = true
        codeBuf.length = 0
      } else {
        out.push(
          `<pre class="my-2.5 p-3.5 rounded-xl bg-slate-900/95 text-slate-100 text-[12.5px] overflow-x-auto leading-relaxed font-mono">${codeBuf.join('\n')}</pre>`,
        )
        inCode = false
      }
      continue
    }

    if (inCode) {
      codeBuf.push(line)
      continue
    }

    if (!trimmed) {
      closeLists()
      continue
    }

    // GFM 表格检测：当前行含 | 且下一行是合法分隔行
    if (trimmed.includes('|') && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      closeLists()
      const headers = splitTableRow(trimmed)
      const sepLine = lines[i + 1]
      const rows: string[][] = []
      let j = i + 2
      while (j < lines.length) {
        const nextTrim = lines[j].trim()
        if (!nextTrim || !nextTrim.includes('|')) break
        rows.push(splitTableRow(nextTrim))
        j += 1
      }
      out.push(renderTable(headers, rows, sepLine))
      i = j - 1
      continue
    }

    // 水平分割线
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      closeLists()
      out.push('<hr />')
      continue
    }

    if (trimmed.startsWith('#### ')) {
      closeLists()
      out.push(`<h4>${formatInline(trimmed.slice(5))}</h4>`)
      continue
    }
    if (trimmed.startsWith('### ')) {
      closeLists()
      out.push(`<h3>${formatInline(trimmed.slice(4))}</h3>`)
      continue
    }
    if (trimmed.startsWith('## ')) {
      closeLists()
      out.push(`<h3>${formatInline(trimmed.slice(3))}</h3>`)
      continue
    }
    if (trimmed.startsWith('# ')) {
      closeLists()
      out.push(`<h3>${formatInline(trimmed.slice(2))}</h3>`)
      continue
    }

    if (trimmed.startsWith('&gt; ')) {
      closeLists()
      out.push(`<blockquote>${formatInline(trimmed.slice(5))}</blockquote>`)
      continue
    }

    if (/^[-*]\s+/.test(trimmed)) {
      if (inOl) {
        out.push('</ol>')
        inOl = false
      }
      if (!inUl) {
        out.push('<ul>')
        inUl = true
      }
      out.push(`<li>${formatInline(trimmed.replace(/^[-*]\s+/, ''))}</li>`)
      continue
    }

    if (/^\d+\.\s+/.test(trimmed)) {
      if (inUl) {
        out.push('</ul>')
        inUl = false
      }
      if (!inOl) {
        out.push('<ol>')
        inOl = true
      }
      out.push(`<li>${formatInline(trimmed.replace(/^\d+\.\s+/, ''))}</li>`)
      continue
    }

    closeLists()
    out.push(`<p>${formatInline(trimmed)}</p>`)
  }

  closeLists()
  if (inCode && codeBuf.length) {
    out.push(
      `<pre class="my-2.5 p-3.5 rounded-xl bg-slate-900/95 text-slate-100 text-[12.5px] overflow-x-auto leading-relaxed font-mono">${codeBuf.join('\n')}</pre>`,
    )
  }

  return out.join('')
}
