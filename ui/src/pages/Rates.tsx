import { Download, Pencil, Plus } from 'lucide-react'
import { Fragment, useMemo, useState } from 'react'
import { api } from '../api'
import { SorItemEditor, type MappingOptions, type SorItem } from '../components/SorItemEditor'
import { Card } from '../components/ui'
import { money, num } from '../format'
import { useApp, useData, useKept } from '../state'

interface Line {
  code: string; description: string; unit: string; quantity: number | null; cost: number | null; cost_rate: number | null; sell_rate: number | null; amount: number | null; error: string
  schedule: string; metrics: { haul_distance?: number; dig_rate?: number | null; wet_mass?: number }; by_period: Record<string, number>; rise_and_fall: Record<string, number>
}
interface RatesData {
  lines: Line[]; coverage: Record<string, { total: number; unrecovered: number; recovered_twice: number }>; items: SorItem[]
  periods: { keys: string[]; labels: string[] }; indices: string[]; split_by: string[]
}
type View = 'rates' | 'cash' | 'rf'

const SOURCE: Record<string, string> = {
  load_and_haul: 'Load and haul', drill_and_blast: 'Drill and blast', labour: 'Labour (fixed manning)', staff: 'Labour (fixed manning)', indirect: 'Indirects', establishment: 'Mobilisation and establishment',
  equipment_fixed: 'Equipment fixed cost', equipment_mobilisation: 'Equipment mobilisation', equipment_demobilisation: 'Equipment demobilisation', support_equipment: 'Support equipment', miscellaneous: 'Miscellaneous work',
  volume: 'Volume', wet_mass: 'Wet mass', blasted_volume: 'Blasted volume', operating_months: 'Operating months', lump_sum: 'Lump sum', misc_quantity: 'Miscellaneous work quantity',
  drill_metres: 'Drill metres', drill_holes: 'Drill holes', explosive_mass: 'Explosive mass', loader_hours: 'Dig hours', truck_hours: 'Truck hours', haul_volume: 'bcm km',
  position_months: 'Position months', labour_hours: 'Labour hours', equipment_hours: 'Equipment hours', units_mobilised: 'Units mobilised', units_demobilised: 'Units demobilised', equipment_months: 'Equipment months',
}
// Names of the item levels and attributes as the user sees them ('mine' is the Site level, 'block_name' the Block).
const ATTR_NAMES: Record<string, string> = { mine: 'site', block_name: 'block', material_class: 'material', rl_min: 'RL from', rl_max: 'RL to' }
// Widest level first, as the items are named; other attributes after them.
const ORDER = ['project', 'mine', 'pit', 'stage', 'bench', 'rl_min', 'rl_max', 'block_name', 'material_class', 'weathering', 'material']
const rank = (k: string) => { const i = ORDER.indexOf(k); return i < 0 ? ORDER.length : i }
const describe = (m: Record<string, string>) => [SOURCE[m.source] ?? m.source, ...Object.entries(m).filter(([k]) => k !== 'source').sort((a, b) => rank(a[0]) - rank(b[0])).map(([k, v]) => `${ATTR_NAMES[k] ?? k.replace(/_/g, ' ')} = ${v}`)].join(', ')
const NEW_ITEM: SorItem = { code: 'X1.1', description: 'New item', unit: 'bcm', cost: [{ source: 'load_and_haul' }], quantity: { source: 'volume' } }

