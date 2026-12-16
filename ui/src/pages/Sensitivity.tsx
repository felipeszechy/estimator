import { Play, Square } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import { Chart } from '../components/Chart'
import { PickMenu } from '../components/PickMenu'
import { Card } from '../components/ui'
import { money, num } from '../format'
import { useApp, useData } from '../state'

interface DriverDef { entity: string; field: string; label: string; key: string | null; low: number; high: number; most_likely: number; where?: Record<string, string[]> }
interface Level { name: string; label: string; level: boolean; values: string[] }
interface Meta { drivers: DriverDef[]; inputs: { entity: string; field: string; label: string }[]; outputs: { entity: string; field: string; label: string }[] }
interface Bar { driver: string; low: number; high: number; swing: number; low_change: number; high_change: number }
interface Tornado { base: number; bars: Bar[] }
interface Spider { base: number; steps: number[]; lines: { driver: string; points: { change: number; value: number; output_change: number }[] }[] }
interface McOut { base: number; mean: number; p10: number; p50: number; p90: number; minimum: number; maximum: number; failed_runs: number; histogram: { counts: number[]; edges: number[] }; exceedance: { value: number; probability: number }[]; drivers: { driver: string; rank_correlation: number }[] }
interface Mc { runs: number; seed: number; method: string; processes?: number; outputs: Record<string, McOut> }

type Tab = 'tornado' | 'spider' | 'mc'

