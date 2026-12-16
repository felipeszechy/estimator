import { CheckCircle2, GitCompare, RotateCcw, Save, Send } from 'lucide-react'
import { useMemo, useState } from 'react'
import { api } from '../api'
import type { Version } from '../api'
import { Chart } from '../components/Chart'
import { OverrideImpact, Waterfall } from '../components/Review'
import { Card, Status, usePrompt } from '../components/ui'
import { money, num, pct, smart, when } from '../format'
import { useApp, useData } from '../state'

interface Delta { before: number | null; after: number | null; difference: number | null; difference_percent: number | null }
interface Comparison {
  inputs: { entity: string; key: string; field?: string; change: string; before?: unknown; after?: unknown; reason?: string }[]
  input_changes: number
  totals: ({ field: string; label: string; unit: string } & Delta)[]
  rates: { code: string; description: string; unit: string; sell_rate: Delta; quantity: Delta; amount: Delta }[]
  periods: Record<string, ({ period: string } & Delta)[]>
}

export function Versions() {
  const { mutate, session, go } = useApp()
  const ro = session?.project?.read_only
  const cur = session?.project?.currency ?? 'AUD'
  const { data } = useData<{ versions: Version[] }>('/api/versions')
  const versions = data?.versions ?? []
  const [a, setA] = useState<string>('')
  const [b, setB] = useState<string>('working')
  const left = a || (versions.length ? String(versions[versions.length - 1].number) : '')
  const cmp = useData<Comparison>(left ? `/api/compare?a=${left}&b=${b}` : null, [left, b])
  const prompt = usePrompt()

  const save = async () => {
    const r = await prompt.ask('Save a version', [{ name: 'label', label: 'Label', required: true, value: `Version ${versions.length + 1}` }, { name: 'note', label: 'Note', multiline: true }])
    if (r) await mutate(() => api.post('/api/versions', r), `Version saved with its results and checks`)
  }
  const status = async (v: Version, s: string) => {
    const r = await prompt.ask(`${s === 'Issued' ? 'Issue' : 'Mark as ' + s} version ${v.number}`, [{ name: 'reason', label: s === 'Issued' ? 'Issued to (client, tender reference)' : 'Note' }])
    if (r) await mutate(() => api.post(`/api/versions/${v.number}/status`, { status: s, reason: r.reason }), s === 'Issued' ? `Version ${v.number} issued; it can no longer change` : `Version ${v.number} is ${s}`)
  }
  const restore = async (v: Version) => {
    const r = await prompt.ask(`Restore version ${v.number}`, [{ name: 'reason', label: 'Reason (the current work is saved as a version first)', required: true, multiline: true }])
    if (r) await mutate(() => api.post(`/api/versions/${v.number}/restore`, r), `Version ${v.number} is the working copy again`)
  }

  const bridge = useMemo(() => {
    const t = cmp.data?.totals
    if (!t) return null
    const get = (f: string) => t.find((x) => x.field === f)
    const parts: [string, string][] = [['load_and_haul_cost', 'Load and Haul'], ['drill_and_blast_cost', 'Drill and Blast'], ['manning_cost', 'Manning'], ['indirect_cost', 'Indirects'], ['establishment_cost', 'Establishment'], ['equipment_mobilisation_cost', 'Equipment Mobilisation'], ['equipment_fixed_cost', 'Equipment Fixed'], ['support_equipment_cost', 'Support Equipment'], ['misc_cost', 'Miscellaneous Work'], ['markup_value', 'Markup']]
    const start = get('sell_value')?.before ?? 0
    const end = get('sell_value')?.after ?? 0
    let run = start
    const base: number[] = [0]
    const up: (number | string)[] = ['-']
    const down: (number | string)[] = ['-']
    const tot: (number | string)[] = [start]
    for (const [f] of parts) {
      const d = get(f)?.difference ?? 0
      base.push(d >= 0 ? run : run + d)
      up.push(d >= 0 ? d : '-')
      down.push(d < 0 ? -d : '-')
      tot.push('-')
      run += d
    }
    base.push(0); up.push('-'); down.push('-'); tot.push(end)
    return {
      legend: { top: 0, right: 0, data: ['Increase', 'Decrease'] },
      tooltip: { trigger: 'axis', valueFormatter: (v: number) => (typeof v === 'number' ? money(v, cur) : '') },
      grid: { left: 70, right: 10, top: 30, bottom: 40 },
      xAxis: { type: 'category', data: ['Before', ...parts.map((p) => p[1]), 'After'], axisLabel: { interval: 0, fontSize: 10.5 } },
      yAxis: { type: 'value', min: Math.floor((Math.min(start, end, ...base.slice(1, -1)) * 0.97) / 1e6) * 1e6, axisLabel: { formatter: (v: number) => num(v / 1e6, 1) + ' m' } },
      series: [
        { type: 'bar', stack: 'b', data: base, itemStyle: { color: 'transparent' }, tooltip: { show: false } },
        { name: 'Sell value', type: 'bar', stack: 'b', data: tot, itemStyle: { color: '#2563eb' } },
        { name: 'Increase', type: 'bar', stack: 'b', data: up, itemStyle: { color: '#d92d20' } },
        { name: 'Decrease', type: 'bar', stack: 'b', data: down, itemStyle: { color: '#12b76a' } },
      ],
    }
  }, [cmp.data, cur])

  const name = (x: string) => (x === 'working' ? 'Working copy' : `Version ${x}`)
  return (
    <div className="page">
      <div className="stack">
        <Card title="Versions" hint="each version freezes inputs, overrides, results and checks, with a content fingerprint" pad={false}
          actions={!ro && <button className="btn small primary" onClick={save}><Save size={14} />Save version</button>}>
          <table className="t">
            <thead><tr><th>No.</th><th>Label</th><th>Status</th><th>Saved</th><th>By</th><th>Fingerprint</th><th>Note</th><th /></tr></thead>
            <tbody>
              {versions.slice().reverse().map((v) => (
                <tr key={v.number}>
                  <td>{v.number}</td><td><b>{v.label}</b></td><td><Status status={v.status} /></td>
                  <td className="nowrap">{when(v.created_at)}</td><td>{v.author}</td>
                  <td className="mono small" title={v.content_hash}>{v.content_hash.slice(0, 12)}</td>
                  <td className="small">{v.note}{v.issued_at && <div className="muted">Issued {when(v.issued_at)} by {v.issued_by}</div>}</td>
                  <td className="nowrap">
                    {!ro && v.status === 'Draft' && <button className="btn small" onClick={() => status(v, 'In Review')}><Send size={13} />Submit for review</button>}
                    {!ro && v.status === 'In Review' && <button className="btn small" onClick={() => status(v, 'Issued')}><CheckCircle2 size={13} />Issue</button>}
                    {!ro && v.status === 'In Review' && <button className="btn small" onClick={() => status(v, 'Draft')}>Back to draft</button>}
                    {!ro && <button className="btn small" onClick={() => restore(v)} title="Make this version the working copy"><RotateCcw size={13} /></button>}
                    <button className="btn small" onClick={() => { setA(String(v.number)); setB('working') }} title="Compare with the working copy"><GitCompare size={13} /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {versions.length === 0 && <div className="empty">No versions yet. Save one to freeze the estimate and compare later changes against it.</div>}
        </Card>

        {versions.length > 0 && (
          <Card title="Compare" actions={
            <div className="row">
              <select className="input" value={left} onChange={(e) => setA(e.target.value)}>
                {versions.map((v) => <option key={v.number} value={v.number}>{name(String(v.number))}: {v.label}</option>)}
              </select>
              <span className="muted">with</span>
              <select className="input" value={b} onChange={(e) => setB(e.target.value)}>
                <option value="working">Working copy</option>
                {versions.map((v) => <option key={v.number} value={v.number}>{name(String(v.number))}: {v.label}</option>)}
              </select>
            </div>}>
            {cmp.error && <div className="error-box">{cmp.error}</div>}
            {cmp.data && (
              <div className="stack">
                <div className="halves">
                  <div>
                    <table className="t">
                      <thead><tr><th>Measure</th><th className="num">{name(left)}</th><th className="num">{name(b)}</th><th className="num">Difference</th><th className="num">%</th></tr></thead>
                      <tbody>
                        {cmp.data.totals.map((r) => (
                          <tr key={r.field}>
                            <td>{r.label}</td><td className="num">{smart(r.before)}</td><td className="num">{smart(r.after)}</td>
                            <td className={'num ' + ((r.difference ?? 0) > 0 ? 'up' : (r.difference ?? 0) < 0 ? 'down' : '')}>{smart(r.difference)}</td>
                            <td className="num">{pct(r.difference_percent)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div>{bridge && <Chart option={bridge} className="chart" />}<div className="small muted">Sell value bridge: what moved the price between the two.</div></div>
                </div>
                <Waterfall a={left} b={b} names={name} />
                <h3 style={{ margin: '6px 0 0', fontSize: 14 }}>Rates</h3>
                <table className="t">
                  <thead><tr><th>Item</th><th>Description</th><th>Unit</th><th className="num">Sell Rate before</th><th className="num">after</th><th className="num">%</th><th className="num">Amount difference</th></tr></thead>
                  <tbody>
                    {cmp.data.rates.map((r) => (
                      <tr key={r.code}><td className="mono">{r.code}</td><td>{r.description}</td><td>{r.unit}</td>
                        <td className="num">{num(r.sell_rate.before, 2)}</td><td className="num">{num(r.sell_rate.after, 2)}</td><td className="num">{pct(r.sell_rate.difference_percent)}</td>
                        <td className="num">{money(r.amount.difference, cur)}</td></tr>
                    ))}
                  </tbody>
                </table>
                <h3 style={{ margin: '6px 0 0', fontSize: 14 }}>{cmp.data.input_changes} input {cmp.data.input_changes === 1 ? 'change' : 'changes'}</h3>
                {cmp.data.inputs.length > 0 && (
                  <table className="t">
                    <thead><tr><th>Change</th><th>Table</th><th>Key</th><th>Field</th><th>Before</th><th>After</th></tr></thead>
                    <tbody>
                      {cmp.data.inputs.slice(0, 500).map((c, i) => (
                        <tr key={i} className="click" onClick={() => c.change !== 'Removed' && c.entity !== 'ScheduleOfRates' && go('grid', { entity: c.entity, key: c.key, field: c.field })}>
                          <td><span className={'badge ' + (c.change === 'Added' ? 'ok' : c.change === 'Removed' ? 'bad' : c.change.startsWith('Override') ? 'amber' : 'info')}>{c.change}</span></td>
                          <td>{c.entity}</td><td className="mono">{c.key}</td><td>{c.field ?? ''}</td>
                          <td className="mono small">{fmt(c.before)}</td><td className="mono small">{fmt(c.after)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            )}
          </Card>
        )}
        <Card title="Overrides: typed against calculated" hint="what each override changes, so a reviewer sees which ones matter">
          <OverrideImpact />
        </Card>
      </div>
      {prompt.node}
    </div>
  )
}

const fmt = (v: unknown) => (v === undefined || v === null ? '' : typeof v === 'number' ? smart(v) : String(v))
