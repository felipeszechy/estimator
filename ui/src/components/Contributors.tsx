// What adds up to a total: the rows behind a sum over many cells, each with its value and its share, sorted from
// the largest, and the same broken down by period, fleet, block, pit or bench. Used by the auditor for the sums in
// a rule (a fleet's volume in a month is the sum of its blocks' schedule rows) and for the subtotals of the grid.
import { useState } from 'react'
import { smart } from '../format'

export interface Part { label: string; value: number | null; count?: number; onGo?: () => void }

export function PartsList({ parts, unit, total, limit = 15 }: { parts: Part[]; unit: string; total?: number; limit?: number }) {
  const [all, setAll] = useState(false)
  const [byLabel, setByLabel] = useState(false)
  const t = total ?? parts.reduce<number>((a, p) => a + (p.value ?? 0), 0)
  const peak = Math.max(...parts.map((p) => Math.abs(p.value ?? 0)), 1e-12)
  const sorted = byLabel ? [...parts].sort((a, b) => a.label.localeCompare(b.label, undefined, { numeric: true })) : [...parts].sort((a, b) => Math.abs(b.value ?? 0) - Math.abs(a.value ?? 0))
  const shown = all ? sorted : sorted.slice(0, limit)
  let run = 0
  return (
    <div className="parts">
      <div className="parts-head small muted">
        <span className="click" title="Sort by name" onClick={() => setByLabel(true)}>{byLabel ? <b>Name</b> : 'Name'}</span>
        <span className="grow" />
        <span className="click" title="Sort from the largest" onClick={() => setByLabel(false)}>{byLabel ? 'Value' : <b>Value</b>}</span>
        <span style={{ width: 82, textAlign: 'right' }} title="Share of the total, and the running share from the top">Share · cum.</span>
      </div>
      {shown.map((p, i) => {
        run += p.value ?? 0
        const share = t ? (p.value ?? 0) / t : 0
        return (
          <div key={i} className={'part' + (p.onGo ? ' click' : '')} onClick={p.onGo} title={p.onGo ? 'Follow it' : undefined}>
            <span className="part-bar" style={{ width: `${(Math.abs(p.value ?? 0) / peak) * 100}%` }} />
            <span className="part-label">{p.label}{p.count && p.count > 1 ? <span className="faint"> ({p.count})</span> : null}</span>
            <span className="part-value">{p.value === null ? '#ERROR' : smart(p.value)}</span>
            <span className="part-share">{t ? `${(share * 100).toFixed(share >= 0.1 ? 0 : 1)}%` : ''}<span className="faint">{!byLabel && t ? ` · ${Math.round((run / t) * 100)}%` : ''}</span></span>
          </div>
        )
      })}
      <div className="small muted" style={{ marginTop: 4, display: 'flex', gap: 8 }}>
        <span>{parts.length} {parts.length === 1 ? 'part' : 'parts'} · total {smart(t)} {unit}</span>
        {parts.length > limit && <button className="btn small" onClick={() => setAll(!all)}>{all ? `Top ${limit}` : `All ${parts.length}`}</button>}
      </div>
    </div>
  )
}
