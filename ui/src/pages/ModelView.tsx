// Model View: the estimate as an engineer reads it. Physicals block by block on top (grouped by bench,
// for example), the schedule period by period underneath, and one set of filters for both. Every value is
// read from the same tables as the Database view, and a change typed here recalculates everything.
import { ChevronDown, ChevronRight, Columns3, Copy, Filter, Layers, X } from 'lucide-react'
import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { fieldTip, useFields } from '../components/Tips'
import { Card } from '../components/ui'
import { num, smart, unitLabel } from '../format'
import { useApp, useData } from '../state'
import { FilterMenu } from './MinePlan'

interface Field { field: string; label: string; unit: string; input: boolean }
interface Row { key: string; attrs: Record<string, string>; fields: Record<string, number | null>; values: (number | null)[]; errors: number[]; quantity_keys: string[][] }
interface Plan {
  measure: Field
  block_fields: Field[]
  available_block_fields: Field[]
  attributes: { name: string; label: string }[]
  periods: { key: string; label: string; phase: string; number: number }[]
  rows: Row[]
  time_based: (Field & { values: (number | null)[] })[]
}
interface Measure extends Field { values: (number | null)[]; errors: number[]; total: number | null }
interface ScheduleData { blocks: number; measures: Measure[] }

const PHYSICALS = ['volume', 'wet_mass', 'loaded_haul_distance', 'truck_cycle_time', 'loader_productivity', 'truck_productivity',
  'trucks_assigned', 'loader_hours', 'truck_hours', 'load_and_haul_rate', 'drill_and_blast_rate', 'direct_rate']
// Quantities that add up over blocks; rates, times and distances do not, so their subtotal is left blank.
const ADDS = new Set(['bcm', 'wmt', 'dmt', 'lcm', 'h', 'm', 'kg', 'AUD', 't'])
const PEAK = new Set(['equipment_units', 'headcount'])
const MAX_ROWS = 400

const sum = (xs: (number | null | undefined)[]) => xs.reduce<number>((a, v) => a + (v ?? 0), 0)
function fmt(v: number | null | undefined, unit: string, currency: string): string {
  if (v === null || v === undefined) return ''
  if (unit === 'AUD' || unit === currency) return num(v, 0)
  return Number.isInteger(v) || Math.abs(v) >= 100 ? num(v, 0) : smart(v)
}
const unitText = (u: string, cur: string) => (u === 'AUD' ? cur : unitLabel(u))

// The schedule of the blocks in scope, asked of the server and read again after every change.
function useSchedule(blocks: string[] | null) {
  const { revision } = useApp()
  const [data, setData] = useState<ScheduleData | null>(null)
  const body = JSON.stringify({ blocks })
  useEffect(() => {
    let live = true
    api.post<ScheduleData>('/api/model-view/schedule', JSON.parse(body)).then((d) => { if (live) setData(d) }).catch(() => undefined)
    return () => { live = false }
  }, [body, revision])
  return data
}