export function Sensitivity() {
  const { session, revision, toast } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const meta = useData<Meta>('/api/sensitivity/drivers')
  const levels = useData<{ attributes: Level[] }>('/api/levels')
  const [tab, setTab] = useState<Tab>('tornado')
  const [output, setOutput] = useState('sell_value')
  const [drivers, setDrivers] = useState<(DriverDef & { on: boolean })[]>([])
  const [runs, setRuns] = useState(1000)
  const [seed, setSeed] = useState(1)
  const [result, setResult] = useState<{ tab: Tab; data: Tornado | Spider | Mc; revision: number } | null>(null)
  const [running, setRunning] = useState(false)
  // A Monte Carlo simulation runs in the background: how far it has gone, and a way to stop it.
  const [job, setJob] = useState<{ id: string; done: number; runs: number; left: number | null } | null>(null)
  const stopJob = useRef<string | null>(null)

  useEffect(() => {
    if (meta.data && drivers.length === 0) setDrivers(meta.data.drivers.map((d) => ({ ...d, low: -10, high: 10, most_likely: 0, on: true })))
  }, [meta.data, drivers.length])

  const run = async (t: Tab = tab) => {
    setRunning(true)
    try {
      const body = { output_entity: 'Totals', output_field: output, runs, seed, drivers: drivers.filter((d) => d.on).map(({ on: _on, ...d }) => d) }
      if (t === 'mc') {
        const { id } = await api.post<{ id: string }>('/api/sensitivity/monte-carlo/start', body)
        stopJob.current = id
        setJob({ id, done: 0, runs, left: null })
        for (;;) {
          await new Promise((r) => setTimeout(r, 400))
          const st = await api.get<{ state: string; done: number; runs: number; seconds_left: number | null; result: Mc | null; error: string | null }>(`/api/sensitivity/jobs/${id}`)
          setJob({ id, done: st.done, runs: st.runs, left: st.seconds_left })
          if (st.state === 'done' && st.result) { setResult({ tab: t, data: st.result, revision }); break }
          if (st.state === 'stopped') { toast('Simulation stopped'); break }
          if (st.state === 'failed') { toast(st.error ?? 'The simulation failed', true); break }
        }
        return
      }
      const path = t === 'tornado' ? '/api/sensitivity/tornado' : '/api/sensitivity/spider'
      const data = await api.post<Tornado | Spider | Mc>(path, body)
      setResult({ tab: t, data, revision })
    } catch (e) {
      toast(String(e), true)
    } finally {
      setRunning(false)
      setJob(null)
      stopJob.current = null
    }
  }
  const stop = () => { if (stopJob.current) void api.post(`/api/sensitivity/jobs/${stopJob.current}/stop`) }
  const outLabel = meta.data?.outputs.find((o) => o.field === output)?.label ?? output
  const stale = result && result.revision !== revision
  const isMoney = !output.includes('volume') && !output.includes('mass') && !output.includes('hours') && !output.includes('headcount')
  const fmt = (v: number) => (isMoney ? money(v, cur, true) : num(v, 2))

  const chart = useMemo(() => {
    if (!result) return null
    if (result.tab === 'tornado') {
      const t = result.data as Tornado
      const bars = t.bars.slice().reverse()
      return {
        tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, formatter: (p: { dataIndex: number }[]) => { const b = bars[p[0].dataIndex]; return `${b.driver}<br/>${b.low_change}%: ${fmt(b.low)}<br/>+${b.high_change}%: ${fmt(b.high)}` } },
        grid: { left: 190, right: 40, top: 30, bottom: 50 },
        xAxis: { type: 'value', name: isMoney ? `${cur} m` : '', nameLocation: 'middle', nameGap: 28, axisLabel: { formatter: (v: number) => (isMoney ? num((v + t.base) / 1e6, 1) : num(v + t.base, 1)) } },
        legend: { top: 0, right: 10 },
        yAxis: { type: 'category', data: bars.map((b) => b.driver) },
        series: [
          { name: 'Driver at its low end', type: 'bar', stack: 's', data: bars.map((b) => b.low - t.base), itemStyle: { color: '#12b76a' } },
          { name: 'Driver at its high end', type: 'bar', stack: 's', data: bars.map((b) => b.high - t.base), itemStyle: { color: '#d92d20' } },
        ],
      }
    }
    if (result.tab === 'spider') {
      const s = result.data as Spider
      return {
        tooltip: { trigger: 'axis' },
        legend: { type: 'scroll', bottom: 0 },
        grid: { left: 60, right: 30, top: 20, bottom: 60 },
        xAxis: { type: 'category', name: 'Driver change, %', data: s.steps.map((x) => `${x > 0 ? '+' : ''}${x}%`) },
        yAxis: { type: 'value', name: `${outLabel} change, %` },
        series: s.lines.map((l) => ({ name: l.driver, type: 'line', data: l.points.map((p) => p.output_change === null ? null : Number(p.output_change.toFixed(3))) })),
      }
    }
    return null
  }, [result, outLabel]) // eslint-disable-line react-hooks/exhaustive-deps

  const mc = result?.tab === 'mc' ? (result.data as Mc) : null
  const mcOut = mc ? mc.outputs[`Totals.${output}`] ?? Object.values(mc.outputs)[0] : null
  const hist = useMemo(() => {
    if (!mcOut) return null
    const mids = mcOut.histogram.counts.map((_, i) => (mcOut.histogram.edges[i] + mcOut.histogram.edges[i + 1]) / 2)
    return {
      tooltip: { trigger: 'axis' },
      grid: { left: 60, right: 60, top: 30, bottom: 40 },
      xAxis: { type: 'value', min: mcOut.minimum, max: mcOut.maximum, axisLabel: { formatter: (v: number) => fmt(v) } },
      yAxis: [{ type: 'value', name: 'Runs' }, { type: 'value', name: 'Probability of exceeding', max: 1, splitLine: { show: false } }],
      series: [
        { name: 'Runs', type: 'bar', barWidth: '90%', data: mids.map((m, i) => [m, mcOut.histogram.counts[i]]), itemStyle: { color: '#93b4f5' },
          markLine: { symbol: 'none', label: { formatter: '{b}' }, data: [{ name: 'P10', xAxis: mcOut.p10 }, { name: 'P50', xAxis: mcOut.p50 }, { name: 'P90', xAxis: mcOut.p90 }, { name: 'Base', xAxis: mcOut.base, lineStyle: { color: '#f59e0b', type: 'solid' }, label: { position: 'insideEndTop', formatter: 'Base' } }] } },
        { name: 'Probability of exceeding', type: 'line', yAxisIndex: 1, symbol: 'none', smooth: true, data: mcOut.exceedance.map((e) => [e.value, e.probability]), lineStyle: { width: 2, color: '#0f1b2a' } },
      ],
    }
  }, [mcOut]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="page fill">
      <div className="tabs">
        {(['tornado', 'spider', 'mc'] as Tab[]).map((t) => (
          <button key={t} className={tab === t ? 'active' : ''} onClick={() => setTab(t)}>{t === 'tornado' ? 'Tornado' : t === 'spider' ? 'Spider' : 'Monte Carlo'}</button>
        ))}
      </div>
      <div className="page">
        <div className="two" style={{ gridTemplateColumns: 'minmax(0, 2fr) minmax(360px, 1fr)' }}>
          <div className="stack">
            <Card title={tab === 'mc' ? `${outLabel}: probability` : `${outLabel}: what moves it most`}
              hint={stale ? 'Inputs changed since this run: run again' : result ? `base ${fmt(result.tab === 'mc' ? mcOut?.base ?? 0 : (result.data as Tornado).base)}` : 'Run to see the result'}
              actions={job ? (
                <span className="row" style={{ gap: 8 }}>
                  <progress max={job.runs} value={job.done} style={{ width: 140 }} />
                  <span className="small nowrap">{job.done} of {job.runs} runs{job.left !== null ? ` · about ${Math.ceil(job.left)} s left` : ''}</span>
                  <button className="btn small" onClick={stop}><Square size={12} />Stop</button>
                </span>
              ) : <button className="btn small primary" disabled={running} onClick={() => run()}><Play size={13} />{running ? 'Running…' : 'Run'}</button>}>
              {result?.tab === tab && tab !== 'mc' && chart && <Chart option={chart} className="chart tall" />}
              {result?.tab === tab && tab === 'mc' && hist && <Chart option={hist} className="chart tall" />}
              {(!result || result.tab !== tab) && <div className="empty">Choose the drivers and ranges on the right, then run.</div>}
            </Card>
            {tab === 'mc' && mcOut && result?.tab === 'mc' && (
              <div className="halves">
                <Card title="Results" hint={`${mc!.runs} runs, seed ${mc!.seed}, ${mc!.method}${(mc!.processes ?? 1) > 1 ? `, shared among ${mc!.processes} processors` : ''}`}>
                  <table className="t"><tbody>
                    {([['Base estimate', mcOut.base], ['Mean', mcOut.mean], ['P10', mcOut.p10], ['P50', mcOut.p50], ['P90', mcOut.p90], ['Minimum', mcOut.minimum], ['Maximum', mcOut.maximum]] as [string, number][]).map(([l, v]) => (
                      <tr key={l}><td>{l}</td><td className="num"><b>{fmt(v)}</b></td></tr>
                    ))}
                    <tr><td>Chance of exceeding the base estimate</td><td className="num"><b>{num(100 * (mcOut.exceedance.find((e) => e.value >= mcOut.base)?.probability ?? 0), 0)}%</b></td></tr>
                  </tbody></table>
                </Card>
                <Card title="Drivers of the spread" hint="rank correlation with the result">
                  {mcOut.drivers.slice(0, 10).map((d) => (
                    <div key={d.driver} className="row" style={{ marginBottom: 6 }}>
                      <span style={{ width: 170 }} className="small">{d.driver}</span>
                      <div className="grow" style={{ background: '#f2f4f7', borderRadius: 4, height: 10 }}>
                        <div style={{ width: `${Math.abs(d.rank_correlation) * 100}%`, height: 10, borderRadius: 4, background: d.rank_correlation >= 0 ? '#d92d20' : '#12b76a' }} />
                      </div>
                      <span className="small mono" style={{ width: 44, textAlign: 'right' }}>{d.rank_correlation.toFixed(2)}</span>
                    </div>
                  ))}
                </Card>
              </div>
            )}
          </div>
          <Card title="Drivers" hint="change applied to every row of the input, or only to the items picked under Items">
            <label className="field" style={{ marginBottom: 12 }}>Result
              <select className="input" value={output} onChange={(e) => setOutput(e.target.value)}>
                {(meta.data?.outputs ?? []).map((o) => <option key={o.field} value={o.field}>{o.label}</option>)}
              </select>
            </label>
            {tab === 'mc' && (
              <div className="row" style={{ marginBottom: 12 }}>
                <label className="field grow">Runs<input className="input" type="number" min={10} max={20000} value={runs} onChange={(e) => setRuns(Number(e.target.value))} /></label>
                <label className="field grow">Seed<input className="input" type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} /></label>
              </div>
            )}
            <table className="t compact">
              <thead><tr><th /><th>Driver</th><th title="Move only the items of some pits, stages, benches, materials... (block and schedule drivers)">Items</th><th className="num">Low %</th>{tab === 'mc' && <th className="num">Likely %</th>}<th className="num">High %</th></tr></thead>
              <tbody>
                {drivers.map((d, i) => (
                  <tr key={i}>
                    <td><input type="checkbox" checked={d.on} onChange={(e) => setDrivers(drivers.map((x, j) => (j === i ? { ...x, on: e.target.checked } : x)))} /></td>
                    <td className="small">{d.label}</td>
                    <td className="small">{['Block', 'BlockQuantity'].includes(d.entity) && levels.data ? (() => {
                      const w = d.where ?? {}
                      const n = Object.values(w).filter((v) => v.length).length
                      const text = n ? Object.entries(w).filter(([, v]) => v.length).map(([k, v]) => `${levels.data!.attributes.find((a) => a.name === k)?.label ?? k}: ${v.length === 1 ? v[0] : v.length}`).join('; ') : 'All'
                      return <PickMenu filter on={n > 0} title="Move only the items with these attributes; nothing ticked moves every item" summary={<>{text}</>}
                        groups={levels.data.attributes.map((a) => ({ label: a.label, chosen: w[a.name] ?? [], items: a.values.map((v) => ({ value: v, label: v })),
                          set: (v: string[]) => setDrivers(drivers.map((x, j) => (j === i ? { ...x, where: { ...w, [a.name]: v } } : x))) }))} />
                    })() : <span className="faint">all</span>}</td>
                    {(['low', ...(tab === 'mc' ? ['most_likely'] : []), 'high'] as ('low' | 'high' | 'most_likely')[]).map((k) => (
                      <td key={k} className="num"><input className="input" style={{ width: 58, padding: '3px 5px', textAlign: 'right' }} type="number" value={d[k]}
                        onChange={(e) => setDrivers(drivers.map((x, j) => (j === i ? { ...x, [k]: Number(e.target.value) } : x)))} /></td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            <AddDriver meta={meta.data} onAdd={(d) => setDrivers([...drivers, { ...d, key: null, low: -10, high: 10, most_likely: 0, on: true }])} />
          </Card>
        </div>
      </div>
    </div>
  )
}

function AddDriver({ meta, onAdd }: { meta: Meta | null; onAdd: (d: { entity: string; field: string; label: string }) => void }) {
  const [v, setV] = useState('')
  if (!meta) return null
  return (
    <div className="row" style={{ marginTop: 12 }}>
      <select className="input grow" value={v} onChange={(e) => setV(e.target.value)}>
        <option value="">Add any input as a driver…</option>
        {meta.inputs.map((i) => <option key={i.entity + '.' + i.field} value={i.entity + '.' + i.field}>{i.label}</option>)}
      </select>
      <button className="btn small" disabled={!v} onClick={() => { const i = meta.inputs.find((x) => x.entity + '.' + x.field === v)!; onAdd(i); setV('') }}>Add</button>
    </div>
  )
}
