// The model map: every table and what it refers to, laid out from the settings on the left to the
// results on the right. A click opens the table in the Database.
import { useEffect, useMemo } from 'react'
import { Chart } from './Chart'
import { useApp, useSchema } from '../state'

export function ModelMap({ onClose }: { onClose: () => void }) {
  const { go } = useApp()
  const schema = useSchema().data
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.preventDefault(); onClose() } }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  const option = useMemo(() => {
    if (!schema) return null
    const names = new Set(schema.map((e) => e.name))
    const refs = new Map<string, Set<string>>()
    for (const e of schema) {
      const to = new Set<string>()
      for (const f of e.fields) if (f.kind === 'ref' && f.target && names.has(f.target) && f.target !== e.name) to.add(f.target)
      refs.set(e.name, to)
    }
    // Depth: a table sits one column right of everything it refers to.
    const depth = new Map<string, number>()
    const walk = (n: string, seen: Set<string>): number => {
      if (depth.has(n)) return depth.get(n)!
      if (seen.has(n)) return 0
      seen.add(n)
      let d = 0
      for (const t of refs.get(n) ?? []) d = Math.max(d, walk(t, seen) + 1)
      depth.set(n, d)
      return d
    }
    schema.forEach((e) => walk(e.name, new Set()))
    const cols = new Map<number, string[]>()
    for (const e of schema) { const d = depth.get(e.name) ?? 0; if (!cols.has(d)) cols.set(d, []); cols.get(d)!.push(e.name) }
    const used = new Map<string, number>()
    for (const to of refs.values()) for (const t of to) used.set(t, (used.get(t) ?? 0) + 1)
    const nodes = schema.map((e) => {
      const d = depth.get(e.name) ?? 0
      const col = cols.get(d)!
      return {
        id: e.name, name: e.label, x: d * 260, y: col.indexOf(e.name) * 46, value: e.rows,
        symbol: 'roundRect', symbolSize: [Math.min(230, 22 + e.label.length * 6.4), 26],
        itemStyle: { color: e.generated ? '#e2e8f0' : e.singleton ? '#fef3c7' : '#dbeafe', borderColor: e.generated ? '#94a3b8' : '#2563eb', borderWidth: 1 },
        label: { show: true, color: '#0f172a', fontSize: 11 },
        tooltip: { formatter: `<b>${e.label}</b><br/>${e.singleton ? 'Settings (one row)' : `${e.rows.toLocaleString()} rows`}${e.generated ? ' · generated' : ''}<br/>` +
          `Refers to: ${[...(refs.get(e.name) ?? [])].join(', ') || 'nothing'}<br/>Used by ${used.get(e.name) ?? 0} tables` },
      }
    })
    const links = schema.flatMap((e) => [...(refs.get(e.name) ?? [])].map((t) => ({ source: e.name, target: t })))
    return {
      tooltip: {},
      series: [{ type: 'graph', layout: 'none', roam: true, data: nodes, links, edgeSymbol: ['none', 'arrow'], edgeSymbolSize: 6,
        lineStyle: { color: '#94a3b8', opacity: 0.5, curveness: 0.15 }, emphasis: { focus: 'adjacency', lineStyle: { width: 2, opacity: 1 } } }],
    }
  }, [schema])
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal map" role="dialog" aria-label="Model map">
        <div className="head">Model map <span className="faint small">· settings and catalogues on the left, results on the right · arrows point to what a table refers to · hover to light up the links, click to open the table, scroll to zoom</span></div>
        <div className="body" style={{ padding: 0 }}>
          {option ? <Chart option={option} className="chart map" onClick={(p) => { const d = (p as { dataType?: string; data?: { id?: string } }); if (d.dataType === 'node' && d.data?.id) { onClose(); go('grid', { entity: d.data.id }) } }} /> : <div className="empty">Loading…</div>}
        </div>
        <div className="foot"><button className="btn primary" onClick={onClose}>Close</button></div>
      </div>
    </div>
  )
}
