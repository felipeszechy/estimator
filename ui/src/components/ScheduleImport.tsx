import { CalendarPlus } from 'lucide-react'
import { useRef, useState } from 'react'
import { api } from '../api'
import { num } from '../format'
import { useApp } from '../state'
import { Modal } from './ui'

interface Result {
  header_row: number
  item_column: string
  periods: { column: string; period: string; label: string; shared: boolean }[]
  matched_by: 'levels' | 'block key'
  split_rows: number
  physical_columns: string[]
  rows_with_file_density: number
  outside_calendar: number
  other_columns: string[]
  items: number
  unmatched_items: string[]
  no_density: string[]
  unit: string
  quantity_in: number
  volume: number
  current_volume: number
  sheets: string[]
  cells: number
  changes: number
}
interface Pending { filename: string; content_base64: string; unit: string; mode: string; sheet: string | null; reason: string; result?: Result; error?: string }

const UNIT: Record<string, string> = { bcm: 'Bank cubic metres (bcm)', wmt: 'Wet tonnes', dmt: 'Dry tonnes' }

/** The client's mine schedule as it is sent: items down, periods across, in volume or tonnes. */
export function ScheduleImport({ compact = false }: { compact?: boolean } = {}) {
  const { mutate, session } = useApp()
  const input = useRef<HTMLInputElement>(null)
  const [p, setP] = useState<Pending | null>(null)
  const readOnly = session?.project?.read_only ?? false

  const preview = async (next: Pending) => {
    try {
      const { result: _r, error: _e, ...body } = next
      const result = await api.post<Result>('/api/schedule/import', { ...body, preview: true })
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
    await preview({ filename: f.name, content_base64: btoa(bin), unit: 'bcm', mode: 'replace', sheet: null, reason: '' })
    if (input.current) input.current.value = ''
  }
  const run = async () => {
    if (!p?.result) return
    const { result: _r, error: _e, ...body } = p
    const ok = await mutate(() => api.post('/api/schedule/import', { ...body, preview: false, reason: p.reason || `Client schedule ${p.filename}` }),
      `Client schedule imported: ${num(p.result.volume, 0)} bcm in ${p.result.periods.length} periods`)
    if (ok) setP(null)
  }
  const r = p?.result
  const first = r?.periods[0]
  const last = r?.periods[r.periods.length - 1]
  return (
    <>
      <button className="btn small" disabled={readOnly} onClick={() => input.current?.click()}
        title="Import the client's schedule: items down, periods across (dates or labels such as Jan 2026), in bcm or tonnes">
        <CalendarPlus size={14} />{!compact && 'Import schedule'}
      </button>
      <input ref={input} type="file" accept=".xlsx,.xlsm,.csv,.txt" style={{ display: 'none' }} onChange={(e) => void pick(e.target.files?.[0])} />
      {p && (
        <Modal wide title={`Client schedule: ${p.filename}`} onClose={() => setP(null)} onOk={run}
          okLabel={r ? `Import ${num(r.volume, 0)} bcm` : 'Import'} okDisabled={!r || r.cells === 0}>
          <div className="row" style={{ gap: 12 }}>
            {(r?.sheets.length ?? 0) > 1 && (
              <label className="field">Sheet
                <select className="input" value={p.sheet ?? r!.sheets[0]} onChange={(e) => void preview({ ...p, sheet: e.target.value })}>
                  {r!.sheets.map((s) => <option key={s}>{s}</option>)}
                </select>
              </label>
            )}
            <label className="field">Quantities in the file
              <select className="input" value={p.unit} onChange={(e) => void preview({ ...p, unit: e.target.value })}>
                {Object.entries(UNIT).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            <label className="field">How to apply it
              <select className="input" value={p.mode} onChange={(e) => void preview({ ...p, mode: e.target.value })}>
                <option value="replace">Replace the whole schedule with the file</option>
                <option value="merge">Only set the blocks and periods in the file</option>
              </select>
            </label>
          </div>
          {p.error && <div className="error-box">{p.error}</div>}
          {r && (
            <div className="stack small" style={{ gap: 8 }}>
              <div>
                Header in row <b>{r.header_row}</b>; items {r.matched_by === 'levels' ? <>matched by their levels in columns <b>{r.item_column}</b></> : <>in column <b>{r.item_column}</b></>}; <b>{r.periods.length}</b> period columns
                {first && last && <> from <b>{first.label}</b> to <b>{last.label}</b></>}.
                {r.periods.some((x) => x.shared) && <> {r.periods.filter((x) => x.shared).length} columns are longer or shorter than the calendar's periods and are shared among them by days.</>}
              </div>
              {r.split_rows > 0 && <div>{r.split_rows} rows stand for several blocks each and are shared among them by block model volume (or what each holds in the schedule now, or equally).</div>}
              {r.physical_columns.length > 0 && <div>Density and moisture read from the file ({r.physical_columns.join(', ')}) for {r.rows_with_file_density} rows; the others use each block's.</div>}
              {r.outside_calendar > 0.5 && <div className="error-box">{num(r.outside_calendar, 0)} bcm fall outside the project calendar and are left out. Extend the calendar to include them.</div>}
              <div>
                <b>{r.items}</b> blocks, <b>{r.cells}</b> block-periods: {num(r.quantity_in, 0)} {r.unit === 'bcm' ? 'bcm' : r.unit === 'wmt' ? 'wet tonnes' : 'dry tonnes'} in the file
                {r.unit !== 'bcm' && <> = <b>{num(r.volume, 0)} bcm</b> with the density of each row or block</>}.
                {' '}The schedule now holds {num(r.current_volume, 0)} bcm
                {r.current_volume ? ` (${r.volume >= r.current_volume ? '+' : ''}${num(((r.volume - r.current_volume) / r.current_volume) * 100, 1)}%)` : ''}; <b>{r.changes}</b> cells change.
              </div>
              {r.other_columns.length > 0 && <div className="muted">Not read: {r.other_columns.join(', ')}.</div>}
              {r.unmatched_items.length > 0 && <div className="error-box">{r.unmatched_items.length} items match no block and are left out: {r.unmatched_items.slice(0, 8).join(', ')}{r.unmatched_items.length > 8 ? '…' : ''}. Add them as blocks first to include them.</div>}
              {r.no_density.length > 0 && <div className="error-box">{r.no_density.length} blocks have no density for their material, so their tonnes are left out: {r.no_density.slice(0, 8).join(', ')}</div>}
              <label className="field">Reason<input className="input" value={p.reason} onChange={(e) => setP({ ...p, reason: e.target.value })} placeholder={`For example: client schedule revision C (${p.filename})`} /></label>
              <div className="muted">One step: Ctrl+Z puts the schedule back as it was.</div>
            </div>
          )}
        </Modal>
      )}
    </>
  )
}
