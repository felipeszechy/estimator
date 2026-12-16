import { CalendarRange, Copy, Download } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { Chart } from '../components/Chart'
import { fieldTip, useFields } from '../components/Tips'
import { Card } from '../components/ui'
import { num, smart, unitLabel } from '../format'
import { useApp, useData } from '../state'

interface Schedule {
  name: string
  title: string
  entity: string
  item_entity: string
  field: string
  label: string
  unit: string
  total: 'sum' | 'peak'
  measures: { field: string; label: string; unit: string }[]
  periods: { key: string; label: string; phase: string; number: number }[]
  rows: { key: string; label: string; group: string; values: (number | null)[]; errors: number[]; total: number }[]
  column_totals: number[]
  grand_total: number
}
interface Dayworks { key: string; description: string; labour: string; equipment: string; dayworks_rate: number | null; standby_rate: number | null }

const TABS: [string, string][] = [
  ['equipment', 'Equipment Schedule'],
  ['manning', 'Manning Schedule'],
  ['diesel', 'Diesel Schedule'],
  ['support', 'Support Equipment'],
  ['misc', 'Miscellaneous Work'],
  ['dayworks', 'Dayworks Rates'],
]

export function Schedules() {
  const { session } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const [tab, setTab] = useState('equipment')
  return (
    <div className="page" style={{ padding: 0 }}>
      <div className="tabs">
        {TABS.map(([id, label]) => <button key={id} className={tab === id ? 'active' : ''} onClick={() => setTab(id)}>{label}</button>)}
      </div>
      <div style={{ padding: 20 }}>
        {tab === 'dayworks' ? <DayworksView currency={cur} /> : <Matrix key={tab} name={tab} currency={cur} />}
      </div>
    </div>
  )
}

function fmt(v: number | null | undefined, unit: string, currency: string): string {
  if (v === null || v === undefined) return ''
  if (unit === 'AUD' || unit === currency) return num(v, 0) // the currency is in the heading
  return Number.isInteger(v) || Math.abs(v) >= 100 ? num(v, 0) : smart(v)
}

