// Model View: the estimate laid out as the engineer sees it, in one grid.
//
//   Item | Schedule by period (volume, tonnes, hours, cost...) | Item physicals (inputs) | Physical base calculations
//        | Time-based calculations by period (under the same period columns)
//
// One row per schedule item (a block: bench, material, weathering...). The schedule moves the physical base
// to the time base and back. Every value is read from the same tables as the Database view, and a change typed
// here recalculates everything.
import { ChevronDown, ChevronRight, Columns3, Copy, Filter, X } from 'lucide-react'
import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { fieldTip, useFields } from '../components/Tips'
import type { AuditTarget } from '../components/AuditPanel'
import { CellAudit, SidePanel, useAuditor } from '../components/AuditPanel'
import { num, smart, unitLabel } from '../format'
import { useApp, useData } from '../state'
import { FilterMenu } from './MinePlan'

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
  available_time_fields: Field[]
}

// Areas of the estimate: each one is the same grid with the schedule measure, physicals, calculations and
// time-based rows that matter for it, so the whole model never has to be read at once.
interface Area { id: string; label: string; short?: string; measure: string; groupBy: string; inputs: string[]; calcs: string[]; time: string[] }
const HAUL_IN = ['loaded_haul_distance', 'unloaded_haul_distance', 'loaded_travel_time', 'unloaded_travel_time', 'other_cycle_time']
const AREAS: Area[] = [
  { id: 'overview', label: 'Overview', measure: 'volume', groupBy: 'bench', inputs: [...HAUL_IN, 'blast_share'],
    calcs: ['volume', 'wet_mass', 'load_and_haul_rate', 'drill_and_blast_rate', 'direct_rate', 'direct_cost'],
    time: ['volume', 'equipment_units', 'headcount', 'variable_cost', 'fixed_cost', 'establishment_cost', 'total_cost', 'sell_value'] },
  { id: 'haul', label: 'Load and Haul', short: 'Load & Haul', measure: 'volume', groupBy: 'fleet', inputs: [...HAUL_IN, 'loader_efficiency_override', 'truck_efficiency_override'],
    calcs: ['wet_mass', 'bucket_load', 'passes', 'truck_load', 'load_time', 'truck_cycle_time', 'loader_productivity', 'truck_productivity',
      'trucks_required', 'trucks_assigned', 'loader_hours', 'truck_hours', 'loader_cost', 'truck_cost', 'ancillary_cost', 'load_and_haul_cost', 'load_and_haul_rate'],
    time: ['volume', 'average_haul_distance', 'loader_hours', 'truck_hours', 'average_loaders', 'average_trucks', 'load_and_haul_cost'] },
  { id: 'blast', label: 'Drill and Blast', short: 'Drill & Blast', measure: 'blasted_volume', groupBy: 'blast_pattern', inputs: ['blast_share', 'presplit_area'],
    calcs: ['blasted_volume', 'drill_holes', 'drill_metres', 'drill_hours', 'explosive_mass', 'drill_cost', 'blasting_cost',
      'presplit_drill_metres', 'presplit_drill_hours', 'presplit_cost', 'drill_and_blast_cost', 'drill_and_blast_rate'],
    time: ['drill_metres', 'drill_hours', 'explosive_mass', 'drill_and_blast_cost'] },
  { id: 'fleet', label: 'Equipment and Support', short: 'Equipment', measure: 'volume', groupBy: 'fleet', inputs: [],
    calcs: ['trucks_assigned', 'loader_hours', 'truck_hours', 'ancillary_cost'],
    time: ['equipment_units', 'equipment_hours', 'fuel_litres', 'capital_expenditure', 'equipment_mobilisation_cost', 'equipment_fixed_cost', 'support_equipment_cost', 'misc_cost'] },
  { id: 'people', label: 'People and Overheads', short: 'People', measure: 'volume', groupBy: 'bench', inputs: [], calcs: ['volume'],
    time: ['headcount', 'labour_hours', 'mandays', 'camp_mandays', 'round_trips', 'manning_cost', 'indirect_cost', 'establishment_cost'] },
  { id: 'cost', label: 'Cost', measure: 'load_and_haul_cost', groupBy: 'bench', inputs: [],
    calcs: ['volume', 'load_and_haul_cost', 'drill_and_blast_cost', 'direct_cost', 'load_and_haul_rate', 'drill_and_blast_rate', 'direct_rate'],
    time: ['variable_cost', 'fixed_cost', 'establishment_cost', 'total_cost', 'sell_value'] },
]
// Quantities that add up over items; rates, times and distances do not, so their subtotal is left blank.
const ADDS = new Set(['bcm', 'wmt', 'dmt', 'lcm', 'h', 'm', 'kg', 'AUD', 't', 'm**2'])
const PEAK = new Set(['equipment_units', 'headcount'])
const MAX_ROWS = 400

