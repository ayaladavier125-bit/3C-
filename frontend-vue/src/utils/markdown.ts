function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function formatInline(text: string): string {
  return text
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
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

  for (const line of lines) {
    const trimmed = line.trim()

    if (trimmed.startsWith('```')) {
      closeLists()
      if (!inCode) {
        inCode = true
        codeBuf.length = 0
      } else {
        out.push(
          `<pre class="my-2 p-3 rounded-xl bg-slate-900/95 text-slate-100 text-[12px] overflow-x-auto leading-relaxed font-mono">${codeBuf.join('\n')}</pre>`,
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
      `<pre class="my-2 p-3 rounded-xl bg-slate-900/95 text-slate-100 text-[12px] overflow-x-auto leading-relaxed font-mono">${codeBuf.join('\n')}</pre>`,
    )
  }

  return out.join('')
}
