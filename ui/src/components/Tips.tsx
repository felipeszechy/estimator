import { useEffect, useState } from 'react'
import type { FieldInfo } from '../api'
import { useSchema } from '../state'
import { unitLabel } from '../format'
import { HEADER_HELP } from './headerHelp'

// Every column heading explains itself on hover. A heading made from a field carries its own text
// (what it is, its unit and kind, the formula and what uses it); any other heading is looked up by
// its words in HEADER_HELP, so a new table gets its help by adding a line there.

export function fieldTip(f: FieldInfo | undefined, currency = 'AUD'): Record<string, string> {
  if (!f) return {}
  const unit = f.unit === 'AUD' ? currency : unitLabel(f.unit)
  const kind = f.kind === 'calc' ? 'Calculated' : f.derived ? 'Filled in automatically' : f.kind === 'ref' ? `Reference to ${f.target}` : f.choices ? 'Choice' : f.kind === 'text' ? 'Text input' : 'Input'
  const out: Record<string, string> = {
    'data-tip': f.help ?? '',
    'data-tip-title': f.label,
    'data-tip-meta': [kind, unit, f.sheet ? `Spreadsheet: ${f.sheet}` : ''].filter(Boolean).join(' · '),
  }
  if (f.kind === 'calc' && f.rule) out['data-tip-rule'] = f.rule.split('=').slice(1).join('=').trim()
  if (f.used_by?.length) out['data-tip-used'] = f.used_by.join(', ')
  return out
}

interface Tip { x: number; y: number; above: boolean; title: string; meta: string; text: string; rule: string; used: string }

function norm(t: string): string {
  return t.replace(/\s+/g, ' ').replace(/\(.*?\)/g, '').trim().toLowerCase()
}

function tipFor(el: HTMLElement): Omit<Tip, 'x' | 'y' | 'above'> | null {
  const d = el.dataset
  if (d.tip !== undefined) {
    return { title: d.tipTitle ?? '', meta: d.tipMeta ?? '', text: d.tip ?? '', rule: d.tipRule ?? '', used: d.tipUsed ?? '' }
  }
  if (el.tagName === 'TH') {
    const words = norm(el.innerText || '')
    const text = HEADER_HELP[words]
    if (text) return { title: (el.innerText || '').split('\n')[0], meta: '', text, rule: '', used: '' }
  }
  return null
}

export function TipLayer() {
  const [tip, setTip] = useState<Tip | null>(null)
  useEffect(() => {
    let timer: number | undefined
    let current: HTMLElement | null = null
    const over = (e: MouseEvent) => {
      const el = (e.target as HTMLElement).closest<HTMLElement>('[data-tip], th')
      if (el === current) return
      current = el
      window.clearTimeout(timer)
      setTip(null)
      if (!el) return
      timer = window.setTimeout(() => {
        const t = tipFor(el)
        if (!t || (!t.text && !t.rule)) return
        const r = el.getBoundingClientRect()
        const above = window.innerHeight - r.bottom < 220
        setTip({ ...t, x: Math.min(Math.max(8, r.left), window.innerWidth - 360), y: above ? r.top - 6 : r.bottom + 6, above })
      }, 350)
    }
    const hide = () => { window.clearTimeout(timer); current = null; setTip(null) }
    document.addEventListener('mouseover', over)
    document.addEventListener('mousedown', hide)
    document.addEventListener('scroll', hide, true)
    return () => {
      document.removeEventListener('mouseover', over)
      document.removeEventListener('mousedown', hide)
      document.removeEventListener('scroll', hide, true)
    }
  }, [])
  if (!tip) return null
  return (
    <div className="coltip" style={{ left: tip.x, ...(tip.above ? { bottom: window.innerHeight - tip.y } : { top: tip.y }) }} role="tooltip">
      {tip.title && <div className="t1">{tip.title}</div>}
      {tip.meta && <div className="meta">{tip.meta}</div>}
      {tip.text && <div>{tip.text}</div>}
      {tip.rule && <div className="rule">= {tip.rule}</div>}
      {tip.used && <div className="used">Used in: {tip.used}</div>}
    </div>
  )
}

// Look up a field of the model by table and name, for headings outside the Model Grid.
export function useFields(): (entity: string, field: string) => FieldInfo | undefined {
  const { data } = useSchema()
  return (entity, field) => data?.find((e) => e.name === entity)?.fields.find((f) => f.name === field)
}