const sum = (xs: (number | null | undefined)[]) => xs.reduce<number>((a, v) => a + (v ?? 0), 0)
function fmt(v: number | null | undefined, unit: string, currency: string): string {
  if (v === null || v === undefined) return ''
  if (unit === 'AUD' || unit === currency) return num(v, 0)
  return Number.isInteger(v) || Math.abs(v) >= 100 ? num(v, 0) : smart(v)
}
const unitText = (u: string, cur: string) => (u === 'AUD' ? cur : unitLabel(u))

type Edit = { kind: 'field' | 'period'; row: string; col: string | number; text: string }

export function ModelView() {
  const { session, go, mutate, toast } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const ro = !!session?.project?.read_only
  const fieldInfo = useFields()
  const [area, setArea] = useState(AREAS[0].id)
  const [measure, setMeasure] = useState(AREAS[0].measure)
  const [inputs, setInputs] = useState<string[]>(AREAS[0].inputs)
  const [calcs, setCalcs] = useState<string[]>(AREAS[0].calcs)
  const [time, setTime] = useState<string[]>(AREAS[0].time)
  const plan = useData<Plan>(`/api/mine-plan?measure=${measure}&fields=${[...inputs, ...calcs].join(',')}&time=${time.join(',')}`)
  const data = plan.data
  const [filters, setFilters] = useState<Record<string, string[]>>({})
  const [find, setFind] = useState('')
  const [groupBy, setGroupBy] = useState(AREAS[0].groupBy)
  const pickArea = (a: Area) => { setArea(a.id); setMeasure(a.measure); setInputs(a.inputs); setCalcs(a.calcs); setTime(a.time); setGroupBy(a.groupBy); setCollapsed(new Set()) }
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set())
  const [range, setRange] = useState<[number, number] | null>(null)
  // The cell in focus: its item row and its period column light up across the whole grid, the time-based rows included.
  const [focus, setFocus] = useState<{ row: string | null; col: number | null }>({ row: null, col: null })
  const [edit, setEdit] = useState<Edit | null>(null)
  const [showAll, setShowAll] = useState(false)
  // The cell the auditor explains.
  const [sel, setSel] = useState<AuditTarget | null>(null)
  const [auditor, toggleAuditor] = useAuditor()
  const settled = useRef(false)
  const gridRef = useRef<HTMLDivElement>(null)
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
    const rows = data.rows.filter((r) => (!q || r.key.toLowerCase().includes(q)) &&
      Object.entries(filters).every(([k, vs]) => vs.length === 0 || vs.includes(r.attrs[k] ?? '')))
    const [from, to] = range ?? [0, data.periods.length - 1]
    const cols = data.periods.map((_, i) => i).filter((i) => i >= from && i <= to)
    const groups = new Map<string, Row[]>()
    for (const r of rows) {
      const g = groupBy ? r.attrs[groupBy] || '(blank)' : ''
      if (!groups.has(g)) groups.set(g, [])
      groups.get(g)!.push(r)
    }
    // Benches read from the top down, as in the pit; other groupings alphabetically.
    const numeric = (s: string) => s !== '' && !Number.isNaN(Number(s))
    const sorted = [...groups.entries()].sort((a, b) => (groupBy === 'bench' && numeric(a[0]) && numeric(b[0]) ? Number(b[0]) - Number(a[0]) : a[0].localeCompare(b[0])))
    const ins = data.block_fields.filter((f) => f.input)
    const outs = data.block_fields.filter((f) => !f.input)
    return { options, rows, cols, groups: sorted, ins, outs }
  }, [data, filters, find, groupBy, range])

  if (plan.error) return <div className="page"><div className="error-box">{plan.error}</div></div>
  if (!data || !view) return <div className="page empty">Loading…</div>

  const m = data.measure
  const scheduleEditable = m.field === 'volume' && !ro
  const nFilters = Object.values(filters).filter((v) => v.length).length + (find ? 1 : 0)
  const rowTotal = (r: Row) => sum(view.cols.map((c) => r.values[c]))
  const colTotal = (rows: Row[], c: number) => sum(rows.map((r) => r.values[c]))
  const nPhys = view.ins.length + view.outs.length

  const commit = async () => {
    if (!edit) return
    const e = edit
    setEdit(null)
    const text = e.text.trim()
    const r = data.rows.find((x) => x.key === e.row)
    if (!r) return
    if (e.kind === 'field') {
      const f = data.block_fields.find((x) => x.field === e.col)
      if (!f || String(r.fields[f.field] ?? '') === text) return
      await mutate(() => api.post('/api/cell', { entity: 'Block', key: r.key, field: f.field, value: text === '' ? null : text, reason: 'Model View' }),
        `${r.key} ${f.label} changed; estimate recalculated`)
      return
    }
    const c = Number(e.col)
    const period = data.periods[c]
    const keys = r.quantity_keys[c]
    const value = text === '' ? 0 : Number(text.replace(/,/g, ''))
    if (Number.isNaN(value)) { toast(`'${text}' is not a number`, true); return }
    if ((r.values[c] ?? 0) === value) return
    const reason = `Model View: ${r.key}, ${period.label}`
    if (keys.length > 1) { toast(`${r.key} has ${keys.length} schedule rows in ${period.label}: change them in the Database view`, true); return }
    if (keys.length === 1 && value === 0) {
      await mutate(() => api.post('/api/row/delete', { entity: 'BlockQuantity', key: keys[0], field: '', reason }), `${r.key} taken out of ${period.label}; estimate recalculated`)
    } else if (keys.length === 1) {
      await mutate(() => api.post('/api/cell', { entity: 'BlockQuantity', key: keys[0], field: 'volume', value, reason }), `${r.key} ${period.label} set to ${num(value, 0)} bcm; estimate recalculated`)
    } else if (value !== 0) {
      await mutate(() => api.post('/api/row', { entity: 'BlockQuantity', reason, row: { key: `${r.key}|${period.key}`, block: r.key, period: period.key, volume: value } }),
        `${r.key} scheduled in ${period.label}; estimate recalculated`)
    }
  }
  const editor = () => (
    <input autoFocus className="cell-input" value={edit!.text} onChange={(e) => setEdit({ ...edit!, text: e.target.value })}
      onFocus={() => { settled.current = false }}
      onBlur={() => { if (!settled.current) void commit() }}
      onKeyDown={(e) => {
        if (e.key === 'Enter') { settled.current = true; void commit() }
        if (e.key === 'Escape') { settled.current = true; setEdit(null) }
      }} />
  )

  const copy = () => {
    const head = ['Item', ...data.attributes.map((a) => a.label), ...view.cols.map((c) => data.periods[c].label), 'Total',
      ...[...view.ins, ...view.outs].map((f) => `${f.label} (${unitText(f.unit, cur)})`)]
    const body = view.rows.map((r) => [r.key, ...data.attributes.map((a) => r.attrs[a.name]), ...view.cols.map((c) => String(r.values[c] ?? '')), String(rowTotal(r)),
      ...[...view.ins, ...view.outs].map((f) => String(r.fields[f.field] ?? ''))])
    const time = data.time_based.map((t) => [t.label, ...data.attributes.map(() => ''), ...view.cols.map((c) => String(t.values[c] ?? '')), String(sum(view.cols.map((c) => t.values[c])))])
    void navigator.clipboard.writeText([head, ...body, [], ...time].map((x) => x.join('\t')).join('\n'))
    toast(`${view.rows.length} items and the time-based calculations copied`)
  }

  const colClass = (c: number) => (focus.col === c ? ' xcol' : '')
  const columnsMenu = (lists: [string, Field[], string[], (v: string[]) => void][]) => (
    <details className="fmenu">
      <summary title="Choose the physicals, calculations and time-based rows shown"><Columns3 size={13} />Columns ({lists.reduce((a, l) => a + l[2].length, 0)})<ChevronDown size={12} /></summary>
      <div className="fmenu-list mv-cols">
        {lists.map(([label, list, chosen, set]) => (
          <div key={label}>
            <div className="mv-cols-h">{label} <span className="faint">{chosen.length}</span></div>
            {list.map((f) => (
              <label key={f.field} className="row small">
                <input type="checkbox" checked={chosen.includes(f.field)} onChange={(e) => set(e.target.checked ? [...chosen, f.field] : chosen.filter((x) => x !== f.field))} />
                {f.label}
              </label>
            ))}
          </div>
        ))}
      </div>
    </details>
  )
  const goTo = (cls: string) => {
    const wrap = gridRef.current
    const th = wrap?.querySelector<HTMLElement>(`thead tr.bands th.${cls}`)
    const stick = wrap?.querySelector<HTMLElement>('thead th.stick')
    if (wrap && th) wrap.scrollTo({ left: wrap.scrollLeft + th.getBoundingClientRect().left - wrap.getBoundingClientRect().left - (stick?.offsetWidth ?? 0), behavior: 'smooth' })
  }
  const isSel = (entity: string, key: string | null, field: string | null) => !!sel && sel.entity === entity && sel.key === key && sel.field === field

  let shown = 0
  const limit = showAll ? Infinity : MAX_ROWS
  const physCells = (r: Row | null, rows: Row[]) => [...view.ins, ...view.outs].map((f, i) => {
    const first = i === 0 || i === view.ins.length ? ' bandstart' : ''
    const band = f.input ? ' band-i' : ' band-c'
    if (!r) return <td key={f.field} className={'num' + band + first}><b>{ADDS.has(f.unit) ? fmt(sum(rows.map((x) => x.fields[f.field])), f.unit, cur) : ''}</b></td>
    const v = r.fields[f.field]
    if (edit && edit.kind === 'field' && edit.row === r.key && edit.col === f.field) return <td key={f.field} className={'num editing' + band + first}>{editor()}</td>
    const can = f.input && !ro
    return (
      <td key={f.field} className={'num click' + band + first + (can ? ' editable' : '') + (isSel('Block', r.key, f.field) ? ' asel' : '')}
        title={can ? 'Item physical: click to type. Double-click: open it in the Database view' : 'Calculated from the item physicals: double-click to see how, in the Database view'}
        onClick={() => { setFocus({ row: r.key, col: null }); setSel({ entity: 'Block', key: r.key, field: f.field }); if (can) setEdit({ kind: 'field', row: r.key, col: f.field, text: v === null || v === undefined ? '' : String(v) }) }}
        onDoubleClick={() => go('grid', { entity: 'Block', key: r.key, field: f.field })}>
        {fmt(v, f.unit, cur)}
      </td>
    )
  })

  return (
    <div className="page fill">
      <div className="mv-bar">
        <div className="seg" role="tablist" aria-label="Area of the estimate">
          {AREAS.map((a) => <button key={a.id} role="tab" aria-selected={area === a.id} className={area === a.id ? 'active' : ''} title={a.label} onClick={() => pickArea(a)}>{a.short ?? a.label}</button>)}
        </div>
        <label>Schedule in
          <select className="input" style={{ maxWidth: 170 }} value={m.field} onChange={(e) => setMeasure(e.target.value)} {...fieldTip(fieldInfo('BlockQuantity', m.field), cur)}>
            {data.measures.map((x) => <option key={x.field} value={x.field}>{x.label} ({unitText(x.unit, cur)}){x.input ? ', typed' : ''}</option>)}
          </select>
        </label>
        <label>Group by
          <select className="input" style={{ maxWidth: 120 }} value={groupBy} onChange={(e) => { setGroupBy(e.target.value); setCollapsed(new Set()) }}>
            <option value="">None</option>
            {data.attributes.map((a) => <option key={a.name} value={a.name}>{a.label}</option>)}
          </select>
        </label>
        <label>Periods
          <select className="input" value={range?.[0] ?? 0} onChange={(e) => setRange([Number(e.target.value), range?.[1] ?? data.periods.length - 1])}>
            {data.periods.map((p, i) => <option key={p.key} value={i}>{p.label}</option>)}
          </select>
          to
          <select className="input" value={range?.[1] ?? data.periods.length - 1} onChange={(e) => setRange([range?.[0] ?? 0, Number(e.target.value)])}>
            {data.periods.map((p, i) => <option key={p.key} value={i}>{p.label}</option>)}
          </select>
        </label>
        {columnsMenu([
          ['Item physicals', data.available_block_fields.filter((f) => f.input), inputs, setInputs],
          ['Physical calculations', data.available_block_fields.filter((f) => !f.input), calcs, setCalcs],
          ['Time-based rows', data.available_time_fields, time, setTime],
        ])}
        <button className="btn small icon" onClick={copy} title="Copy the grid to paste into Excel"><Copy size={13} /></button>
      </div>
      <div className="mv-bar">
        <Filter size={13} className="muted" />
        <input className="input" style={{ width: 130 }} placeholder="Find an item" value={find} onChange={(e) => setFind(e.target.value)} />
        {data.attributes.map((a) => (
          <FilterMenu key={a.name} label={a.label} values={view.options[a.name]} chosen={filters[a.name] ?? []}
            onChange={(v) => setFilters({ ...filters, [a.name]: v })} />
        ))}
        {nFilters > 0 && <button className="btn small" onClick={() => { setFilters({}); setFind('') }}><X size={12} />Clear</button>}
        <span className="grow" />
        <span className="seg" title="Scroll the grid to a band">
          <button onClick={() => goTo('band-s')}>Schedule</button>
          <button onClick={() => goTo('band-i')}>Physicals</button>
          <button onClick={() => goTo('band-c')}>Calculations</button>
        </span>
      </div>
      <div className="mv-body">
        <div className="mv-wrap" ref={gridRef}>
            <table className="t schedule mineplan mv">
              <thead>
                <tr className="bands">
                  <th className="stick" rowSpan={2} title={scheduleEditable ? 'Scheduled volume and item physicals (white cells) are typed in place. Click a cell to light up its item and period and explain it in the auditor; double-click to open it in the Database view.' : 'Click a cell to explain it in the auditor; double-click to open it in the Database view.'}>Schedule item<div className="faint" style={{ fontWeight: 400 }}>{view.rows.length === data.rows.length ? `${data.rows.length} items` : `${view.rows.length} of ${data.rows.length} items`}{scheduleEditable ? ' · white cells are typed' : ''}</div></th>
                  <th className="band-s bandstart" colSpan={view.cols.length + 1}>Schedule: {m.label} <span className="faint">{unitText(m.unit, cur)}{m.input ? ', typed' : ', calculated'}</span></th>
                  {view.ins.length > 0 && <th className="band-i bandstart" colSpan={view.ins.length}>Item physicals <span className="faint">typed</span></th>}
                  {view.outs.length > 0 && <th className="band-c bandstart" colSpan={view.outs.length}>Physical base calculations</th>}
                </tr>
                <tr>
                  {view.cols.map((c, i) => { const p = data.periods[c]; return <th key={p.key} className={'num band-s' + (i === 0 ? ' bandstart' : '') + (p.phase === 'Pre-project' ? ' pre' : '') + colClass(c)} title={`${p.phase}, period ${p.number}`}>{p.label}</th> })}
                  <th className="num band-s">Total</th>
                  {[...view.ins, ...view.outs].map((f, i) => <th key={f.field} className={'num' + (f.input ? ' band-i' : ' band-c') + (i === 0 || i === view.ins.length ? ' bandstart' : '')} {...fieldTip(fieldInfo('Block', f.field), cur)}>{f.label}<div className="faint">{unitText(f.unit, cur)}</div></th>)}
                </tr>
              </thead>
              <tbody>
                {view.groups.map(([g, rows]) => {
                  const closed = collapsed.has(g)
                  return (
                    <Fragment key={g}>
                      {groupBy && (
                        <tr className="group click" onClick={() => { const n = new Set(collapsed); if (closed) n.delete(g); else n.add(g); setCollapsed(n) }}>
                          <td className="stick">{closed ? <ChevronRight size={13} /> : <ChevronDown size={13} />} <b>{data.attributes.find((a) => a.name === groupBy)?.label} {g}</b> <span className="faint">{rows.length}</span></td>
                          {view.cols.map((c, i) => { const v = colTotal(rows, c); return <td key={c} className={'num' + (i === 0 ? ' bandstart' : '') + colClass(c) + (v ? '' : ' faint')}>{v ? fmt(v, m.unit, cur) : '–'}</td> })}
                          <td className="num"><b>{fmt(sum(rows.map(rowTotal)), m.unit, cur)}</b></td>
                          {physCells(null, rows)}
                        </tr>
                      )}
                      {!closed && rows.map((r) => {
                        if (shown >= limit) return null
                        shown += 1
                        const xr = focus.row === r.key ? ' xrow' : ''
                        return (
                          <tr key={r.key} className={xr}>
                            <td className="stick click" title="Double-click: open the item in the Database view" onClick={() => { setFocus({ row: r.key, col: null }); setSel({ entity: 'Block', key: r.key, field: null, title: 'Schedule item', note: [r.attrs.bench && `Bench ${r.attrs.bench}`, r.attrs.material, r.attrs.weathering, r.attrs.fleet].filter(Boolean).join(' · ') }) }} onDoubleClick={() => go('grid', { entity: 'Block', key: r.key })}>
                              <span className="mono">{r.key}</span> <span className="small faint">{[r.attrs.weathering, r.attrs.fleet].filter(Boolean).join(' · ')}</span>
                            </td>
                            {view.cols.map((c, i) => {
                              const v = r.values[c]
                              const err = r.errors.includes(c)
                              if (edit && edit.kind === 'period' && edit.row === r.key && edit.col === c) return <td key={c} className={'num editing' + (i === 0 ? ' bandstart' : '')}>{editor()}</td>
                              return (
                                <td key={c} className={'num click' + (i === 0 ? ' bandstart' : '') + colClass(c) + (isSel('BlockQuantity', r.quantity_keys[c][0] ?? '', m.field) ? ' asel' : '') + (err ? ' up' : '') + (v ? '' : ' faint') + (scheduleEditable ? ' editable' : '')}
                                  title={scheduleEditable ? 'Click to type the volume of this item in this period; 0 or blank takes it out. Double-click: Database view' : 'Double-click to see how it is calculated'}
                                  onClick={() => { setFocus({ row: r.key, col: c }); const k = r.quantity_keys[c]; setSel(k.length ? { entity: 'BlockQuantity', key: k[0], field: m.field, note: k.length > 1 ? `${k.length} schedule rows in ${data.periods[c].label}: the first is shown` : undefined } : { entity: 'Block', key: r.key, field: null, title: 'Not scheduled', note: `${r.key} has nothing scheduled in ${data.periods[c].label}` }); if (scheduleEditable) setEdit({ kind: 'period', row: r.key, col: c, text: v ? String(v) : '' }) }}
                                  onDoubleClick={() => { const k = r.quantity_keys[c]; go('grid', k.length ? { entity: 'BlockQuantity', key: k[0], field: m.field } : { entity: 'Block', key: r.key }) }}>
                                  {err ? '#ERROR' : v ? fmt(v, m.unit, cur) : '–'}
                                </td>
                              )
                            })}
                            <td className="num"><b>{fmt(rowTotal(r), m.unit, cur)}</b></td>
                            {physCells(r, [])}
                          </tr>
                        )
                      })}
                    </Fragment>
                  )
                })}
                {shown >= limit && <tr><td colSpan={2 + view.cols.length + nPhys} className="small">Showing the first {MAX_ROWS} items. <button className="btn small" onClick={() => setShowAll(true)}>Show all {view.rows.length}</button> or narrow the filters.</td></tr>}
                <tr className="total">
                  <td className="stick">{nFilters ? 'Items shown' : 'All items'}</td>
                  {view.cols.map((c, i) => { const v = colTotal(view.rows, c); return <td key={c} className={'num' + (i === 0 ? ' bandstart' : '') + colClass(c)}>{v ? fmt(v, m.unit, cur) : '–'}</td> })}
                  <td className="num">{fmt(sum(view.rows.map(rowTotal)), m.unit, cur)}</td>
                  {physCells(null, view.rows)}
                </tr>
              </tbody>
              <tbody className="timebased">
                <tr className="section">
                  <td className="stick"><b>Time-based calculations</b></td>
                  <td className="bandstart faint" colSpan={view.cols.length + 1}>whole project, by period; item filters do not apply</td>
                  {nPhys > 0 && <td className="void" colSpan={nPhys} rowSpan={data.time_based.length + 1} />}
                </tr>
                {data.time_based.map((t) => (
                  <tr key={t.field} className="click" onDoubleClick={() => go('grid', { entity: 'Period', field: t.field })} title="Double-click to open it in the Database view">
                    <td className="stick" {...fieldTip(fieldInfo('Period', t.field), cur)}>{t.label} <span className="faint">{unitText(t.unit, cur)}</span></td>
                    {view.cols.map((c, i) => <td key={c} className={'num click' + (i === 0 ? ' bandstart' : '') + colClass(c) + (isSel('Period', data.periods[c].key, t.field) ? ' asel' : '') + (t.values[c] ? '' : ' faint')} onClick={() => { setFocus({ row: null, col: c }); setSel({ entity: 'Period', key: data.periods[c].key, field: t.field }) }}>{t.values[c] ? fmt(t.values[c], t.unit, cur) : '–'}</td>)}
                    <td className="num"><b>{PEAK.has(t.field) ? `peak ${fmt(Math.max(...view.cols.map((c) => t.values[c] ?? 0)), t.unit, cur)}` : fmt(sum(view.cols.map((c) => t.values[c])), t.unit, cur)}</b></td>
                  </tr>
                ))}
              </tbody>
            </table>
        </div>
        <SidePanel open={auditor} onToggle={toggleAuditor}><CellAudit target={sel} /></SidePanel>
      </div>
    </div>
  )
}
