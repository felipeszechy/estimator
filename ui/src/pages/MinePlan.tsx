import { ChevronDown, ChevronRight, Columns3, Copy, Filter, Layers, X } from 'lucide-react'
import { Fragment, useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { Chart, palette } from '../components/Chart'
import { fieldTip, useFields } from '../components/Tips'
import { Card } from '../components/ui'
import { num, smart, unitLabel } from '../format'
import { useApp, useData } from '../state'

interface Field { field: string; label: string; unit: string; input: boolean }
interface Row { key: string; attrs: Record<string, string>; fields: Record<string, number | null>; values: (number | null)[]; errors: number[]; quantity_keys: string[][] }
interface Plan {
  measure: Field
  measures: Field[]
  block_fields: Field[]
  available_block_fields: Field[]
  attributes: { name: string; label: string }[]
  periods: { key: string; label: string; phase: string; number: number }[]
  rows: Row[]
  time_based: (Field & { values: (number | null)[] })[]
}

const DEFAULT_FIELDS = ['volume', 'truck_cycle_time', 'loaded_haul_distance', 'load_and_haul_rate', 'drill_and_blast_rate']
const MAX_ROWS = 400

function fmt(v: number | null | undefined, unit: string, currency: string): string {
  if (v === null || v === undefined) return ''
  if (unit === 'AUD' || unit === currency) return num(v, 0)
  return Number.isInteger(v) || Math.abs(v) >= 100 ? num(v, 0) : smart(v)
}
const sum = (xs: (number | null)[]) => xs.reduce<number>((a, v) => a + (v ?? 0), 0)

// One attribute filter: a list of values to tick; nothing ticked means every value.
export function FilterMenu({ label, values, chosen, onChange }: { label: string; values: string[]; chosen: string[]; onChange: (v: string[]) => void }) {
  const active = chosen.length > 0
  return (
    <details className={'fmenu' + (active ? ' on' : '')}>
      <summary>{label}{active ? `: ${chosen.length === 1 ? chosen[0] : `${chosen.length} of ${values.length}`}` : ''}<ChevronDown size={12} /></summary>
      <div className="fmenu-list">
        <div className="row small" style={{ justifyContent: 'space-between' }}>
          <button className="btn small" onClick={() => onChange([])}>All</button>
          <span className="muted">{values.length} values</span>
        </div>
        {values.map((v) => (
          <label key={v} className="row small">
            <input type="checkbox" checked={chosen.includes(v)} onChange={(e) => onChange(e.target.checked ? [...chosen, v] : chosen.filter((x) => x !== v))} />
            {v || '(blank)'}
          </label>
        ))}
      </div>
    </details>
  )
}

export interface PlanView { title: string; hint: string; measure: string; fields: string[]; groupBy: string; filters?: Record<string, string[]> }
const MINE_PLAN: PlanView = { title: 'Mine Plan', hint: 'blocks and their physical results, with the mining schedule by period, in one table', measure: 'volume', fields: DEFAULT_FIELDS, groupBy: '' }

export function MinePlan({ view: preset = MINE_PLAN }: { view?: PlanView }) {
  const { session, go, mutate, toast } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const ro = session?.project?.read_only
  const fieldInfo = useFields()
  const [measure, setMeasure] = useState(preset.measure)
  const [fields, setFields] = useState<string[]>(preset.fields)
  const { data, error } = useData<Plan>(`/api/mine-plan?measure=${measure}&fields=${fields.join(',')}`)
  const [filters, setFilters] = useState<Record<string, string[]>>(preset.filters ?? {})
  const [find, setFind] = useState('')
  const [groupBy, setGroupBy] = useState(preset.groupBy)
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set())
  const [range, setRange] = useState<[number, number] | null>(null)
  const [editing, setEditing] = useState<{ row: string; col: number; text: string } | null>(null)
  const [showAll, setShowAll] = useState(false)
  // A filter menu closes when you click anywhere else, as a drop-down does.
  useEffect(() => {
    const close = (e: MouseEvent) => document.querySelectorAll('details.fmenu[open]').forEach((d) => { if (!d.contains(e.target as Node)) d.removeAttribute('open') })
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  const view = useMemo(() => {
    if (!data) return null
    const options: Record<string, string[]> = {}
    for (const a of data.attributes) options[a.name] = [...new Set(data.rows.map((r) => r.attrs[a.name] ?? ''))].sort()
    const q = find.trim().toLowerCase()
    const rows = data.rows.filter((r) =>
      (!q || r.key.toLowerCase().includes(q)) &&
      Object.entries(filters).every(([k, vs]) => vs.length === 0 || vs.includes(r.attrs[k] ?? '')))
    const [from, to] = range ?? [0, data.periods.length - 1]
    const cols = data.periods.map((_, i) => i).filter((i) => i >= from && i <= to)
    const groups = new Map<string, Row[]>()
    for (const r of rows) {
      const g = groupBy ? r.attrs[groupBy] || '(blank)' : ''
      if (!groups.has(g)) groups.set(g, [])
      groups.get(g)!.push(r)
    }
    return { options, rows, cols, groups: [...groups.entries()].sort((a, b) => a[0].localeCompare(b[0])) }
  }, [data, filters, find, groupBy, range])

  if (error) return <div className="page"><div className="error-box">{error}</div></div>
  if (!data || !view) return <div className="page empty">Loading…</div>

  const unit = data.measure.unit
  const editable = data.measure.input && !ro
  const rowTotal = (r: Row) => sum(view.cols.map((c) => r.values[c]))
  const colTotal = (rows: Row[], c: number) => sum(rows.map((r) => r.values[c]))
  const allTotal = sum(data.rows.map((r) => sum(r.values)))
  const shownTotal = sum(view.rows.map(rowTotal))
  const nFilters = Object.values(filters).filter((v) => v.length).length + (find ? 1 : 0)
  const openCell = (r: Row, c: number) => {
    const keys = r.quantity_keys[c]
    if (keys.length) go('grid', { entity: 'BlockQuantity', key: keys[0], field: data.measure.field })
    else go('grid', { entity: 'Block', key: r.key, field: data.measure.field in r.fields ? data.measure.field : undefined })
  }

  const commit = async () => {
    if (!editing) return
    const r = data.rows.find((x) => x.key === editing.row)!
    const period = data.periods[editing.col]
    const keys = r.quantity_keys[editing.col]
    const text = editing.text.trim()
    setEditing(null)
    const value = text === '' ? 0 : Number(text.replace(/,/g, ''))
    if (Number.isNaN(value)) { toast(`'${text}' is not a number`, true); return }
    if ((r.values[editing.col] ?? 0) === value) return
    if (keys.length > 1) {
      toast(`${r.key} has ${keys.length} schedule rows in ${period.label}: edit them in the Database view`)
      go('grid', { entity: 'BlockQuantity', key: keys[0], field: data.measure.field })
      return
    }
    const reason = `Mine Plan: ${r.key}, ${period.label}`
    if (keys.length === 1) {
      await mutate(() => api.post('/api/cell', { entity: 'BlockQuantity', key: keys[0], field: data.measure.field, value, reason }),
        `${r.key} ${period.label} set to ${num(value, 0)}; estimate recalculated`)
    } else if (value !== 0) {
      await mutate(() => api.post('/api/row', { entity: 'BlockQuantity', reason, row: { key: `${r.key}|${period.key}`, block: r.key, period: period.key, [data.measure.field]: value } }),
        `${r.key} scheduled in ${period.label}; estimate recalculated`)
    }
  }

  const copy = () => {
    const head = ['Block', ...data.attributes.map((a) => a.label), ...data.block_fields.map((f) => f.label), ...view.cols.map((c) => data.periods[c].label), 'Total']
    const body = view.rows.map((r) => [r.key, ...data.attributes.map((a) => r.attrs[a.name]), ...data.block_fields.map((f) => String(r.fields[f.field] ?? '')), ...view.cols.map((c) => String(r.values[c] ?? '')), String(rowTotal(r))])
    void navigator.clipboard.writeText([head, ...body].map((x) => x.join('\t')).join('\n'))
    toast(`${view.rows.length} blocks copied`)
  }

  // Chart: the measure by period, stacked by the grouping (or one series when not grouped).
  const option = {
    tooltip: { trigger: 'axis' },
    legend: { top: 0, right: 10, type: 'scroll' },
    color: palette,
    grid: { left: 70, right: 20, top: 34, bottom: 46 },
    xAxis: { type: 'category', data: view.cols.map((c) => data.periods[c].label), axisLabel: { rotate: 45, fontSize: 10 } },
    yAxis: { type: 'value', name: unitLabel(unit) },
    series: view.groups.map(([g, rows]) => ({ name: g || data.measure.label, type: 'bar', stack: 'all', data: view.cols.map((c) => colTotal(rows, c)) })),
  }

  let shown = 0
  const limit = showAll ? Infinity : MAX_ROWS
  const nCols = 1 + data.block_fields.length + view.cols.length + 1

  return (
    <div className={preset === MINE_PLAN ? 'page' : ''}>
      <div className="stack">
        <Card title={<span className="row"><Layers size={16} />{preset.title}</span>}
          hint={preset.hint}
          actions={<div className="row"><button className="btn small" onClick={copy} title="Copy the blocks shown to paste into Excel"><Copy size={14} />Copy</button></div>}>
          <div className="row wrap" style={{ gap: 10, marginBottom: 10 }}>
            <label className="row small">Show
              <select className="input" style={{ padding: '4px 8px' }} value={data.measure.field} onChange={(e) => setMeasure(e.target.value)} aria-label="Measure" {...fieldTip(fieldInfo('BlockQuantity', data.measure.field), cur)}>
                {data.measures.map((m) => <option key={m.field} value={m.field}>{m.label}{m.input ? ' (input)' : ''}</option>)}
              </select>
            </label>
            <label className="row small">Group by
              <select className="input" style={{ padding: '4px 8px' }} value={groupBy} onChange={(e) => { setGroupBy(e.target.value); setCollapsed(new Set()) }}>
                <option value="">No grouping</option>
                {data.attributes.map((a) => <option key={a.name} value={a.name}>{a.label}</option>)}
              </select>
            </label>
            <label className="row small">Periods
              <select className="input" style={{ padding: '4px 8px' }} value={range?.[0] ?? 0} onChange={(e) => setRange([Number(e.target.value), range?.[1] ?? data.periods.length - 1])}>
                {data.periods.map((p, i) => <option key={p.key} value={i}>{p.label}</option>)}
              </select>
              to
              <select className="input" style={{ padding: '4px 8px' }} value={range?.[1] ?? data.periods.length - 1} onChange={(e) => setRange([range?.[0] ?? 0, Number(e.target.value)])}>
                {data.periods.map((p, i) => <option key={p.key} value={i}>{p.label}</option>)}
              </select>
            </label>
            <details className="fmenu">
              <summary><Columns3 size={13} />Block columns ({fields.length})<ChevronDown size={12} /></summary>
              <div className="fmenu-list" style={{ maxHeight: 340 }}>
                {data.available_block_fields.map((f) => (
                  <label key={f.field} className="row small">
                    <input type="checkbox" checked={fields.includes(f.field)} onChange={(e) => setFields(e.target.checked ? [...fields, f.field] : fields.filter((x) => x !== f.field))} />
                    {f.label}{f.input ? '' : <span className="faint">&nbsp;calculated</span>}
                  </label>
                ))}
              </div>
            </details>
          </div>
          <div className="row wrap" style={{ gap: 6, marginBottom: 10 }}>
            <Filter size={14} className="muted" />
            <input className="input" style={{ width: 150, padding: '4px 8px' }} placeholder="Find a block" value={find} onChange={(e) => setFind(e.target.value)} />
            {data.attributes.map((a) => (
              <FilterMenu key={a.name} label={a.label} values={view.options[a.name]} chosen={filters[a.name] ?? []}
                onChange={(v) => setFilters({ ...filters, [a.name]: v })} />
            ))}
            {nFilters > 0 && <button className="btn small" onClick={() => { setFilters({}); setFind('') }}><X size={12} />Clear filters</button>}
          </div>
          <div className="row small muted" style={{ gap: 18, marginBottom: 6 }}>
            <span><b>{view.rows.length}</b> of {data.rows.length} blocks</span>
            <span>{data.measure.label}: <b>{fmt(shownTotal, unit, cur)}</b> {unit === 'AUD' ? cur : unitLabel(unit)}{allTotal ? ` · ${num((shownTotal / allTotal) * 100, 1)}% of all blocks` : ''}</span>
            {editable && <span>Click a period cell to type a new value; the whole estimate recalculates at once.</span>}
          </div>
          <Chart option={option} className="chart short" />
        </Card>

        <Card pad={false}>
          <div style={{ overflow: 'auto', maxHeight: 'calc(100vh - 220px)', minHeight: 260 }}>
            <table className="t schedule mineplan">
              <thead>
                <tr>
                  <th className="stick" data-tip-title="Block" data-tip="Block of the mine plan: a parcel of one material, on one bench, mined by one fleet. Click a block to open it in the Database view. The line below the code shows pit, bench, material and fleet.">Block</th>
                  {data.block_fields.map((f) => <th key={f.field} className="num bf" {...fieldTip(fieldInfo('Block', f.field), cur)}>{f.label}<div className="faint">{f.unit === 'AUD' ? cur : unitLabel(f.unit)}</div></th>)}
                  {view.cols.map((c) => { const p = data.periods[c]; return <th key={p.key} className={'num' + (p.phase === 'Pre-project' ? ' pre' : '')} data-tip={`${data.measure.label} of each block in this period. ${p.phase}, period ${p.number}.`} data-tip-title={p.label} {...(fieldInfo('BlockQuantity', data.measure.field)?.help ? { 'data-tip-meta': fieldInfo('BlockQuantity', data.measure.field)!.help! } : {})}>{p.label}</th> })}
                  <th className="num">Total</th>
                </tr>
              </thead>
              <tbody>
                {view.groups.map(([g, rows]) => {
                  const closed = collapsed.has(g)
                  return (
                    <Fragment key={g}>
                      {groupBy && (
                        <tr className="group click" onClick={() => { const n = new Set(collapsed); if (closed) n.delete(g); else n.add(g); setCollapsed(n) }}>
                          <td className="stick">{closed ? <ChevronRight size={13} /> : <ChevronDown size={13} />} <b>{g}</b> <span className="faint">{rows.length} blocks</span></td>
                          {data.block_fields.map((f) => <td key={f.field} className="num bf">{f.field === 'volume' ? fmt(sum(rows.map((r) => r.fields.volume)), '', cur) : ''}</td>)}
                          {view.cols.map((c) => { const v = colTotal(rows, c); return <td key={c} className={'num' + (v ? '' : ' faint')}>{v ? fmt(v, unit, cur) : '–'}</td> })}
                          <td className="num"><b>{fmt(sum(rows.map(rowTotal)), unit, cur)}</b></td>
                        </tr>
                      )}
                      {!closed && rows.map((r) => {
                        if (shown >= limit) return null
                        shown += 1
                        return (
                          <tr key={r.key}>
                            <td className="stick">
                              <div className="click mono" title="Open the block in the Database view" onClick={() => go('grid', { entity: 'Block', key: r.key })}>{r.key}</div>
                              <div className="small faint">{[r.attrs.pit, r.attrs.bench, r.attrs.material, r.attrs.fleet].filter(Boolean).join(' · ')}</div>
                            </td>
                            {data.block_fields.map((f) => (
                              <td key={f.field} className="num bf click" onClick={() => go('grid', { entity: 'Block', key: r.key, field: f.field })}>{fmt(r.fields[f.field], f.unit, cur)}</td>
                            ))}
                            {view.cols.map((c) => {
                              const v = r.values[c]
                              const err = r.errors.includes(c)
                              if (editing && editing.row === r.key && editing.col === c) {
                                return (
                                  <td key={c} className="num editing">
                                    <input autoFocus className="cell-input" value={editing.text} onChange={(e) => setEditing({ ...editing, text: e.target.value })}
                                      onBlur={() => void commit()} onKeyDown={(e) => { if (e.key === 'Enter') void commit(); if (e.key === 'Escape') setEditing(null) }} />
                                  </td>
                                )
                              }
                              return (
                                <td key={c} className={'num click' + (err ? ' up' : '') + (v ? '' : ' faint') + (editable ? ' editable' : '')}
                                  title={editable ? 'Click to type; double-click to see it in the Database view' : 'See how it is calculated'}
                                  onClick={() => (editable ? setEditing({ row: r.key, col: c, text: v ? String(v) : '' }) : openCell(r, c))}
                                  onDoubleClick={() => openCell(r, c)}>
                                  {err ? '#ERROR' : v ? fmt(v, unit, cur) : '–'}
                                </td>
                              )
                            })}
                            <td className="num"><b>{fmt(rowTotal(r), unit, cur)}</b></td>
                          </tr>
                        )
                      })}
                    </Fragment>
                  )
                })}
                {shown >= limit && <tr><td colSpan={nCols} className="small">Showing the first {MAX_ROWS} blocks. <button className="btn small" onClick={() => setShowAll(true)}>Show all {view.rows.length}</button> or narrow the filters.</td></tr>}
                <tr className="total">
                  <td className="stick">{nFilters ? 'Blocks shown' : 'Total'}</td>
                  {data.block_fields.map((f) => <td key={f.field} className="num bf">{f.field === 'volume' ? fmt(sum(view.rows.map((r) => r.fields.volume)), '', cur) : ''}</td>)}
                  {view.cols.map((c) => { const v = colTotal(view.rows, c); return <td key={c} className="num">{v ? fmt(v, unit, cur) : '–'}</td> })}
                  <td className="num">{fmt(shownTotal, unit, cur)}</td>
                </tr>
              </tbody>
              <tbody className="timebased">
                <tr className="section"><td className="stick" colSpan={1 + data.block_fields.length}><b>Time-based results</b> <span className="faint">by period, for the whole project (block filters do not apply)</span></td>{view.cols.map((c) => <td key={c} />)}<td /></tr>
                {data.time_based.map((t) => (
                  <tr key={t.field} className="click" onClick={() => go('grid', { entity: 'Period', field: t.field })}>
                    <td className="stick" {...fieldTip(fieldInfo('Period', t.field), cur)}>{t.label} <span className="faint">{t.unit === 'AUD' ? cur : unitLabel(t.unit)}</span></td>
                    {data.block_fields.map((f) => <td key={f.field} className="bf" />)}
                    {view.cols.map((c) => <td key={c} className={'num' + (t.values[c] ? '' : ' faint')}>{t.values[c] ? fmt(t.values[c], t.unit, cur) : '–'}</td>)}
                    <td className="num"><b>{['equipment_units', 'headcount'].includes(t.field) ? `peak ${fmt(Math.max(...view.cols.map((c) => t.values[c] ?? 0)), t.unit, cur)}` : fmt(sum(view.cols.map((c) => t.values[c])), t.unit, cur)}</b></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </div>
  )
}
