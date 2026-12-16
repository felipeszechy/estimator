import { CalendarDays, Eye, FolderOpen, Plus, Save, ShieldCheck, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api'
import type { FileSafety, ProjectInfo } from '../api'
import { Card } from '../components/ui'
import { useApp, useData } from '../state'

interface Segment { granularity: string; periods: number; phase: string }
interface PeriodRow { key: string; number: number; label: string; granularity: string; phase: string; start_date: string; days: number }

const GRAN = [['week', 'Weeks'], ['month', 'Months'], ['quarter', 'Quarters'], ['year', 'Years']]
const PHASES = ['Pre-project', 'Operations', 'Closure']

export function Settings() {
  const { session, mutate, toast } = useApp()
  const p = session?.project
  const ro = p?.read_only
  const [name, setName] = useState(p?.name ?? '')
  const [client, setClient] = useState(p?.client ?? '')
  const [currency, setCurrency] = useState(p?.currency ?? 'AUD')
  const cal = p?.calendar
  const [start, setStart] = useState(cal?.start ?? '2026-01-01')
  const [first, setFirst] = useState(cal?.first_number ?? 1)
  const [segs, setSegs] = useState<Segment[]>(cal?.segments ?? [{ granularity: 'month', periods: 12, phase: 'Operations' }])
  const [preview, setPreview] = useState<PeriodRow[] | null>(null)
  const [reallocate, setReallocate] = useState(true)
  const [reason, setReason] = useState('')

  useEffect(() => {
    let live = true
    api.post<{ periods: PeriodRow[] }>('/api/calendar', { start, first_number: first, segments: segs, preview: true })
      .then((r) => live && setPreview(r.periods))
      .catch(() => live && setPreview(null))
    return () => { live = false }
  }, [start, first, segs])

  const saveDetails = async () => {
    for (const [k, v] of [['name', name], ['client', client], ['currency', currency]] as const) {
      if (v !== (p as unknown as Record<string, string>)?.[k]) await mutate(() => api.post('/api/project/meta', { name: k, value: v, reason: 'Project details' }))
    }
    toast('Project details saved')
  }
  const applyCalendar = () => mutate(() => api.post('/api/calendar', { start, first_number: first, segments: segs, reason, reallocate }), 'Calendar applied; every period, quantity and cost has been recalculated')
  const pre = segs.filter((s) => s.phase === 'Pre-project').reduce((a, s) => a + s.periods, 0)

  return (
    <div className="page">
      <div className="stack">
        <Card title="Project details" actions={!ro && <button className="btn small primary" onClick={saveDetails}><Save size={14} />Save details</button>}>
          <div className="row" style={{ alignItems: 'flex-end' }}>
            <label className="field grow">Project name<input className="input" value={name} onChange={(e) => setName(e.target.value)} disabled={ro} /></label>
            <label className="field grow">Client<input className="input" value={client} onChange={(e) => setClient(e.target.value)} disabled={ro} /></label>
            <label className="field" style={{ width: 120 }}>Currency<input className="input" value={currency} onChange={(e) => setCurrency(e.target.value.toUpperCase().slice(0, 3))} disabled={ro} /></label>
          </div>
          <div className="small muted" style={{ marginTop: 10 }}>File: <span className="mono">{p?.path}</span></div>
        </Card>
        <div className="two">
          <Card title={<span className="row"><CalendarDays size={16} />Calendar</span>} hint="any mix of weeks, months, quarters and years; pre-project periods are numbered below one">
            <div className="row" style={{ alignItems: 'flex-end', marginBottom: 14 }}>
              <label className="field">First day<input className="input" type="date" value={start} onChange={(e) => setStart(e.target.value)} disabled={ro} /></label>
              <label className="field">First period number<input className="input" type="number" max={1} value={first} onChange={(e) => setFirst(Math.min(1, Number(e.target.value)))} disabled={ro} /></label>
              <span className="small muted">{first < 1 ? `${1 - first} periods before period 1` : 'Starts at period 1'}{pre ? ` · ${pre} marked pre-project` : ''}</span>
            </div>
            <table className="t">
              <thead><tr><th>Segment</th><th>Granularity</th><th className="num">Periods</th><th>Phase</th><th /></tr></thead>
              <tbody>
                {segs.map((s, i) => (
                  <tr key={i}>
                    <td>{i + 1}</td>
                    <td><select className="input" value={s.granularity} disabled={ro} onChange={(e) => setSegs(segs.map((x, j) => (j === i ? { ...x, granularity: e.target.value } : x)))}>{GRAN.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></td>
                    <td className="num"><input className="input" style={{ width: 80, textAlign: 'right' }} type="number" min={1} value={s.periods} disabled={ro} onChange={(e) => setSegs(segs.map((x, j) => (j === i ? { ...x, periods: Math.max(1, Number(e.target.value)) } : x)))} /></td>
                    <td><select className="input" value={s.phase} disabled={ro} onChange={(e) => setSegs(segs.map((x, j) => (j === i ? { ...x, phase: e.target.value } : x)))}>{PHASES.map((v) => <option key={v}>{v}</option>)}</select></td>
                    <td>{!ro && segs.length > 1 && <button className="btn small" title="Remove segment" onClick={() => setSegs(segs.filter((_, j) => j !== i))}><Trash2 size={13} /></button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!ro && (
              <div className="stack" style={{ marginTop: 14, gap: 10 }}>
                <div><button className="btn small" onClick={() => setSegs([...segs, { granularity: 'quarter', periods: 4, phase: 'Operations' }])}><Plus size={14} />Add segment</button></div>
                <label className="row small"><input type="checkbox" checked={reallocate} onChange={(e) => setReallocate(e.target.checked)} />Share scheduled quantities onto the new periods by the days they overlap (total volume is kept)</label>
                <label className="field">Reason<input className="input" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="For example: client asked for quarterly reporting after year two" /></label>
                <div><button className="btn primary" disabled={!preview} onClick={applyCalendar}><Save size={14} />Apply calendar</button></div>
                <div className="small muted">Fixed manning, indirect and establishment items keep their period numbers; review them after a change. Quantities in periods that no longer exist are reported by the checks.</div>
              </div>
            )}
          </Card>
          <Card title={<span className="row"><Eye size={16} />Preview</span>} hint={preview ? `${preview.length} periods` : 'not a valid calendar'} pad={false}>
            <div style={{ maxHeight: 520, overflow: 'auto' }}>
              <table className="t">
                <thead><tr><th className="num">No.</th><th>Period</th><th>Starts</th><th className="num">Days</th><th>Phase</th></tr></thead>
                <tbody>
                  {(preview ?? []).map((r) => (
                    <tr key={r.key}><td className="num">{r.number}</td><td>{r.label}</td><td className="nowrap">{new Date(r.start_date).toLocaleDateString('en-GB')}</td><td className="num">{r.days}</td>
                      <td><span className={'badge ' + (r.phase === 'Pre-project' ? 'amber' : r.phase === 'Closure' ? 'info' : '')}>{r.phase}</span></td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
        <FileSafetyCard />
      </div>
    </div>
  )
}

function FileSafetyCard() {
  const { mutate, toast } = useApp()
  const { data, reload } = useData<FileSafety>('/api/file-safety')
  const copyNow = async () => {
    try { await api.post('/api/file-safety/backup'); reload(); toast('Copy made') } catch (e) { toast(String(e), true) }
  }
  const open = (file: string) => mutate(() => api.post<ProjectInfo>('/api/file-safety/open-copy', { path: file }),
    'The copy was saved next to the project under a new name and opened; the project itself is unchanged')
  const mb = (n: number) => `${(n / 1048576).toFixed(1)} MB`
  return (
    <Card title={<span className="row"><ShieldCheck size={16} />File safety</span>}
      hint="a copy is kept on this computer when the project opens and every 10 minutes while it changes: the newest 8 and one a day for a week"
      actions={<button className="btn small" onClick={copyNow}><Save size={14} />Copy now</button>} pad={false}>
      <div style={{ padding: '8px 12px' }} className="small">
        {data?.sync ? <div><b>{data.sync} folder.</b> {data.advice}</div> : <div>Not in a sync folder.</div>}
        {!!data?.conflicts.length && (
          <div style={{ marginTop: 4, color: "var(--bad)" }}><b>Conflicted copies next to this project:</b> {data.conflicts.join(', ')}. Two computers changed it at once.
            Open each to see which holds the work you want, then move the others away.</div>
        )}
        <div className="muted" style={{ marginTop: 4 }}>Copies are kept in <span className="mono">{data?.backup_folder}</span></div>
      </div>
      <div style={{ maxHeight: 260, overflow: 'auto' }}>
        <table className="t">
          <thead><tr><th>Copy taken</th><th className="num">Size</th><th /></tr></thead>
          <tbody>
            {(data?.copies ?? []).map((c) => (
              <tr key={c.file}><td className="nowrap">{new Date(c.at).toLocaleString('en-GB')}</td><td className="num">{mb(c.size)}</td>
                <td><button className="btn small" title="Open this copy as a new file next to the project" onClick={() => open(c.file)}><FolderOpen size={14} />Open copy</button></td></tr>
            ))}
          </tbody>
        </table>
        {data && !data.copies?.length && <div className="empty">No copies yet.</div>}
      </div>
    </Card>
  )
}
