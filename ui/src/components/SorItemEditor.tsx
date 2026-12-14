import { Plus, Trash2, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api'
import { money, num } from '../format'
import { Modal } from './ui'

export interface SorItem { code: string; description?: string; unit?: string; cost: Record<string, string>[]; quantity: Record<string, string> }
interface SourceOption { source: string; label: string; total?: number; filters: Record<string, string[]> }
export interface MappingOptions { cost: SourceOption[]; quantity: SourceOption[]; filter_labels: Record<string, string> }
interface Preview {
  line: { quantity: number | null; cost: number | null; cost_rate: number | null; sell_rate: number | null; amount: number | null; error: string }
  coverage: Record<string, { total: number; unrecovered: number; recovered_twice: number }>
}

// Units a Schedule of Rates item is usually paid in; any other unit can still be typed.
const SOR_UNITS = ['bcm', 'lcm', 't', 'wmt', 'dmt', 'm', 'm²', 'm³', 'km', 'ha', 'h', 'month', 'week', 'day', 'each', 'LS']

const split = (v?: string) => (v ?? '').split(',').map((x) => x.trim()).filter(Boolean)

// Filters of one source: each filter is a set of values; a row matches when its attribute is any of them.
function Filters({ spec, option, labels, onChange }: { spec: Record<string, string>; option?: SourceOption; labels: Record<string, string>; onChange: (s: Record<string, string>) => void }) {
  const available = option?.filters ?? {}
  const used = Object.keys(spec).filter((k) => k !== 'source')
  const addable = Object.keys(available).filter((k) => !used.includes(k))
  const set = (k: string, values: string[]) => {
    const next = { ...spec }
    if (values.length) next[k] = values.join(', ')
    else delete next[k]
    onChange(next)
  }
  return (
    <>
      {used.map((k) => {
        const chosen = split(spec[k])
        const values = Array.from(new Set([...(available[k] ?? []), ...chosen]))
        return (
          <div className="line" key={k}>
            <span className="flabel">{labels[k] ?? k}</span>
            {!(k in available) && <span className="small up">{option?.label ?? 'This source'} has no {labels[k] ?? k}: nothing will match</span>}
            {values.map((v) => {
              const on = chosen.includes(v)
              const missing = !(available[k] ?? []).includes(v)
              return (
                <button key={v} className={`toggle${on ? ' on' : ''}${missing ? ' missing' : ''}`} title={missing ? 'Not in the current model' : undefined}
                  onClick={() => set(k, on ? chosen.filter((x) => x !== v) : [...chosen, v])}>{v}</button>
              )
            })}
            <button className="btn small" title="Remove filter" onClick={() => set(k, [])}><X size={12} /></button>
          </div>
        )
      })}
      {addable.length > 0 && (
        <div className="line">
          <span className="flabel">{used.length ? 'Narrow further' : 'All rows; narrow by'}</span>
          <select className="input" style={{ width: 'auto' }} value="" onChange={(e) => e.target.value && onChange({ ...spec, [e.target.value]: available[e.target.value][0] })}>
            <option value="">Add a filter…</option>
            {addable.map((k) => <option key={k} value={k}>{labels[k] ?? k}</option>)}
          </select>
        </div>
      )}
    </>
  )
}

export function SorItemEditor({ item: initial, index, options, currency, onClose, onSave }: {
  item: SorItem; index: number; options: MappingOptions; currency: string
  onClose: () => void; onSave: (item: SorItem, reason: string) => void
}) {
  const [item, setItem] = useState<SorItem>(initial)
  const [reason, setReason] = useState('')
  const [asText, setAsText] = useState<string | null>(null)
  const [textError, setTextError] = useState('')
  const [preview, setPreview] = useState<Preview | null>(null)
  const [previewError, setPreviewError] = useState('')
  const costOpt = (s: string) => options.cost.find((o) => o.source === (s === 'staff' ? 'labour' : s))
  const qtyOpt = options.quantity.find((o) => o.source === item.quantity.source)

  useEffect(() => {
    const t = setTimeout(() => {
      api.post<Preview>('/api/sor/preview', { item, index })
        .then((p) => { setPreview(p); setPreviewError('') })
        .catch((e) => setPreviewError(String(e)))
    }, 250)
    return () => clearTimeout(t)
  }, [item, index])

  const setCost = (i: number, spec: Record<string, string> | null) => {
    const cost = [...item.cost]
    if (spec) cost[i] = spec
    else cost.splice(i, 1)
    setItem({ ...item, cost })
  }
  const unused = options.cost.filter((o) => !item.cost.some((c) => c.source === o.source))
  const problems = preview ? Object.entries(preview.coverage).filter(([, c]) => Math.abs(c.unrecovered) >= 1 || Math.abs(c.recovered_twice) >= 1) : []
  const cur = (v: number | null | undefined) => money(v ?? null, currency)

  const applyText = () => {
    if (asText === null) return true
    try {
      const parsed = JSON.parse(asText) as SorItem
      if (!parsed.code || !Array.isArray(parsed.cost) || !parsed.quantity) throw new Error('an item needs code, cost and quantity')
      setItem(parsed)
      setAsText(null)
      setTextError('')
      return true
    } catch (e) {
      setTextError(`Not valid: ${String(e)}`)
      return false
    }
  }

  return (
    <Modal wide title={`Schedule of Rates item ${item.code}`} onClose={onClose} okLabel="Save item" okDisabled={!item.code.trim() || item.cost.length === 0}
      onOk={() => { if (applyText()) onSave(item, reason) }}>
      <div className="line" style={{ display: 'grid', gridTemplateColumns: '120px 1fr 100px', gap: 8 }}>
        <label className="field">Item<input className="input mono" value={item.code} onChange={(e) => setItem({ ...item, code: e.target.value })} /></label>
        <label className="field">Description<input className="input" value={item.description ?? ''} onChange={(e) => setItem({ ...item, description: e.target.value })} /></label>
        <label className="field">Unit<input className="input" list="sor-units" value={item.unit ?? ''} onChange={(e) => setItem({ ...item, unit: e.target.value })} />
          <datalist id="sor-units">{SOR_UNITS.map((u) => <option key={u} value={u} />)}</datalist></label>
      </div>

      {asText === null ? (
        <>
          <div className="small muted">Costs recovered by this item</div>
          {item.cost.map((spec, i) => (
            <div className="map-row" key={i}>
              <div className="line">
                <select className="input" style={{ width: 'auto' }} value={spec.source === 'staff' ? 'labour' : spec.source}
                  onChange={(e) => setCost(i, { source: e.target.value })}>
                  {options.cost.map((o) => <option key={o.source} value={o.source}>{o.label}</option>)}
                </select>
                <span className="small muted">total in the estimate {cur(costOpt(spec.source)?.total)}</span>
                <span className="grow" />
                <button className="btn small" title="Remove this cost" onClick={() => setCost(i, null)}><Trash2 size={13} /></button>
              </div>
              <Filters spec={spec} option={costOpt(spec.source)} labels={options.filter_labels} onChange={(s) => setCost(i, s)} />
            </div>
          ))}
          {unused.length > 0 && (
            <div className="line">
              <Plus size={14} />
              <select className="input" style={{ width: 'auto' }} value="" onChange={(e) => e.target.value && setItem({ ...item, cost: [...item.cost, { source: e.target.value }] })}>
                <option value="">Add a cost…</option>
                {unused.map((o) => <option key={o.source} value={o.source}>{o.label}</option>)}
              </select>
            </div>
          )}

          <div className="small muted">Paid on</div>
          <div className="map-row">
            <div className="line">
              <select className="input" style={{ width: 'auto' }} value={item.quantity.source}
                onChange={(e) => setItem({ ...item, quantity: { source: e.target.value } })}>
                {options.quantity.map((o) => <option key={o.source} value={o.source}>{o.label}</option>)}
              </select>
            </div>
            <Filters spec={item.quantity} option={qtyOpt} labels={options.filter_labels} onChange={(q) => setItem({ ...item, quantity: q })} />
          </div>
        </>
      ) : (
        <>
          <textarea className="input mono" rows={14} value={asText} onChange={(e) => setAsText(e.target.value)} />
          {textError && <div className="error-box">{textError}</div>}
        </>
      )}
      <div className="line">
        <button className="btn small" onClick={() => (asText === null ? setAsText(JSON.stringify(item, null, 2)) : applyText())}>
          {asText === null ? 'Edit as text' : 'Back to pickers'}
        </button>
      </div>

      <div className="small muted">With this item as it stands</div>
      {preview && (
        <div className="map-preview">
          <div>Quantity<b>{num(preview.line.quantity, 0)} {item.unit}</b></div>
          <div>Cost<b>{cur(preview.line.cost)}</b></div>
          <div>Cost Rate<b>{num(preview.line.cost_rate, 2)}</b></div>
          <div>Sell Rate<b>{num(preview.line.sell_rate, 2)}</b></div>
        </div>
      )}
      {preview?.line.error && <div className="error-box">{preview.line.error}</div>}
      {previewError && <div className="error-box">{previewError}</div>}
      {preview && (problems.length === 0
        ? <div className="small"><span className="badge ok">Every cost recovered once</span></div>
        : problems.map(([k, c]) => (
          <div key={k} className="small up">
            {costOpt(k)?.label ?? k}: {Math.abs(c.unrecovered) >= 1 && `${cur(c.unrecovered)} not recovered`}{Math.abs(c.unrecovered) >= 1 && Math.abs(c.recovered_twice) >= 1 && ', '}{Math.abs(c.recovered_twice) >= 1 && `${cur(c.recovered_twice)} recovered twice`}
          </div>
        )))}
      <label className="field">Reason<input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Why this mapping (kept on the audit trail)" /></label>
    </Modal>
  )
}
