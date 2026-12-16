// Review of an estimate: the walk from one version to another, change by change (a waterfall), with the
// direct cost by level before and after; and each override's effect, typed against calculated. Both run on
// the server's own thread with progress, so a very large model never holds up the window.
import { Play, Square } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { money, pct, smart } from '../format'
import { useApp } from '../state'
import { Chart } from './Chart'

interface Job<T> { id: string; state: 'running' | 'done' | 'stopped' | 'failed'; done: number; total: number; result: T | null; error: string | null; seconds_left: number | null }

function useJob<T>() {
  const [job, setJob] = useState<Job<T> | null>(null)
  const live = useRef(true)
  useEffect(() => () => { live.current = false }, [])
  const start = async (path: string) => {
    const { id } = await api.post<{ id: string }>(path)
    const poll = async () => {
      if (!live.current) return
      const j = await api.get<Job<T>>(`/api/review/jobs/${id}`)
      if (!live.current) return
      setJob(j)
      if (j.state === 'running') window.setTimeout(poll, 400)
    }
    setJob({ id, state: 'running', done: 0, total: 1, result: null, error: null, seconds_left: null })
    void poll()
  }
  const stop = () => job && void api.post(`/api/review/jobs/${job.id}/stop`)
  return { job, start, stop, running: job?.state === 'running' }
}

function Progress({ job, stop, what }: { job: Job<unknown>; stop: () => void; what: string }) {
  return (
    <div className="row small" style={{ margin: '6px 0' }}>
      <span className="muted">{what} {job.done} of {job.total}{job.seconds_left ? ` · about ${Math.ceil(job.seconds_left)} s left` : ''}</span>
      <div style={{ flex: 1, height: 6, background: 'var(--line-2)', borderRadius: 3 }}><div style={{ width: `${(100 * job.done) / Math.max(1, job.total)}%`, height: 6, background: 'var(--accent, #2563eb)', borderRadius: 3 }} /></div>
      <button className="btn small" onClick={stop}><Square size={12} />Stop</button>
    </div>
  )
}

interface Step { label: string; kind: string; count: number; total_cost_change: number | null; sell_value_change: number | null }
interface WaterfallOut {
  start: { total_cost: number | null; sell_value: number | null }
  end: { total_cost: number | null; sell_value: number | null }
  steps: Step[]
  levels: { name: string; rows: { value: string; before: number; after: number }[] }[]
}
const LEVEL_LABEL: Record<string, string> = { project: 'Project', mine: 'Site', pit: 'Pit', stage: 'Stage', bench: 'Bench', block_name: 'Block', material_class: 'Material', weathering: 'Weathering', material: 'Material Type', destination: 'Destination', fleet: 'Fleet', blast_pattern: 'Blast Pattern', presplit_design: 'Pre-split Design' }