export function Rates() {
  const { session, summary, mutate } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const ro = session?.project?.read_only
  const { data, error } = useData<RatesData>('/api/rates')
  // What an item can name is read when an item is edited, not every time the page shows.
  const [edit0, setEdit0] = useState(false)
  const { data: raw } = useData<MappingOptions & { values?: Record<string, string[]> }>(edit0 ? '/api/sor/options' : null)
  const options = useMemo(() => {
    if (!raw) return null
    // A long list sent once ("*" in each source) is put back in each source that names it.
    const fill = (o: MappingOptions['cost'][number]) => ({ ...o, filters: Object.fromEntries(Object.entries(o.filters).map(([k, v]) => [k, (v as unknown) === '*' ? raw.values?.[k] ?? [] : v])) })
    return { ...raw, cost: raw.cost.map(fill), quantity: raw.quantity.map(fill) }
  }, [raw])
  const [edit, setEdit] = useState<{ index: number; item: SorItem } | null>(null)
  const [view, setView] = useKept<View>('rates.view', 'rates')
  const [byItem, setByItem] = useKept('rates.cashByItem', false)
  if (error) return <div className="page"><div className="error-box">{error}</div></div>
  if (!data) return <div className="page empty">Loading…</div>
  const total = data.lines.reduce((s, l) => s + (l.amount ?? 0), 0)
  const sell = summary?.totals.sell_value ?? 0

  const save = async (lines: SorItem[], reason: string) => {
    if (!edit) return
    const items = [...data.items]
    items.splice(edit.index, edit.index >= items.length ? 0 : 1, ...lines)
    const what = lines.length > 1 ? `${lines.length} lines saved` : `Item ${lines[0].code} saved`
    const ok = await mutate(() => api.put('/api/sor', { items, reason }), `${what}; rates recalculated`)
    if (ok) setEdit(null)
  }
  // Items in the client's order, with a subtotal after each run of one schedule.
  const subtotal = (i: number) => {
    const sc = data.lines[i].schedule
    if (!sc || data.lines[i + 1]?.schedule === sc) return null
    return data.lines.filter((l) => l.schedule === sc).reduce((a, l) => a + (l.amount ?? 0), 0)
  }
  const pk = data.periods.keys
  const cashRows: { key: string; label: string; vals: number[]; total: number }[] = byItem
    ? data.lines.map((l) => ({ key: l.code, label: `${l.code} ${l.description}`, vals: pk.map((k) => l.by_period[k] ?? 0), total: l.amount ?? 0 }))
    : Array.from(new Set(data.lines.map((l) => l.schedule || 'No schedule'))).map((sc) => {
      const ls = data.lines.filter((l) => (l.schedule || 'No schedule') === sc)
      return { key: sc, label: sc, vals: pk.map((k) => ls.reduce((a, l) => a + (l.by_period[k] ?? 0), 0)), total: ls.reduce((a, l) => a + (l.amount ?? 0), 0) }
    })
  const cashCols = pk.map((_, j) => cashRows.reduce((a, r) => a + r.vals[j], 0))
  const live = pk.map((_, j) => cashCols[j] !== 0)

  return (
    <div className="page">
      <div className="stack">
        <Card title="Schedule of Rates" hint="as issued by the client, priced from the estimate" pad={false}
          actions={<>
            <div className="seg">{([['rates', 'Rates'], ['cash', 'Cash flow'], ['rf', 'Rise and fall']] as [View, string][]).map(([v, l]) => (
              <button key={v} className={view === v ? 'active' : ''} onClick={() => setView(v)}>{l}</button>))}</div>
            {!ro && <button className="btn small" onClick={() => { setEdit0(true); setEdit({ index: data.items.length, item: NEW_ITEM }) }}><Plus size={14} />Add item</button>}
            <button className="btn small primary" onClick={() => api.download('/api/export/rates.xlsx', 'Schedule of Rates.xlsx')}><Download size={14} />Export to Excel</button>
          </>}>
          {view === 'rates' && (
          <div style={{ overflow: 'auto' }}>
          <table className="t">
            <thead><tr><th>Item</th><th>Description</th><th>Unit</th><th className="num">Quantity</th><th className="num">Cost</th><th className="num">Cost Rate</th><th className="num">Sell Rate</th><th className="num">Amount</th>
              <th className="num" title="Volume-weighted loaded haul distance of the blocks this line is paid on">Haul km</th><th className="num" title="Volume per loader hour">Dig bcm/h</th><th>Priced from</th><th /></tr></thead>
            <tbody>
              {data.lines.map((l, i) => {
                const sub = subtotal(i)
                const head = l.schedule && data.lines[i - 1]?.schedule !== l.schedule
                return (
                <Fragment key={l.code}>
                {head && <tr className="group"><td colSpan={12}><b>{l.schedule}</b></td></tr>}
                <tr>
                  <td className="mono">{l.code}</td>
                  <td className="nowrap">{l.description}{l.error && <div className="small up">{l.error}</div>}</td>
                  <td>{l.unit}</td>
                  <td className="num">{num(l.quantity, 0)}</td>
                  <td className="num">{money(l.cost, cur)}</td>
                  <td className="num">{num(l.cost_rate, 2)}</td>
                  <td className="num"><b>{num(l.sell_rate, 2)}</b></td>
                  <td className="num">{money(l.amount, cur)}</td>
                  <td className="num">{l.metrics?.haul_distance ? num(l.metrics.haul_distance, 2) : ''}</td>
                  <td className="num">{l.metrics?.dig_rate ? num(l.metrics.dig_rate, 0) : ''}</td>
                  {(() => {
                    // One line per item: the first cost source, how many more, and the quantity; the whole mapping on hover.
                    const costs = (data.items[i]?.cost ?? []).map((c) => describe(c))
                    const per = `per ${describe(data.items[i]?.quantity ?? {})}`
                    return (
                      <td className="small muted" style={{ maxWidth: 240, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }} title={[...costs, per].join('\n')}>
                        {costs[0] ?? ''}{costs.length > 1 && <b> +{costs.length - 1}</b>} · {per}
                      </td>
                    )
                  })()}
                  <td>{!ro && <button className="btn small" title="Edit mapping" onClick={() => { setEdit0(true); setEdit({ index: i, item: data.items[i] }) }}><Pencil size={13} /></button>}</td>
                </tr>
                {sub !== null && <tr className="total"><td /><td>Subtotal {l.schedule}</td><td colSpan={5} /><td className="num">{money(sub, cur)}</td><td colSpan={4} /></tr>}
                </Fragment>
                )
              })}
              <tr className="total"><td /><td>Total</td><td /><td /><td /><td /><td /><td className="num">{money(total, cur)}</td><td colSpan={4} className="small">{Math.abs(total - sell) <= Math.max(1, sell * 1e-6) ? 'Equals cost plus markup' : `Differs from cost plus markup by ${money(total - sell, cur)}`}</td></tr>
            </tbody>
          </table>
          </div>
          )}
          {view === 'cash' && (
            <div style={{ overflow: 'auto' }}>
              <div className="line" style={{ padding: '6px 10px', gap: 14 }}>
                <label className="small"><input type="checkbox" checked={byItem} onChange={(e) => setByItem(e.target.checked)} /> One row per item</label>
                <span className="small muted">sell value by period: what each schedule earns as the work is done</span>
              </div>
              <table className="t">
                <thead><tr><th className="stick">{byItem ? 'Item' : 'Schedule'}</th>{pk.map((k, j) => live[j] && <th key={k} className="num nowrap">{data.periods.labels[j]}</th>)}<th className="num">Total</th></tr></thead>
                <tbody>
                  {cashRows.map((r) => (
                    <tr key={r.key}><td className="nowrap">{r.label}</td>{r.vals.map((v, j) => live[j] && <td key={j} className="num">{v ? num(v / 1e3, 0) : ''}</td>)}<td className="num">{money(r.total, cur)}</td></tr>
                  ))}
                  <tr className="total"><td>Total ({cur} thousand)</td>{cashCols.map((v, j) => live[j] && <td key={j} className="num">{num(v / 1e3, 0)}</td>)}<td className="num">{money(total, cur)}</td></tr>
                </tbody>
              </table>
            </div>
          )}
          {view === 'rf' && (
            <div style={{ overflow: 'auto' }}>
              <div className="small muted" style={{ padding: '6px 10px' }}>Weights of each rise and fall index in the cost of each item, read from the cost by element and area of the estimate</div>
              <table className="t">
                <thead><tr><th>Item</th><th>Description</th>{data.indices.map((x) => <th key={x} className="num">{x[0].toUpperCase() + x.slice(1)}</th>)}</tr></thead>
                <tbody>
                  {data.lines.map((l) => (
                    <tr key={l.code}><td className="mono">{l.code}</td><td className="nowrap">{l.description}</td>
                      {data.indices.map((x) => <td key={x} className="num">{l.rise_and_fall[x] ? `${num(l.rise_and_fall[x] * 100, 1)}%` : ''}</td>)}</tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        <Card title="Cost recovery" hint="every cost must be recovered exactly once" pad={false}>
          <table className="t">
            <thead><tr><th>Cost</th><th className="num">Total</th><th className="num">Not recovered</th><th className="num">Recovered twice</th><th>Status</th></tr></thead>
            <tbody>
              {Object.entries(data.coverage).map(([k, c]) => (
                <tr key={k}>
                  <td>{SOURCE[k] ?? k}</td><td className="num">{money(c.total, cur)}</td>
                  <td className="num">{money(c.unrecovered, cur)}</td><td className="num">{money(c.recovered_twice, cur)}</td>
                  <td>{Math.abs(c.unrecovered) < 1 && Math.abs(c.recovered_twice) < 1 ? <span className="badge ok">Recovered once</span> : <span className="badge bad">Fix the mapping</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>
      {edit && options && (
        <SorItemEditor key={edit.index} item={edit.item} index={edit.index} options={options} currency={cur} splitBy={data.split_by}
          onClose={() => setEdit(null)} onSave={save} />
      )}
    </div>
  )
}