function Matrix({ name, currency }: { name: string; currency: string }) {
  const { go } = useApp()
  const fieldInfo = useFields()
  const [measure, setMeasure] = useState<string | null>(null)
  const [all, setAll] = useState(false)
  const { data, error } = useData<Schedule>(`/api/schedule/${name}?${measure ? `measure=${measure}&` : ''}all_rows=${all}`)
  if (error) return <div className="error-box">{error}</div>
  if (!data) return <div className="empty">Loading…</div>
  const unit = unitLabel(data.unit)
  const open = (row: string, period: string) => go('grid', { entity: data.entity, key: `${row}|${period}`, field: data.field })
  const copy = () => {
    const head = ['Key', 'Description', 'Group', ...data.periods.map((p) => p.label), data.total === 'peak' ? 'Peak' : 'Total']
    const body = data.rows.map((r) => [r.key, r.label, r.group, ...r.values.map((v) => (v ?? '').toString()), String(r.total)])
    void navigator.clipboard.writeText([head, ...body].map((r) => r.join('\t')).join('\n'))
  }
  // Stacked by group, so the chart reads like the schedule: what is on site, period by period.
  const groups = [...new Set(data.rows.map((r) => r.group || 'Other'))]
  const option = {
    tooltip: { trigger: 'axis' },
    legend: { top: 0, right: 10, type: 'scroll' },
    grid: { left: 60, right: 20, top: 36, bottom: 50 },
    xAxis: { type: 'category', data: data.periods.map((p) => p.label), axisLabel: { rotate: 45, fontSize: 10 } },
    yAxis: { type: 'value', name: unit },
    series: groups.map((g) => ({
      name: g, type: 'bar', stack: 'all',
      data: data.periods.map((_, c) => data.rows.filter((r) => (r.group || 'Other') === g).reduce((a, r) => a + (r.values[c] ?? 0), 0)),
    })),
  }
  return (
    <div className="stack">
      <Card title={<span className="row"><CalendarRange size={16} />{data.title}</span>}
        hint={`${data.label} (${data.unit === 'AUD' ? currency : unit || 'count'}) by period · click a cell to see how it is calculated`}
        actions={<div className="row"><button className="btn small" onClick={copy} title="Copy the table to paste into Excel"><Copy size={14} />Copy</button><ExportAll /></div>}>
        <div className="row" style={{ gap: 14, marginBottom: 8 }}>
          <label className="row small">Show
            <select className="input" style={{ padding: "4px 8px" }} value={data.field} onChange={(e) => setMeasure(e.target.value)} aria-label="Measure" {...fieldTip(fieldInfo(data.entity, data.field), currency)}>
              {data.measures.map((m) => <option key={m.field} value={m.field}>{m.label}</option>)}
            </select>
          </label>
          <label className="row small"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />Show rows with no values</label>
        </div>
        <Chart option={option} className="chart short" />
      </Card>
      <Card pad={false}>
        <div style={{ overflow: 'auto', maxHeight: 'calc(100vh - 520px)', minHeight: 240 }}>
          <table className="t schedule">
            <thead>
              <tr>
                <th className="stick" data-tip-title={data.title} data-tip={`One row per ${data.item_entity === 'Labour' ? 'Labour position' : data.item_entity === 'EquipmentModel' ? 'equipment model' : 'item'}, grouped as shown under its name. Click a cell to see how it is calculated.`}>Item</th>
                {data.periods.map((p) => <th key={p.key} className={'num' + (p.phase === 'Pre-project' ? ' pre' : '')} data-tip-title={p.label} data-tip={`${data.label} in this period. ${p.phase}, period ${p.number}.`} data-tip-meta={fieldInfo(data.entity, data.field)?.help ?? ''}>{p.label}</th>)}
                <th className="num">{data.total === 'peak' ? 'Peak' : 'Total'}</th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map((r) => (
                <tr key={r.key}>
                  <td className="stick nowrap" title={r.key}>{r.label} <span className="small faint">{r.group}</span></td>
                  {r.values.map((v, c) => (
                    <td key={c} className={'num click' + (r.errors.includes(c) ? ' up' : '') + (v ? '' : ' faint')} onClick={() => open(r.key, data.periods[c].key)}>
                      {r.errors.includes(c) ? '#ERROR' : v ? fmt(v, data.unit, currency) : '–'}
                    </td>
                  ))}
                  <td className="num"><b>{fmt(r.total, data.unit, currency)}</b></td>
                </tr>
              ))}
              <tr className="total">
                <td className="stick">{data.total === 'peak' ? 'Total on site' : 'Total'}</td>
                {data.column_totals.map((v, c) => <td key={c} className="num">{v ? fmt(v, data.unit, currency) : '–'}</td>)}
                <td className="num">{fmt(data.grand_total, data.unit, currency)}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  )
}

function DayworksView({ currency }: { currency: string }) {
  const { go } = useApp()
  const { data, error } = useData<Dayworks[]>('/api/dayworks')
  if (error) return <div className="error-box">{error}</div>
  if (!data) return <div className="empty">Loading…</div>
  return (
    <Card title="Dayworks Rates" hint="Sell rates per hour for work instructed outside the Schedule of Rates. Standby pays ownership only."
      actions={<div className="row"><button className="btn small" onClick={() => go('grid', { entity: 'DayworksItem' })}>Edit items</button><ExportAll /></div>} pad={false}>
      <table className="t">
        <thead><tr><th>Item</th><th>Description</th><th>Labour or Equipment</th><th className="num">Dayworks Rate ({currency}/h)</th><th className="num">Standby Rate ({currency}/h)</th></tr></thead>
        <tbody>
          {data.map((d) => (
            <tr key={d.key} className="click" onClick={() => go('grid', { entity: 'DayworksItem', key: d.key, field: 'dayworks_rate' })}>
              <td className="mono">{d.key}</td>
              <td>{d.description}</td>
              <td className="muted">{d.equipment ? `Equipment ${d.equipment}` : d.labour ? `Labour ${d.labour}` : '–'}</td>
              <td className="num"><b>{d.dayworks_rate === null ? <span className="up">#ERROR</span> : num(d.dayworks_rate, 2)}</b></td>
              <td className="num">{d.standby_rate === null ? <span className="up">#ERROR</span> : num(d.standby_rate, 2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  )
}

function ExportAll() {
  return <button className="btn small primary" onClick={() => api.download('/api/export/schedules.xlsx', 'Schedules.xlsx')} title="Every schedule and the dayworks rates, one sheet each"><Download size={14} />Export to Excel</button>
}
