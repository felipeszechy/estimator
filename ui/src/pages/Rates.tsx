import { Download, Pencil, Plus } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { SorItemEditor, type MappingOptions, type SorItem } from '../components/SorItemEditor'
import { Card } from '../components/ui'
import { money, num } from '../format'
import { useApp, useData } from '../state'

interface Line { code: string; description: string; unit: string; quantity: number | null; cost: number | null; cost_rate: number | null; sell_rate: number | null; amount: number | null; error: string }
interface RatesData { lines: Line[]; coverage: Record<string, { total: number; unrecovered: number; recovered_twice: number }>; items: SorItem[] }

const SOURCE: Record<string, string> = {
  load_and_haul: 'Load and haul', drill_and_blast: 'Drill and blast', labour: 'Labour (fixed manning)', staff: 'Labour (fixed manning)', indirect: 'Indirects', establishment: 'Mobilisation and establishment',
  equipment_fixed: 'Equipment fixed cost', equipment_mobilisation: 'Equipment mobilisation', equipment_demobilisation: 'Equipment demobilisation', support_equipment: 'Support equipment', miscellaneous: 'Miscellaneous work',
  volume: 'Volume', wet_mass: 'Wet mass', blasted_volume: 'Blasted volume', operating_months: 'Operating months', lump_sum: 'Lump sum', misc_quantity: 'Miscellaneous work quantity',
}
const describe = (m: Record<string, string>) => [SOURCE[m.source] ?? m.source, ...Object.entries(m).filter(([k]) => k !== 'source').map(([k, v]) => `${k.replace(/_/g, ' ')} = ${v}`)].join(', ')
const NEW_ITEM: SorItem = { code: 'X1.1', description: 'New item', unit: 'bcm', cost: [{ source: 'load_and_haul' }], quantity: { source: 'volume' } }

export function Rates() {
  const { session, summary, mutate } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const ro = session?.project?.read_only
  const { data, error } = useData<RatesData>('/api/rates')
  const { data: options } = useData<MappingOptions>('/api/sor/options')
  const [edit, setEdit] = useState<{ index: number; item: SorItem } | null>(null)
  if (error) return <div className="page"><div className="error-box">{error}</div></div>
  if (!data) return <div className="page empty">Loading…</div>
  const total = data.lines.reduce((s, l) => s + (l.amount ?? 0), 0)
  const sell = summary?.totals.sell_value ?? 0

  const save = async (item: SorItem, reason: string) => {
    if (!edit) return
    const items = [...data.items]
    if (edit.index >= items.length) items.push(item)
    else items[edit.index] = item
    const ok = await mutate(() => api.put('/api/sor', { items, reason }), `Item ${item.code} saved; rates recalculated`)
    if (ok) setEdit(null)
  }

  return (
    <div className="page">
      <div className="stack">
        <Card title="Schedule of Rates" hint={`as issued by the client, priced from the estimate`} pad={false}
          actions={<>
            {!ro && <button className="btn small" disabled={!options} onClick={() => setEdit({ index: data.items.length, item: NEW_ITEM })}><Plus size={14} />Add item</button>}
            <button className="btn small primary" onClick={() => api.download('/api/export/rates.xlsx', 'Schedule of Rates.xlsx')}><Download size={14} />Export to Excel</button>
          </>}>
          <table className="t">
            <thead><tr><th>Item</th><th>Description</th><th>Unit</th><th className="num">Quantity</th><th className="num">Cost</th><th className="num">Cost Rate</th><th className="num">Sell Rate</th><th className="num">Amount</th><th>Priced from</th><th /></tr></thead>
            <tbody>
              {data.lines.map((l, i) => (
                <tr key={l.code}>
                  <td className="mono">{l.code}</td>
                  <td className="nowrap">{l.description}{l.error && <div className="small up">{l.error}</div>}</td>
                  <td>{l.unit}</td>
                  <td className="num">{num(l.quantity, 0)}</td>
                  <td className="num">{money(l.cost, cur)}</td>
                  <td className="num">{num(l.cost_rate, 2)}</td>
                  <td className="num"><b>{num(l.sell_rate, 2)}</b></td>
                  <td className="num">{money(l.amount, cur)}</td>
                  {(() => {
                    // One line per item: the first cost source, how many more, and the quantity; the whole mapping on hover.
                    const costs = (data.items[i]?.cost ?? []).map((c) => describe(c))
                    const per = `per ${describe(data.items[i]?.quantity ?? {})}`
                    return (
                      <td className="small muted" style={{ maxWidth: 380, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }} title={[...costs, per].join('\n')}>
                        {costs[0] ?? ''}{costs.length > 1 && <b> +{costs.length - 1}</b>} · {per}
                      </td>
                    )
                  })()}
                  <td>{!ro && <button className="btn small" title="Edit mapping" disabled={!options} onClick={() => setEdit({ index: i, item: data.items[i] })}><Pencil size={13} /></button>}</td>
                </tr>
              ))}
              <tr className="total"><td /><td>Total</td><td /><td /><td /><td /><td /><td className="num">{money(total, cur)}</td><td colSpan={2} className="small">{Math.abs(total - sell) <= Math.max(1, sell * 1e-6) ? 'Equals cost plus markup' : `Differs from cost plus markup by ${money(total - sell, cur)}`}</td></tr>
            </tbody>
          </table>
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
        <SorItemEditor key={edit.index} item={edit.item} index={edit.index} options={options} currency={cur}
          onClose={() => setEdit(null)} onSave={save} />
      )}
    </div>
  )
}
