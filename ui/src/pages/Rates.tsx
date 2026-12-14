import { Download, Pencil, Plus } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { Card, Modal } from '../components/ui'
import { money, num } from '../format'
import { useApp, useData } from '../state'

interface Line { code: string; description: string; unit: string; quantity: number | null; cost: number | null; cost_rate: number | null; sell_rate: number | null; amount: number | null; error: string }
interface SorItem { code: string; description?: string; unit?: string; cost: Record<string, string>[]; quantity: Record<string, string> }
interface RatesData { lines: Line[]; coverage: Record<string, { total: number; unrecovered: number; recovered_twice: number }>; items: SorItem[] }

const SOURCE: Record<string, string> = {
  load_and_haul: 'Load and haul', drill_and_blast: 'Drill and blast', labour: 'Labour (fixed manning)', staff: 'Labour (fixed manning)', indirect: 'Indirects', establishment: 'Mobilisation and establishment',
  volume: 'Volume', wet_mass: 'Wet mass', blasted_volume: 'Blasted volume', operating_months: 'Operating months', lump_sum: 'Lump sum',
}
const describe = (m: Record<string, string>) => [SOURCE[m.source] ?? m.source, ...Object.entries(m).filter(([k]) => k !== 'source').map(([k, v]) => `${k.replace(/_/g, ' ')} = ${v}`)].join(', ')

export function Rates() {
  const { session, summary, mutate } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const ro = session?.project?.read_only
  const { data, error } = useData<RatesData>('/api/rates')
  const [edit, setEdit] = useState<{ index: number; text: string; reason: string } | null>(null)
  const [editError, setEditError] = useState('')
  if (error) return <div className="page"><div className="error-box">{error}</div></div>
  if (!data) return <div className="page empty">Loading…</div>
  const total = data.lines.reduce((s, l) => s + (l.amount ?? 0), 0)
  const sell = summary?.totals.sell_value ?? 0

  const save = async () => {
    if (!edit) return
    let item: SorItem
    try {
      item = JSON.parse(edit.text)
    } catch (e) {
      setEditError(`Not valid: ${String(e)}`)
      return
    }
    const items = [...data.items]
    if (edit.index >= items.length) items.push(item)
    else items[edit.index] = item
    const ok = await mutate(() => api.put('/api/sor', { items, reason: edit.reason }), `Item ${item.code} saved; rates recalculated`)
    if (ok) setEdit(null)
  }

  return (
    <div className="page">
      <div className="stack">
        <Card title="Schedule of Rates" hint={`as issued by the client, priced from the estimate`} pad={false}
          actions={<>
            {!ro && <button className="btn small" onClick={() => { setEditError(''); setEdit({ index: data.items.length, reason: '', text: JSON.stringify({ code: 'X1.1', description: 'New item', unit: 'bcm', cost: [{ source: 'load_and_haul' }], quantity: { source: 'volume' } }, null, 2) }) }}><Plus size={14} />Add item</button>}
            <button className="btn small primary" onClick={() => api.download('/api/export/rates.xlsx', 'Schedule of Rates.xlsx')}><Download size={14} />Export to Excel</button>
          </>}>
          <table className="t">
            <thead><tr><th>Item</th><th>Description</th><th>Unit</th><th className="num">Quantity</th><th className="num">Cost</th><th className="num">Cost Rate</th><th className="num">Sell Rate</th><th className="num">Amount</th><th>Priced from</th><th /></tr></thead>
            <tbody>
              {data.lines.map((l, i) => (
                <tr key={l.code}>
                  <td className="mono">{l.code}</td>
                  <td>{l.description}{l.error && <div className="small up">{l.error}</div>}</td>
                  <td>{l.unit}</td>
                  <td className="num">{num(l.quantity, 0)}</td>
                  <td className="num">{money(l.cost, cur)}</td>
                  <td className="num">{num(l.cost_rate, 2)}</td>
                  <td className="num"><b>{num(l.sell_rate, 2)}</b></td>
                  <td className="num">{money(l.amount, cur)}</td>
                  <td className="small muted" style={{ maxWidth: 280 }}>
                    {(data.items[i]?.cost ?? []).map((c, j) => <div key={j}>{describe(c)}</div>)}
                    <div>per {describe(data.items[i]?.quantity ?? {})}</div>
                  </td>
                  <td>{!ro && <button className="btn small" title="Edit item" onClick={() => { setEditError(''); setEdit({ index: i, reason: '', text: JSON.stringify(data.items[i], null, 2) }) }}><Pencil size={13} /></button>}</td>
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
      {edit && (
        <Modal title="Schedule of Rates item" onClose={() => setEdit(null)} onOk={save} okLabel="Save item">
          <div className="small muted">Cost sources: {Object.keys(SOURCE).slice(0, 5).join(', ')}. Filters such as material_class, scope or fleet narrow a source. Quantity sources: volume, wet_mass, blasted_volume, operating_months, lump_sum.</div>
          <textarea className="input mono" rows={14} value={edit.text} onChange={(e) => setEdit({ ...edit, text: e.target.value })} />
          <label className="field">Reason<input className="input" value={edit.reason} onChange={(e) => setEdit({ ...edit, reason: e.target.value })} /></label>
          {editError && <div className="error-box">{editError}</div>}
        </Modal>
      )}
    </div>
  )
}
