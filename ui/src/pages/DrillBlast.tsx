import { Bomb } from 'lucide-react'
import { useState } from 'react'
import { fieldTip, useFields } from '../components/Tips'
import { Card } from '../components/ui'
import { num, smart } from '../format'
import { useApp, useData } from '../state'
import { useMvData } from '../components/mvdata'
import type { Row } from '../components/mvdata'
import { presetModelView } from './ModelView'

interface Column { values: (number | string | null)[]; errors: Record<string, string> }
interface Table { keys: string[]; columns: Record<string, Column> }

const PATTERN_COLS: [string, string, number][] = [
  ['weathering', 'Weathering', -1], ['drill', 'Drill', -1], ['explosive', 'Explosive', -1], ['hole_diameter', 'Diameter mm', 0], ['burden', 'Burden m', 1],
  ['spacing', 'Spacing m', 1], ['bench_height', 'Bench m', 1], ['subdrill', 'Subdrill m', 1], ['stiffness_ratio', 'H/B', 2], ['spacing_ratio', 'S/B', 2],
  ['powder_factor', 'Powder Factor kg/bcm', 3], ['drill_yield', 'Drill Yield bcm/m', 2], ['penetration_rate_used', 'Pen. Rate m/h', 1],
  ['holes_per_drill_hour', 'Holes /drill h', 2], ['drill_cost_per_metre', 'Drill Cost /m', 2], ['cost_per_hole', 'Cost /hole', 2],
  ['drill_cost_rate', 'Drilling /bcm', 3], ['explosive_cost_rate', 'Explosive /bcm', 3], ['accessories_cost_rate', 'Accessories /bcm', 3],
  ['stemming_cost_rate', 'Stemming /bcm', 3], ['charging_labour_rate', 'Labour /bcm', 3], ['cost_rate', 'Cost /bcm', 3],
  ['sell_rate', 'Sell /bcm', 3], ['sell_rate_without_explosive', 'Sell /bcm w/o Expl.', 3],
]
const PRESPLIT_COLS: [string, string, number][] = [
  ['weathering', 'Weathering', -1], ['drill', 'Drill', -1], ['hole_diameter', 'Diameter mm', 0], ['hole_angle', 'Angle deg', 0],
  ['spacing', 'Spacing m', 2], ['bench_height', 'Bench m', 1], ['hole_length', 'Hole Length m', 2], ['charge_per_hole', 'Charge kg/hole', 2],
  ['penetration_rate_used', 'Pen. Rate m/h', 1], ['drill_cost_per_metre', 'Drill Cost /m', 2], ['drill_sell_per_metre', 'Drill Sell /m', 2],
  ['drill_cost_per_square_metre', 'Drilling /m²', 2], ['charge_cost_per_square_metre', 'Charge /m²', 2], ['cost_per_square_metre', 'Cost /m²', 2],
  ['sell_per_square_metre', 'Sell /m²', 2],
]
const TEXT = new Set(['weathering', 'drill', 'explosive'])
// Blasting by period, a line per blast pattern and per pre-split design: the blocks themselves are in the Model View.
function BlastByPeriod({ pattern, presplit }: { pattern: string; presplit: string }) {
  const { go } = useApp()
  const { data, error } = useMvData('/api/mv-data?measure=blasted_volume&fields=presplit_area&time=drill_metres')
  if (error) return <div className="error-box">{error}</div>
  if (!data) return <div className="empty">Loading…</div>
  const P = data.periods.length
  const groups = (attr: string, measure: (r: Row) => Float64Array) => {
    const by = new Map<string, Float64Array>()
    for (const r of data.rows) {
      const k = r.attrs[attr] ?? ''
      if (!k) continue
      let acc = by.get(k)
      if (!acc) { acc = new Float64Array(P); by.set(k, acc) }
      const v = measure(r)
      for (let c = 0; c < P; c++) acc[c] += v[c]
    }
    return [...by.entries()].sort((a, b) => a[0].localeCompare(b[0], undefined, { numeric: true }))
  }
  const blasted = groups('blast_pattern', (r) => r.values)
  // Pre-split area of each block, spread over its periods in proportion to the volume blasted.
  const area = data.col('presplit_area')
  const spread = (r: Row) => {
    const out = new Float64Array(P)
    const a = area?.[r.i]
    if (!a || Number.isNaN(a)) return out
    let t = 0
    for (let c = 0; c < P; c++) t += r.values[c]
    if (t) for (let c = 0; c < P; c++) out[c] = (a * r.values[c]) / t
    return out
  }
  const presplits = groups('presplit_design', spread)
  const cols = data.periods.map((p, c) => ({ p, c })).filter(({ c }) => blasted.some(([, v]) => v[c]) || presplits.some(([, v]) => v[c]))
  const open = (filters: Record<string, string[]>) => { presetModelView('blast', filters); go('mineplan') }
  const line = (attr: string, k: string, v: Float64Array, unit: string, chosen: boolean) => {
    let t = 0
    for (const { c } of cols) t += v[c]
    return (
      <tr key={attr + k} className={'click' + (chosen ? ' chosen' : '')} title="Double-click: its blocks, by period, in the Model View" onDoubleClick={() => open({ [attr]: [k] })}>
        <td className="mono nowrap stick">{k}</td>
        <td className="num nowrap"><b>{num(t, 0)}</b> <span className="faint">{unit}</span></td>
        {cols.map(({ c }) => <td key={c} className={'num nowrap' + (v[c] ? '' : ' faint')}>{v[c] ? num(v[c], 0) : '–'}</td>)}
      </tr>
    )
  }
  return (
    <Card title="Blasting by Period" hint="volume blasted with each pattern and pre-split area of each design, by period; double-click a line for its blocks in the Model View" pad={false}
      actions={<button className="btn small" onClick={() => open(pattern ? { blast_pattern: [pattern] } : presplit ? { presplit_design: [presplit] } : {})}>Blocks in the Model View</button>}>
      <div style={{ overflow: 'auto' }}>
        <table className="t">
          <thead><tr><th className="stick">Design</th><th className="num">Total</th>{cols.map(({ p }) => <th key={p.key} className="num nowrap">{p.label}</th>)}</tr></thead>
          <tbody>
            {blasted.map(([k, v]) => line('blast_pattern', k, v, 'bcm', pattern === k))}
            {presplits.map(([k, v]) => line('presplit_design', k, v, 'm²', presplit === k))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function Designs({ entity, title, cols, pick, chosen }: { entity: string; title: string; cols: [string, string, number][]; pick: (k: string) => void; chosen: string }) {
  const { go, session } = useApp()
  const fieldInfo = useFields()
  const { data, error } = useData<Table>(`/api/table/${entity}?limit=2000`)
  if (error) return <div className="error-box">{error}</div>
  if (!data) return <div className="empty">Loading…</div>
  const cell = (c: string, i: number, d: number) => {
    const col = data.columns[c]
    if (!col) return ''
    if (col.errors[String(i)]) return <span className="up">#ERROR</span>
    const v = col.values[i]
    return typeof v === 'number' ? (d < 0 ? smart(v) : num(v, d)) : (v ?? '')
  }
  return (
    <Card title={title} actions={<button className="btn small" onClick={() => go('grid', { entity })}>Open table</button>} hint="click a row to show its blocks below; double-click to edit it in the Database view" pad={false}>
      <div style={{ overflow: 'auto' }}>
        <table className="t">
          <thead><tr><th {...fieldTip(fieldInfo(entity, 'key'))}>Key</th><th {...fieldTip(fieldInfo(entity, 'description'))}>Description</th>{cols.map(([c, l]) => <th key={c} className={TEXT.has(c) ? '' : 'num'} {...fieldTip(fieldInfo(entity, c), session?.project?.currency)}>{l}</th>)}</tr></thead>
          <tbody>
            {data.keys.map((k, i) => (
              <tr key={k} className={'click' + (chosen === k ? ' chosen' : '')} onClick={() => pick(chosen === k ? '' : k)} onDoubleClick={() => go('grid', { entity, key: k })}>
                <td className="mono nowrap">{k}</td>
                <td className="nowrap">{data.columns.description?.values[i] ?? ''}</td>
                {cols.map(([c, , d]) => <td key={c} className={TEXT.has(c) ? 'nowrap' : 'num nowrap'}>{cell(c, i, d)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

const CATALOGUES: [string, string][] = [['Explosive', 'Explosives'], ['BlastAccessory', 'Accessories'], ['PatternAccessory', 'Accessories per Pattern'],
  ['PenetrationRate', 'Penetration Rates'], ['PatternDrill', 'More Drills'], ['DrillString', 'Drill Strings']]

export function DrillBlast() {
  const { go } = useApp()
  const [pattern, setPattern] = useState('')
  const [presplit, setPresplit] = useState('')
  return (
    <div className="page">
      <div className="stack">
        <div className="row" style={{ gap: 8 }}><Bomb size={18} /><strong>Drill and Blast</strong><span className="muted small nowrap">designs, their blocks and drilling by period</span>
          <span style={{ flex: 1 }} /><span className="muted small nowrap">Catalogues</span>
          {CATALOGUES.map(([e, l]) => <button key={e} className="btn small" onClick={() => go('grid', { entity: e })}>{l}</button>)}</div>
        <Designs entity="BlastPattern" title="Blast Patterns" cols={PATTERN_COLS} pick={setPattern} chosen={pattern} />
        <Designs entity="PreSplitDesign" title="Pre-split Designs" cols={PRESPLIT_COLS} pick={setPresplit} chosen={presplit} />
        <BlastByPeriod pattern={pattern} presplit={presplit} />
      </div>
    </div>
  )
}
