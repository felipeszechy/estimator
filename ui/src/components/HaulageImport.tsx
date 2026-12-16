import { Route, Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { api } from '../api'
import { useApp } from '../state'
import { Modal } from './ui'

interface Result {
  simulation_rows: number
  columns: Record<string, string>
  distance_unit: string
  blocks_matched: number
  blocks_without: string[]
  blocks_without_count: number
  unmatched: string[]
  unmatched_count: number
  changes: { block: string; field: string; old: number | null; new: number }[]
  change_count: number
  warnings: string[]
}
interface Pending { filename: string; content_base64: string; distance_unit: string; reason: string; result?: Result; error?: string }

const FIELD: Record<string, string> = {
  loaded_travel_time: 'Loaded travel time (min)', unloaded_travel_time: 'Unloaded travel time (min)',
  loaded_haul_distance: 'Loaded haul distance (km)', unloaded_haul_distance: 'Unloaded haul distance (km)',
}

/** Read travel times and distances from a haulage simulation export into the blocks. */
export function HaulageImport({ compact = false }: { compact?: boolean } = {}) {
  const { mutate, session } = useApp()
  const input = useRef<HTMLInputElement>(null)
  const [p, setP] = useState<Pending | null>(null)
  const readOnly = session?.project?.read_only ?? false

  const preview = async (next: Pending) => {
    try {
      const result = await api.post<Result>('/api/import-haulage', { ...next, result: undefined, error: undefined, preview: true })
      setP({ ...next, result, error: undefined })
    } catch (e) {
      setP({ ...next, result: undefined, error: String(e instanceof Error ? e.message : e) })
    }
  }
  const pick = async (f: File | undefined) => {
    if (!f) return
    const buf = new Uint8Array(await f.arrayBuffer())
    let bin = ''
    for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000))
    await preview({ filename: f.name, content_base64: btoa(bin), distance_unit: 'auto', reason: '' })
    if (input.current) input.current.value = ''
  }
  const run = async () => {
    if (!p?.result) return
    const ok = await mutate(() => api.post('/api/import-haulage', { filename: p.filename, content_base64: p.content_base64, distance_unit: p.distance_unit, reason: p.reason, preview: false }),
      `Travel times and distances updated for ${p.result.blocks_matched} blocks; everything has been recalculated`)
    if (ok) setP(null)
  }
  const r = p?.result
  return (
    <>
      <button className="btn small" disabled={readOnly} onClick={() => input.current?.click()} title="Import haulage simulation: Excel or CSV export of a haulage simulation"><Route size={14} />{!compact && 'Import haulage simulation'}</button>
      <input ref={input} type="file" accept=".xlsx,.xlsm,.csv,.txt" style={{ display: 'none' }} onChange={(e) => void pick(e.target.files?.[0])} />
      {p && (
        <Modal title={`Haulage simulation: ${p.filename}`} onClose={() => setP(null)} onOk={run} okLabel={r ? `Update ${r.blocks_matched} blocks` : 'Update'} okDisabled={!r || r.change_count === 0}>
          {p.error && <div className="error-box">{p.error}</div>}
          {r && (
            <div className="stack small" style={{ gap: 10 }}>
              <div><b>{r.simulation_rows}</b> simulation rows; <b>{r.blocks_matched}</b> blocks matched; <b>{r.change_count}</b> values change.</div>
              <div className="muted">Columns read: {Object.entries(r.columns).map(([k, v]) => `${v} as ${k.replace(/_/g, ' ')}`).join('; ')}.</div>
              <label className="field">Distances in the file
                <select className="input" value={p.distance_unit === 'auto' ? r.distance_unit : p.distance_unit} onChange={(e) => void preview({ ...p, distance_unit: e.target.value })}>
                  <option value="m">Metres</option>
                  <option value="km">Kilometres</option>
                </select>
              </label>
              {r.warnings.map((w) => <div key={w} className="muted">{w}</div>)}
              {r.unmatched_count > 0 && <div className="error-box">{r.unmatched_count} simulation rows match no block and are not used: {r.unmatched.slice(0, 5).join('; ')}{r.unmatched_count > 5 ? '…' : ''}</div>}
              {r.blocks_without_count > 0 && <div className="muted">{r.blocks_without_count} blocks have no simulation result and keep their values.</div>}
              {r.changes.length > 0 && (
                <div style={{ maxHeight: 220, overflow: 'auto', border: '1px solid var(--line)', borderRadius: 8 }}>
                  <table className="t">
                    <thead><tr><th>Block</th><th>Field</th><th className="num">Now</th><th className="num">From the simulation</th></tr></thead>
                    <tbody>{r.changes.slice(0, 100).map((c) => <tr key={c.block + c.field}><td className="mono">{c.block}</td><td>{FIELD[c.field] ?? c.field}</td><td className="num">{c.old ?? '–'}</td><td className="num"><b>{c.new}</b></td></tr>)}</tbody>
                  </table>
                </div>
              )}
              <label className="field">Reason<input className="input" value={p.reason} onChange={(e) => setP({ ...p, reason: e.target.value })} placeholder="For example: haul road design revision 3" /></label>
              <div className="muted">Rows are matched to blocks by key, or by pit, stage, bench and material class. Where several rows fall on one block, their results are averaged by volume.</div>
            </div>
          )}
          {!r && !p.error && <div className="muted"><Upload size={14} /> Reading the file…</div>}
        </Modal>
      )}
    </>
  )
}