export function ModelView() {
  const { session, go, mutate, toast } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const ro = !!session?.project?.read_only
  const fieldInfo = useFields()
  const [fields, setFields] = useState<string[]>(PHYSICALS)
  const plan = useData<Plan>(`/api/mine-plan?measure=volume&fields=${fields.join(',')}`)
  const data = plan.data
  const [filters, setFilters] = useState<Record<string, string[]>>({})
  const [find, setFind] = useState('')
  const [groupBy, setGroupBy] = useState('bench')
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set())
  const [range, setRange] = useState<[number, number] | null>(null)
  const [selected, setSelected] = useState<{ label: string; keys: string[] } | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const [edit, setEdit] = useState<{ kind: 'field' | 'period'; row: string; col: string | number; text: string } | null>(null)
  const [showAll, setShowAll] = useState(false)
  const settled = useRef(false)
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
    const sorted = [...groups.entries()].sort((a, b) => (groupBy === 'bench' && !Number.isNaN(Number(a[0])) && !Number.isNaN(Number(b[0])) ? Number(b[0]) - Number(a[0]) : a[0].localeCompare(b[0])))
    return { options, rows, cols, groups: sorted }
  }, [data, filters, find, groupBy, range])

  // The schedule follows the selection when there is one, otherwise every block the filters let through.
  const filtered = !!view && view.rows.length !== data?.rows.length
  const scopeKeys = selected ? selected.keys : filtered ? view!.rows.map((r) => r.key) : null
  const sched = useSchedule(scopeKeys)
  const expanded = useData<Plan>(open && open !== 'volume' ? `/api/mine-plan?measure=${open}&fields=` : null)

  if (plan.error) return <div className="page"><div className="error-box">{plan.error}</div></div>
  if (!data || !view) return <div className="page empty">Loading…</div>

  const scopeRows = selected ? data.rows.filter((r) => selected.keys.includes(r.key)) : view.rows
  const nFilters = Object.values(filters).filter((v) => v.length).length + (find ? 1 : 0)
  const fieldOf = (f: string) => data.block_fields.find((x) => x.field === f)

  const commit = async () => {
    if (!edit) return
    const e = edit
    setEdit(null)
    const text = e.text.trim()
    if (e.kind === 'field') {
      const r = data.rows.find((x) => x.key === e.row)
      const f = fieldOf(String(e.col))
      if (!r || !f || String(r.fields[f.field] ?? '') === text) return
      await mutate(() => api.post('/api/cell', { entity: 'Block', key: r.key, field: f.field, value: text === '' ? null : text, reason: 'Model View' }),
        `${r.key} ${f.label} changed; estimate recalculated`)
      return
    }
    const r = data.rows.find((x) => x.key === e.row)!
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

  const copyPhysicals = () => {
    const head = ['Block', ...data.attributes.map((a) => a.label), ...data.block_fields.map((f) => `${f.label} (${unitText(f.unit, cur)})`)]
    const body = view.rows.map((r) => [r.key, ...data.attributes.map((a) => r.attrs[a.name]), ...data.block_fields.map((f) => String(r.fields[f.field] ?? ''))])
    void navigator.clipboard.writeText([head, ...body].map((x) => x.join('\t')).join('\n'))
    toast(`${view.rows.length} blocks copied`)
  }
  const copySchedule = () => {
    const head = ['Measure', 'Unit', ...view.cols.map((c) => data.periods[c].label), 'Total']
    const body = [...(sched?.measures ?? []), ...data.time_based].map((m) => [m.label, unitText(m.unit, cur), ...view.cols.map((c) => String(m.values[c] ?? '')), String(sum(view.cols.map((c) => m.values[c])))])
    void navigator.clipboard.writeText([head, ...body].map((x) => x.join('\t')).join('\n'))
    toast('Schedule copied')
  }

  // Per-block rows of the measure opened in the schedule.
  const openRows: Row[] = open === 'volume' ? scopeRows : open && expanded.data ? expanded.data.rows.filter((r) => scopeRows.some((s) => s.key === r.key)) : []
  let shown = 0
  const limit = showAll ? Infinity : MAX_ROWS
  const pickGroup = (g: string, rows: Row[], isSel: boolean) => setSelected(isSel ? null : { label: `${data.attributes.find((a) => a.name === groupBy)?.label ?? ''} ${g}`.trim(), keys: rows.map((r) => r.key) })

  return (
    <div className="page">
      <div className="stack">
        <Card title={<span className="row"><Layers size={16} />Model View</span>}
          hint="physicals block by block, with the schedule period by period underneath; the same model as the Database view, and every change recalculates both">
          <div className="row wrap" style={{ gap: 10, marginBottom: 10 }}>
            <label className="row small">Group by
              <select className="input" style={{ padding: '4px 8px' }} value={groupBy} onChange={(e) => { setGroupBy(e.target.value); setCollapsed(new Set()); setSelected(null) }}>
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
              <summary><Columns3 size={13} />Physical columns ({fields.length})<ChevronDown size={12} /></summary>
              <div className="fmenu-list" style={{ maxHeight: 340 }}>
                {data.available_block_fields.map((f) => (
                  <label key={f.field} className="row small">
                    <input type="checkbox" checked={fields.includes(f.field)} onChange={(e) => setFields(e.target.checked ? [...fields, f.field] : fields.filter((x) => x !== f.field))} />
                    {f.label}{f.input ? <span className="faint">&nbsp;input</span> : ''}
                  </label>
                ))}
              </div>
            </details>
          </div>
          <div className="row wrap" style={{ gap: 6 }}>
            <Filter size={14} className="muted" />
            <input className="input" style={{ width: 150, padding: '4px 8px' }} placeholder="Find a block" value={find} onChange={(e) => setFind(e.target.value)} />
            {data.attributes.map((a) => (
              <FilterMenu key={a.name} label={a.label} values={view.options[a.name]} chosen={filters[a.name] ?? []}
                onChange={(v) => { setFilters({ ...filters, [a.name]: v }); setSelected(null) }} />
            ))}
            {nFilters > 0 && <button className="btn small" onClick={() => { setFilters({}); setFind(''); setSelected(null) }}><X size={12} />Clear filters</button>}
          </div>
        </Card>

        <Card title={<span>Physicals</span>} hint={`${view.rows.length} of ${data.rows.length} blocks · inputs (white) are typed here; click a block or a ${groupBy ? 'group' : 'block'} to see only its schedule below`}
          actions={<button className="btn small" onClick={copyPhysicals} title="Copy the blocks shown to paste into Excel"><Copy size={14} />Copy</button>} pad={false}>
          <div style={{ overflow: 'auto', maxHeight: '46vh', minHeight: 200 }}>
            <table className="t schedule mineplan">
              <thead>
                <tr>
                  <th className="stick">Block</th>
                  {data.block_fields.map((f) => <th key={f.field} className={'num' + (f.input ? '' : ' bf')} {...fieldTip(fieldInfo('Block', f.field), cur)}>{f.label}<div className="faint">{unitText(f.unit, cur)}{f.input ? ' · input' : ''}</div></th>)}
                </tr>
              </thead>
              <tbody>
                {view.groups.map(([g, rows]) => {
                  const closed = collapsed.has(g)
                  const isSel = selected?.keys.length === rows.length && rows.every((r) => selected.keys.includes(r.key)) && !!groupBy
                  return (
                    <Fragment key={g}>
                      {groupBy && (
                        <tr className={'group' + (isSel ? ' selrow' : '')}>
                          <td className="stick click" onClick={() => pickGroup(g, rows, isSel)} title="Show only this group's schedule below">
                            <span className="click" onClick={(e) => { e.stopPropagation(); const n = new Set(collapsed); if (closed) n.delete(g); else n.add(g); setCollapsed(n) }}>{closed ? <ChevronRight size={13} /> : <ChevronDown size={13} />}</span>{' '}
                            <b>{data.attributes.find((a) => a.name === groupBy)?.label} {g}</b> <span className="faint">{rows.length} blocks</span>
                          </td>
                          {data.block_fields.map((f) => <td key={f.field} className="num"><b>{ADDS.has(f.unit) ? fmt(sum(rows.map((r) => r.fields[f.field])), f.unit, cur) : ''}</b></td>)}
                        </tr>
                      )}
                      {!closed && rows.map((r) => {
                        if (shown >= limit) return null
                        shown += 1
                        const one = selected?.keys.length === 1 && selected.keys[0] === r.key
                        return (
                          <tr key={r.key} className={one ? 'selrow' : ''}>
                            <td className="stick click" onClick={() => setSelected(one ? null : { label: r.key, keys: [r.key] })} onDoubleClick={() => go('grid', { entity: 'Block', key: r.key })} title="Click: show only this block's schedule below. Double-click: open it in the Database view">
                              <div className="mono">{r.key}</div>
                              <div className="small faint">{[r.attrs.pit, r.attrs.bench, r.attrs.material, r.attrs.fleet].filter(Boolean).join(' · ')}</div>
                            </td>
                            {data.block_fields.map((f) => {
                              const v = r.fields[f.field]
                              if (edit && edit.kind === 'field' && edit.row === r.key && edit.col === f.field) return <td key={f.field} className="num editing">{editor()}</td>
                              const can = f.input && !ro
                              return (
                                <td key={f.field} className={'num' + (f.input ? '' : ' bf') + (can ? ' editable click' : ' click')}
                                  title={can ? 'Click to type; double-click to open it in the Database view' : 'Calculated: double-click to see how, in the Database view'}
                                  onClick={() => { if (can) setEdit({ kind: 'field', row: r.key, col: f.field, text: v === null || v === undefined ? '' : String(v) }) }}
                                  onDoubleClick={() => go('grid', { entity: 'Block', key: r.key, field: f.field })}>
                                  {fmt(v, f.unit, cur)}
                                </td>
                              )
                            })}
                          </tr>
                        )
                      })}
                    </Fragment>
                  )
                })}
                {shown >= limit && <tr><td colSpan={1 + data.block_fields.length} className="small">Showing the first {MAX_ROWS} blocks. <button className="btn small" onClick={() => setShowAll(true)}>Show all {view.rows.length}</button> or narrow the filters.</td></tr>}
                <tr className="total">
                  <td className="stick">{nFilters ? 'Blocks shown' : 'All blocks'}</td>
                  {data.block_fields.map((f) => <td key={f.field} className="num">{ADDS.has(f.unit) ? fmt(sum(view.rows.map((r) => r.fields[f.field])), f.unit, cur) : ''}</td>)}
                </tr>
              </tbody>
            </table>
          </div>
        </Card>

        <Card title={<span>Schedule</span>}
          hint={selected ? <span>of <b>{selected.label}</b> ({selected.keys.length} {selected.keys.length === 1 ? 'block' : 'blocks'}) <button className="btn small" onClick={() => setSelected(null)}><X size={12} />Show {filtered ? 'the blocks in view' : 'every block'}</button></span>
            : `of ${filtered ? `the ${view.rows.length} blocks in view` : `all ${data.rows.length} blocks`} · open a measure to see it block by block; scheduled volume is typed there`}
          actions={<button className="btn small" onClick={copySchedule} title="Copy the schedule to paste into Excel"><Copy size={14} />Copy</button>} pad={false}>
          <div style={{ overflow: 'auto', maxHeight: '70vh' }}>
            <table className="t schedule mineplan">
              <thead>
                <tr>
                  <th className="stick">Measure</th>
                  {view.cols.map((c) => { const p = data.periods[c]; return <th key={p.key} className={'num' + (p.phase === 'Pre-project' ? ' pre' : '')} title={`${p.phase}, period ${p.number}`}>{p.label}</th> })}
                  <th className="num">Total</th>
                </tr>
              </thead>
              <tbody>
                <tr className="section"><td className="stick"><b>Blocks</b> <span className="faint">{sched ? `${sched.blocks} in scope` : 'loading…'}</span></td>{view.cols.map((c) => <td key={c} />)}<td /></tr>
                {(sched?.measures ?? []).map((m) => {
                  const isOpen = open === m.field
                  return (
                    <Fragment key={m.field}>
                      <tr className={'click' + (isOpen ? ' group' : '')} onClick={() => setOpen(isOpen ? null : m.field)}>
                        <td className="stick" {...fieldTip(fieldInfo('BlockQuantity', m.field), cur)}>{isOpen ? <ChevronDown size={13} /> : <ChevronRight size={13} />} {m.label} <span className="faint">{unitText(m.unit, cur)}</span></td>
                        {view.cols.map((c) => { const v = m.values[c]; const err = m.errors.includes(c); return <td key={c} className={'num' + (err ? ' up' : '') + (v ? '' : ' faint')}>{err ? '#ERROR' : v ? fmt(v, m.unit, cur) : '–'}</td> })}
                        <td className="num"><b>{fmt(sum(view.cols.map((c) => m.values[c])), m.unit, cur)}</b></td>
                      </tr>
                      {isOpen && (open !== 'volume' && !expanded.data ? <tr><td className="stick small faint">Loading…</td></tr> : openRows.slice(0, limit).map((r) => (
                        <tr key={r.key}>
                          <td className="stick small" style={{ paddingLeft: 28 }}><span className="mono">{r.key}</span> <span className="faint">{[r.attrs.bench, r.attrs.material].filter(Boolean).join(' · ')}</span></td>
                          {view.cols.map((c) => {
                            const v = r.values[c]
                            const err = r.errors.includes(c)
                            const can = m.field === 'volume' && !ro
                            if (edit && edit.kind === 'period' && edit.row === r.key && edit.col === c) return <td key={c} className="num editing">{editor()}</td>
                            return (
                              <td key={c} className={'num click' + (err ? ' up' : '') + (v ? '' : ' faint') + (can ? ' editable' : '')}
                                title={can ? 'Click to type the volume mined in this period; 0 or blank takes the block out of it' : 'Double-click to see how it is calculated'}
                                onClick={() => { if (can) setEdit({ kind: 'period', row: r.key, col: c, text: v ? String(v) : '' }) }}
                                onDoubleClick={() => { const k = r.quantity_keys[c]; go('grid', k.length ? { entity: 'BlockQuantity', key: k[0], field: m.field } : { entity: 'Block', key: r.key }) }}>
                                {err ? '#ERROR' : v ? fmt(v, m.unit, cur) : '–'}
                              </td>
                            )
                          })}
                          <td className="num">{fmt(sum(view.cols.map((c) => r.values[c])), m.unit, cur)}</td>
                        </tr>
                      )))}
                    </Fragment>
                  )
                })}
                <tr className="section"><td className="stick"><b>Whole project</b> <span className="faint">results that follow time, not blocks (filters do not apply)</span></td>{view.cols.map((c) => <td key={c} />)}<td /></tr>
                {data.time_based.map((t) => (
                  <tr key={t.field} className="click" onDoubleClick={() => go('grid', { entity: 'Period', field: t.field })} title="Double-click to open it in the Database view">
                    <td className="stick" {...fieldTip(fieldInfo('Period', t.field), cur)}>{t.label} <span className="faint">{unitText(t.unit, cur)}</span></td>
                    {view.cols.map((c) => <td key={c} className={'num' + (t.values[c] ? '' : ' faint')}>{t.values[c] ? fmt(t.values[c], t.unit, cur) : '–'}</td>)}
                    <td className="num"><b>{PEAK.has(t.field) ? `peak ${fmt(Math.max(...view.cols.map((c) => t.values[c] ?? 0)), t.unit, cur)}` : fmt(sum(view.cols.map((c) => t.values[c])), t.unit, cur)}</b></td>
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