export function Waterfall({ a, b, names }: { a: string; b: string; names: (x: string) => string }) {
  const { session, revision } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const { job, start, stop, running } = useJob<WaterfallOut>()
  const [measure, setMeasure] = useState<'total_cost' | 'sell_value'>('total_cost')
  const [level, setLevel] = useState('pit')
  const [asked, setAsked] = useState('')
  const key = `${a}|${b}|${revision}`
  const w = asked === key ? job?.result ?? null : null
  const run = () => { setAsked(key); void start(`/api/review/waterfall/start?a=${a}&b=${b}`) }
  const option = useMemo(() => {
    if (!w) return null
    const steps = w.steps.filter((s) => Math.abs(s[`${measure}_change`] ?? 0) >= 0.5)
    const startV = w.start[measure] ?? 0
    const labels = [names(a), ...steps.map((s) => s.label), names(b)]
    const base: number[] = [0]; const up: (number | string)[] = [startV]; const down: (number | string)[] = ['-']
    let run = startV
    for (const s of steps) {
      const d = s[`${measure}_change`] ?? 0
      base.push(d >= 0 ? run : run + d)
      up.push(d >= 0 ? d : '-'); down.push(d < 0 ? -d : '-')
      run += d
    }
    base.push(0); up.push(w.end[measure] ?? run); down.push('-')
    const lo = Math.min(...base.filter((_x, i) => i > 0 && i < base.length - 1), startV, w.end[measure] ?? run) * 0.995
    return {
      grid: { left: 70, right: 16, top: 10, bottom: 110 },
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: (v: number) => money(v, cur) },
      xAxis: { type: 'category', data: labels, axisLabel: { rotate: 35, fontSize: 10, interval: 0, width: 160, overflow: 'truncate' } },
      yAxis: { type: 'value', min: Math.floor(lo), axisLabel: { formatter: (v: number) => smart(v) } },
      series: [
        { type: 'bar', stack: 'w', data: base.map((x) => Math.max(x, lo)), itemStyle: { color: 'transparent' }, tooltip: { show: false } },
        { type: 'bar', stack: 'w', name: 'Up', data: up.map((x, i) => (typeof x === 'number' && (i === 0 || i === up.length - 1) ? x - lo : x)), itemStyle: { color: (p: { dataIndex: number }) => (p.dataIndex === 0 || p.dataIndex === labels.length - 1 ? '#64748b' : '#d92d20') } },
        { type: 'bar', stack: 'w', name: 'Down', data: down, itemStyle: { color: '#12b76a' } },
      ],
    }
  }, [w, measure, a, b, names, cur])
  const lv = w?.levels.find((x) => x.name === level) ?? w?.levels[0]
  return (
    <div>
      <div className="row" style={{ marginBottom: 6 }}>
        <b style={{ fontSize: 14 }}>Step by step</b>
        <span className="small muted">each group of changes applied in turn, from {names(a)} to {names(b)}</span>
        <span className="grow" />
        {w && <select className="input" value={measure} onChange={(e) => setMeasure(e.target.value as 'total_cost')}><option value="total_cost">Total cost</option><option value="sell_value">Sell value</option></select>}
        {!running && <button className="btn small primary" onClick={run}><Play size={13} />{w ? 'Again' : 'Explain the difference'}</button>}
      </div>
      {running && job && <Progress job={job} stop={stop} what="Step" />}
      {job?.state === 'failed' && asked === key && <div className="error-box">{job.error}</div>}
      {w && option && (
        <div className="halves">
          <div><Chart option={option} className="chart" /></div>
          <div style={{ maxHeight: 330, overflow: 'auto' }}>
            <table className="t compact">
              <thead><tr><th>Change</th><th className="num">Total cost</th><th className="num">Sell value</th></tr></thead>
              <tbody>
                {w.steps.map((s, i) => <tr key={i}><td className="small">{s.label}</td><td className={'num ' + ((s.total_cost_change ?? 0) > 0 ? 'up' : 'down')}>{money(s.total_cost_change, cur)}</td><td className="num">{money(s.sell_value_change, cur)}</td></tr>)}
                <tr><td><b>From {names(a)} to {names(b)}</b></td><td className="num"><b>{money((w.end.total_cost ?? 0) - (w.start.total_cost ?? 0), cur)}</b></td><td className="num"><b>{money((w.end.sell_value ?? 0) - (w.start.sell_value ?? 0), cur)}</b></td></tr>
              </tbody>
            </table>
          </div>
        </div>
      )}
      {w && lv && (
        <div style={{ marginTop: 10 }}>
          <div className="row" style={{ marginBottom: 4 }}>
            <b style={{ fontSize: 14 }}>Direct cost by</b>
            <select className="input" value={lv.name} onChange={(e) => setLevel(e.target.value)}>
              {w.levels.map((x) => <option key={x.name} value={x.name}>{LEVEL_LABEL[x.name] ?? x.name}</option>)}
            </select>
            <span className="small muted">load and haul plus drill and blast of the scheduled items</span>
          </div>
          <div style={{ maxHeight: 300, overflow: 'auto' }}>
            <table className="t compact">
              <thead><tr><th>{LEVEL_LABEL[lv.name] ?? lv.name}</th><th className="num">{names(a)}</th><th className="num">{names(b)}</th><th className="num">Difference</th><th className="num">%</th></tr></thead>
              <tbody>
                {lv.rows.map((r) => { const d = r.after - r.before; return <tr key={r.value}><td>{r.value || '(blank)'}</td><td className="num">{money(r.before, cur)}</td><td className="num">{money(r.after, cur)}</td><td className={'num ' + (d > 0 ? 'up' : d < 0 ? 'down' : '')}>{money(d, cur)}</td><td className="num">{pct(r.before ? (d / Math.abs(r.before)) * 100 : null)}</td></tr> })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}

interface Impact { entity: string; field: string; key: string; label: string; typed: number; calculated: number | null; reason: string; author: string; set_at: string; total_cost_impact: number | null; sell_value_impact: number | null }

export function OverrideImpact() {
  const { session, go, revision } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const { job, start, stop, running } = useJob<{ base: { total_cost: number }; overrides: Impact[] }>()
  const [asked, setAsked] = useState(-1)
  const r = asked === revision ? job?.result ?? null : null
  return (
    <div>
      <div className="row" style={{ marginBottom: 6 }}>
        <span className="small muted">each override taken out alone (the others kept) to see what it does to the total, with the value typed against the value the model calculates</span>
        <span className="grow" />
        {!running && <button className="btn small primary" onClick={() => { setAsked(revision); void start('/api/review/overrides/start') }}><Play size={13} />{r ? 'Again' : 'Work it out'}</button>}
      </div>
      {running && job && <Progress job={job} stop={stop} what="Override" />}
      {job?.state === 'failed' && <div className="error-box">{job.error}</div>}
      {r && (r.overrides.length === 0 ? <div className="empty">No overrides.</div> : (
        <div style={{ maxHeight: 420, overflow: 'auto' }}>
          <table className="t compact">
            <thead><tr><th>Where</th><th className="num">Typed</th><th className="num">Calculated</th><th className="num">Typed vs calculated</th><th className="num">Effect on total cost</th><th className="num">on sell value</th><th>Reason</th><th>Who</th></tr></thead>
            <tbody>
              {r.overrides.map((o) => (
                <tr key={o.entity + o.field + o.key} className="click" onClick={() => go('grid', { entity: o.entity, key: o.key, field: o.field })} title="Open it in the Database view">
                  <td className="small">{o.label} <span className="mono faint">{o.key}</span></td>
                  <td className="num">{smart(o.typed)}</td><td className="num">{smart(o.calculated)}</td>
                  <td className="num">{o.calculated ? pct(((o.typed - o.calculated) / Math.abs(o.calculated)) * 100) : ''}</td>
                  <td className={'num ' + ((o.total_cost_impact ?? 0) > 0 ? 'up' : (o.total_cost_impact ?? 0) < 0 ? 'down' : '')}>{money(o.total_cost_impact, cur)}</td>
                  <td className="num">{money(o.sell_value_impact, cur)}</td>
                  <td className="small">{o.reason}</td><td className="small">{o.author}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  )
}
