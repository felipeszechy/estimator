import { Bomb } from 'lucide-react'
import { useState } from 'react'
import { fieldTip, useFields } from '../components/Tips'
import { Card } from '../components/ui'
import { num, smart } from '../format'
import { useApp, useData } from '../state'
import { MinePlan, type PlanView } from './MinePlan'

interface Column { values: (number | string | null)[]; errors: Record<string, string> }
interface Table { keys: string[]; columns: Record<string, Column> }

const PATTERN_COLS: [string, string, number][] = [
  ['weathering', 'Weathering', -1], ['drill', 'Drill', -1], ['hole_diameter', 'Diameter mm', 0], ['burden', 'Burden m', 1],
  ['spacing', 'Spacing m', 1], ['bench_height', 'Bench m', 1], ['subdrill', 'Subdrill m', 1], ['powder_factor', 'Powder Factor kg/bcm', 3],
  ['drill_yield', 'Drill Yield bcm/m', 2], ['explosive_cost_rate', 'Explosive /bcm', 3], ['accessories_cost_rate', 'Accessories /bcm', 3],
  ['drill_cost_per_metre', 'Drill Cost /m', 2],
]
const PRESPLIT_COLS: [string, string, number][] = [
  ['weathering', 'Weathering', -1], ['drill', 'Drill', -1], ['hole_diameter', 'Diameter mm', 0], ['hole_angle', 'Angle deg', 0],
  ['spacing', 'Spacing m', 2], ['bench_height', 'Bench m', 1], ['hole_length', 'Hole Length m', 2], ['charge_per_hole', 'Charge kg/hole', 2],
  ['drill_cost_per_metre', 'Drill Cost /m', 2], ['cost_per_square_metre', 'Cost /m²', 2],
]
const BLAST_VIEW: PlanView = {
  title: 'Blasting by Period', hint: 'blocks grouped by blast pattern, with drilling and blasting by period',
  measure: 'blasted_volume', groupBy: 'blast_pattern',
  fields: ['blasted_volume', 'drill_metres', 'drill_holes', 'explosive_mass', 'presplit_drill_metres', 'drill_and_blast_rate'],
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
    <Card title={title} hint="click a row to show its blocks below; double-click to edit it in the Database view" pad={false}>
      <div style={{ overflow: 'auto' }}>
        <table className="t">
          <thead><tr><th {...fieldTip(fieldInfo(entity, 'key'))}>Key</th><th {...fieldTip(fieldInfo(entity, 'description'))}>Description</th>{cols.map(([c, l]) => <th key={c} className={c === 'weathering' || c === 'drill' ? '' : 'num'} {...fieldTip(fieldInfo(entity, c), session?.project?.currency)}>{l}</th>)}</tr></thead>
          <tbody>
            {data.keys.map((k, i) => (
              <tr key={k} className={'click' + (chosen === k ? ' chosen' : '')} onClick={() => pick(chosen === k ? '' : k)} onDoubleClick={() => go('grid', { entity, key: k })}>
                <td className="mono nowrap">{k}</td>
                <td className="nowrap">{data.columns.description?.values[i] ?? ''}</td>
                {cols.map(([c, , d]) => <td key={c} className={c === 'weathering' || c === 'drill' ? '' : 'num'}>{cell(c, i, d)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

export function DrillBlast() {
  const [pattern, setPattern] = useState('')
  const [presplit, setPresplit] = useState('')
  const filters: Record<string, string[]> = {}
  if (pattern) filters.blast_pattern = [pattern]
  if (presplit) filters.presplit_design = [presplit]
  return (
    <div className="page">
      <div className="stack">
        <div className="row" style={{ gap: 8 }}><Bomb size={18} /><strong>Drill and Blast</strong><span className="muted small">designs, the blocks that use them and drilling and blasting by period, in one place</span></div>
        <Designs entity="BlastPattern" title="Blast Patterns" cols={PATTERN_COLS} pick={setPattern} chosen={pattern} />
        <Designs entity="PreSplitDesign" title="Pre-split Designs" cols={PRESPLIT_COLS} pick={setPresplit} chosen={presplit} />
        <MinePlan key={`${pattern}|${presplit}`} view={{ ...BLAST_VIEW, filters }} />
      </div>
    </div>
  )
}
