import { Boxes, Coins, FileSpreadsheet, Gauge, Percent, Printer, TrendingUp } from 'lucide-react'
import { useMemo, useState } from 'react'
import { api } from '../api'
import type { CheckResult, Elements } from '../api'
import { Chart } from '../components/Chart'
import { SetupSteps } from '../components/SetupSteps'
import { Card, Kpi, SeverityIcon } from '../components/ui'
import { money, num } from '../format'
import { useApp, useData, useKept } from '../state'

export interface Periods {
  keys: string[]
  labels: string[]
  phases: string[]
  granularity: string[]
  numbers: number[]
  series: Record<string, (number | null)[]>
}

const COSTS: [string, string][] = [
  ['load_and_haul_cost', 'Load and Haul'],
  ['drill_and_blast_cost', 'Drill and Blast'],
  ['manning_cost', 'Manning'],
  ['indirect_cost', 'Indirects'],
  ['establishment_cost', 'Mobilisation and Establishment'],
  ['equipment_mobilisation_cost', 'Equipment Mobilisation'],
  ['equipment_fixed_cost', 'Equipment Fixed'],
  ['support_equipment_cost', 'Support Equipment'],
  ['misc_cost', 'Miscellaneous Work'],
]

export function Overview() {
  const { summary, session, go } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const per = useData<Periods>('/api/periods')
  const checks = useData<{ can_issue: boolean; checks: CheckResult[] }>('/api/checks?verify=false')
  const t = summary?.totals ?? {}

  const periodChart = useMemo(() => {
    const p = per.data
    if (!p) return null
    return {
      tooltip: { trigger: 'axis', valueFormatter: (v: number) => money(v, cur) },
      legend: { bottom: 0, type: 'scroll' },
      grid: { left: 70, right: 70, top: 34, bottom: 96 },
      xAxis: { type: 'category', data: p.labels, axisLabel: { rotate: 45, fontSize: 11 } },
      yAxis: [
        { type: 'value', name: cur, axisLabel: { formatter: (v: number) => num(v / 1e6, 1) + ' m' } },
        { type: 'value', name: 'bcm', splitLine: { show: false }, axisLabel: { formatter: (v: number) => num(v / 1e3, 0) + ' k' } },
      ],
      series: [
        ...COSTS.map(([k, label]) => ({ name: label, type: 'bar', stack: 'cost', data: p.series[k], emphasis: { focus: 'series' } })),
        { name: 'Volume', type: 'line', yAxisIndex: 1, data: p.series.volume, smooth: true, symbol: 'none', lineStyle: { width: 2, type: 'dashed' }, tooltip: { valueFormatter: (v: number) => num(v) + ' bcm' } },
      ],
    }
  }, [per.data, cur])

  const donut = useMemo(() => {
    const total = COSTS.reduce((a, [k]) => a + (t[k] ?? 0), 0) || 1
    const share = Object.fromEntries(COSTS.map(([k, label]) => [label, ((t[k] ?? 0) / total) * 100]))
    return {
    tooltip: { trigger: 'item', valueFormatter: (v: number) => money(v, cur) },
    legend: { bottom: 0, orient: 'vertical', left: 'center', itemGap: 4, itemHeight: 10, textStyle: { fontSize: 11.5 }, formatter: (n: string) => `${n}   ${num(share[n], 1)}%` },
    series: [{
      type: 'pie', radius: ['32%', '52%'], center: ['50%', '28%'], itemStyle: { borderColor: '#fff', borderWidth: 2 },
      label: { show: false },
      data: COSTS.map(([k, label]) => ({ name: label, value: t[k] ?? 0 })),
    }],
  }
  }, [t, cur])

  const [busy, setBusy] = useState(false)
  const pack = async () => {
    setBusy(true)
    try { await api.download('/api/export/package.xlsx', 'Estimate package.xlsx') } finally { setBusy(false) }
  }

  return (
    <div className="page">
      <div className="stack">
        <div className="out-bar no-print">
          <button className="btn small" disabled={busy} onClick={pack} title="One workbook: overview, Schedule of Rates, results by period, fleets by period, cost by level, overrides, checks and every schedule">
            <FileSpreadsheet size={13} /> {busy ? 'Building…' : 'Output package (Excel)'}</button>
          <button className="btn small" onClick={() => window.print()} title="Print this page or save it as PDF"><Printer size={13} /> Print / PDF</button>
        </div>
        <SetupSteps />
        <div className="grid-cards">
          <Kpi icon={<Coins size={14} />} label="Total Cost" value={money(t.total_cost, cur, true)} note={money(t.total_cost, cur)} />
          <Kpi icon={<TrendingUp size={14} />} label="Sell Value" value={money(t.sell_value, cur, true)} note={money(t.sell_value, cur)} />
          <Kpi icon={<Percent size={14} />} label="Overheads, Contingency and Margin" value={money(t.markup_value, cur, true)} note={t.sell_value ? `${num(((t.markup_value ?? 0) / t.sell_value) * 100, 1)}% of sell value` : ''} />
          <Kpi icon={<Boxes size={14} />} label="Scheduled Volume" value={`${num((t.volume ?? 0) / 1e6, 2)} Mbcm`} note={`${num((t.wet_mass ?? 0) / 1e6, 2)} M wet tonnes`} />
          <Kpi icon={<Gauge size={14} />} label="Cost per bcm" value={`${cur} ${num(t.cost_per_bcm, 2)}`} note={`Sell ${cur} ${num(t.sell_per_bcm, 2)} per bcm`} />
        </div>
        <div className="two">
          <Card title="Cost by period" hint={`stacked by cost type, with scheduled volume${per.data ? ` · ${per.data.phases.filter((x) => x === 'Pre-project').length} pre-project periods` : ''}`}>
            {periodChart ? <Chart option={periodChart} className="chart tall" /> : <div className="empty">Loading…</div>}
          </Card>
          <Card title="Where the cost goes">
            {t.total_cost ? <Chart option={donut} className="chart tall" /> : <div className="empty">No cost yet: the split appears once the estimate has costs.</div>}
          </Card>
        </div>
        {per.data && <Tracking p={per.data} cur={cur} />}
        <Indicators t={t} cur={cur} />
        {summary?.elements && <ElementMatrix e={summary.elements} cur={cur} />}
        <div className="halves">
          <Card title="Checks before issue" pad={false} actions={<button className="btn small" onClick={() => go('checks')}>Open checks</button>}>
            {(checks.data?.checks ?? []).filter((c) => !c.passed || c.severity === 'Blocking').slice(0, 8).map((c) => (
              <div className="check" key={c.code}>
                <span className="ic"><SeverityIcon severity={c.severity} passed={c.passed} /></span>
                <div><div className="t1">{c.title}</div>{c.detail && <div className="d">{c.detail}</div>}</div>
              </div>
            ))}
          </Card>
          <Card title="Schedule of Rates" pad={false} actions={<button className="btn small" onClick={() => go('rates')}>Open Rate Builder</button>}>
            <table className="t">
              <thead><tr><th>Item</th><th>Description</th><th>Unit</th><th className="num">Sell Rate</th><th className="num">Amount</th></tr></thead>
              <tbody>
                {Object.entries(summary?.rates ?? {}).map(([code, r]) => (
                  <tr key={code}><td className="mono">{code}</td><td>{r.description}</td><td>{r.unit}</td><td className="num">{num(r.sell_rate, 2)}</td><td className="num">{money(r.amount, cur)}</td></tr>
                ))}
              </tbody>
            </table>
          </Card>
        </div>
      </div>
    </div>
  )
}

type Scale = 'total' | 'wmt' | 'bcm' | 'share'
// Cost by element and area of work, closing on sell per wet tonne: the spreadsheet Summary's matrix.
function ElementMatrix({ e, cur }: { e: Elements; cur: string }) {
  const [scale, setScale] = useKept<Scale>('summary.elscale', 'wmt')
  const body = e.rows.filter((r) => ['equipment', 'direct', 'project'].includes(r.kind) && Math.abs(r.total) > 0.005)
  const tail = e.rows.filter((r) => !['equipment', 'direct', 'project'].includes(r.kind))
  const sell = tail.find((r) => r.kind === 'total')?.total ?? 0
  const div = scale === 'wmt' ? e.wet_mass : scale === 'bcm' ? e.volume : scale === 'share' ? sell / 100 : 1
  const f = (v: number) => (!div ? '–' : scale === 'total' ? money(v, cur) : num(v / div, scale === 'share' ? 1 : 3))
  const col = (a: string) => body.reduce((s, r) => s + (r.cells[a] ?? 0), 0)
  const unit = scale === 'wmt' ? `${cur}/wmt` : scale === 'bcm' ? `${cur}/bcm` : scale === 'share' ? '% of sell value' : cur
  const n = e.areas.length
  const sep = (k: string, i: number) => i > 0 && body[i - 1].kind !== k
  return (
    <Card title="Cost by element and area" pad={false} hint={`${unit} · closes on the sell value · depreciation, not in cost: ${money(e.depreciation, cur)}`}
      actions={<div className="seg">{(['wmt', 'bcm', 'total', 'share'] as Scale[]).map((s) => (
        <button key={s} className={scale === s ? 'active' : ''} onClick={() => setScale(s)}>
          {s === 'wmt' ? '/wmt' : s === 'bcm' ? '/bcm' : s === 'total' ? cur : '%'}</button>))}</div>}>
      <table className="t elm">
        <thead><tr><th>Element</th>{e.areas.map((a) => <th key={a.id} className="num">{a.label}</th>)}<th className="num">Total</th></tr></thead>
        <tbody>
          {body.map((r, i) => (
            <tr key={r.element} className={sep(r.kind, i) ? 'brk' : ''}><td>{r.label}</td>
              {e.areas.map((a) => <td key={a.id} className="num">{r.cells[a.id] ? f(r.cells[a.id]) : ''}</td>)}<td className="num">{f(r.total)}</td></tr>
          ))}
          {tail.map((r) => (
            <tr key={r.element} className={r.kind === 'markup' ? '' : 'total'}><td>{r.label}</td>
              {r.kind === 'subtotal' ? e.areas.map((a) => <td key={a.id} className="num">{f(col(a.id))}</td>) : <td colSpan={n} />}
              <td className="num">{f(r.total)}</td></tr>
          ))}
        </tbody>
      </table>
    </Card>
  )
}

// The spreadsheet Summary's indicators, in one dense block: material, consumption, people, equipment and price split.
function Indicators({ t, cur }: { t: Record<string, number | null>; cur: string }) {
  const v = (k: string) => t[k] ?? null
  const pct = (a: number | null, b: number | null) => (a != null && b ? `${num((a / b) * 100, 1)}%` : '–')
  const groups: [string, [string, string, string?][]][] = [
    ['Material', [
      ['Ore', `${num((v('ore_volume') ?? 0) / 1e3, 0)} kbcm`, `${num((v('ore_mass') ?? 0) / 1e3, 0)} kwmt`],
      ['Waste', `${num((v('waste_volume') ?? 0) / 1e3, 0)} kbcm`, `${num((v('waste_mass') ?? 0) / 1e3, 0)} kwmt`],
      ['Strip ratio', num(v('strip_ratio'), 2), 'waste / ore, bcm'],
      ['Run of mine ore', `${num((v('rom_ore_volume') ?? 0) / 1e3, 0)} kbcm`, `${num((v('rom_ore_mass') ?? 0) / 1e3, 0)} kwmt · strip ${num(v('rom_strip_ratio'), 2)}`],
      ['Dry mass', `${num((v('dry_mass') ?? 0) / 1e3, 0)} kdmt`, `${num((v('wet_mass') ?? 0) / 1e3, 0)} kwmt wet`],
      ['Oxide', pct(v('oxide_volume'), v('volume')), `${num((v('oxide_volume') ?? 0) / 1e3, 0)} kbcm`],
      ['Transitional', pct(v('transitional_volume'), v('volume')), `${num((v('transitional_volume') ?? 0) / 1e3, 0)} kbcm`],
      ['Fresh', pct(v('fresh_volume'), v('volume')), `${num((v('fresh_volume') ?? 0) / 1e3, 0)} kbcm`],
    ]],
    ['Consumption', [
      ['Diesel', `${num((v('fuel_litres') ?? 0) / 1e6, 2)} ML`, `${num(v('diesel_mass'), 0)} t`],
      ['Diesel per unit', `${num(v('diesel_per_bcm'), 3)} L/bcm`, `${num(v('diesel_per_wmt'), 3)} L/wmt`],
      ['Water', `${num((v('water') ?? 0) / 1e3, 1)} ML`, `${num(v('water_per_bcm'), 1)} L/bcm`],
      ['Explosive', `${num((v('explosive_mass') ?? 0) / 1e3, 0)} t`, `${num(v('drill_holes'), 0)} holes`],
    ]],
    ['People and equipment', [
      ['Headcount', `${num(v('average_headcount'), 1)} average`, `${num(v('peak_headcount'), 0)} peak`],
      ['Equipment on site', `${num(v('average_equipment_units'), 1)} average`, `${num(v('peak_equipment_units'), 0)} peak`],
      ['Operating months', num(v('operating_months'), 1)],
    ]],
    ['Price', [
      ['Cost', `${cur} ${num(v('cost_per_wmt'), 3)}/wmt`, `${cur} ${num(v('cost_per_bcm'), 3)}/bcm`],
      ['Sell', `${cur} ${num(v('sell_per_wmt'), 3)}/wmt`, `${cur} ${num(v('sell_per_bcm'), 3)}/bcm`],
      ['Variable', money(v('variable_sell'), cur, true), pct(v('variable_sell'), v('sell_value'))],
      ['Fixed', money(v('fixed_sell'), cur, true), pct(v('fixed_sell'), v('sell_value'))],
      ['Establishment', money(v('establishment_sell'), cur, true), pct(v('establishment_sell'), v('sell_value'))],
      ['Margin NPV', money(v('net_present_value'), cur, true), 'at the WACC'],
      ['Establishment financing', money(v('establishment_financing'), cur, true), 'for information'],
    ]],
  ]
  return (
    <Card title="Indicators" pad={false}>
      <div className="ind">
        {groups.map(([g, rows]) => (
          <table className="t" key={g}>
            <thead><tr><th colSpan={3}>{g}</th></tr></thead>
            <tbody>{rows.map(([l, a, b]) => <tr key={l}><td>{l}</td><td className="num">{a}</td><td className="num muted">{b ?? ''}</td></tr>)}</tbody>
          </table>
        ))}
      </div>
    </Card>
  )
}

// Tracking: how the estimate runs month by month: cost per bcm, cumulative cost against sell, fleet and strip ratio.
function Tracking({ p, cur }: { p: Periods; cur: string }) {
  const [view, setView] = useState<'rate' | 'curve' | 'fleet'>('rate')
  const option = useMemo(() => {
    const s = p.series
    const n = p.labels.length
    const at = (k: string, i: number) => s[k]?.[i] ?? 0
    const base = { tooltip: { trigger: 'axis' }, legend: { bottom: 0, type: 'scroll' }, grid: { left: 64, right: 64, top: 28, bottom: 86 },
      xAxis: { type: 'category', data: p.labels, axisLabel: { rotate: 45, fontSize: 11 } } }
    if (view === 'rate') {
      const rate = Array.from({ length: n }, (_, i) => (at('volume', i) > 0 ? at('total_cost', i) / at('volume', i) : null))
      const sell = Array.from({ length: n }, (_, i) => (at('volume', i) > 0 ? at('sell_value', i) / at('volume', i) : null))
      return { ...base, tooltip: { trigger: 'axis', valueFormatter: (v: number) => (v == null ? '' : num(v, 2)) },
        yAxis: [{ type: 'value', name: `${cur}/bcm` }, { type: 'value', name: 'strip', splitLine: { show: false } }],
        series: [
          { name: 'Cost per bcm', type: 'line', data: rate, symbol: 'none', connectNulls: false },
          { name: 'Sell per bcm', type: 'line', data: sell, symbol: 'none', lineStyle: { type: 'dashed' } },
          { name: 'Strip ratio', type: 'bar', yAxisIndex: 1, data: s.strip_ratio, itemStyle: { opacity: 0.35 } },
        ] }
    }
    if (view === 'curve') {
      let c = 0, v = 0, q = 0
      const cost = p.labels.map((_, i) => (c += at('total_cost', i)))
      const sell = p.labels.map((_, i) => (v += at('sell_value', i)))
      const vol = p.labels.map((_, i) => (q += at('volume', i)))
      return { ...base, tooltip: { trigger: 'axis', valueFormatter: (v: number) => (v == null ? '' : num(v, 0)) },
        yAxis: [{ type: 'value', name: cur, axisLabel: { formatter: (x: number) => (Math.abs(x) >= 1e10 ? num(x / 1e9, 0) + ' bn' : num(x / 1e6, 0) + ' m') } }, { type: 'value', name: 'bcm', splitLine: { show: false }, axisLabel: { formatter: (x: number) => num(x / 1e6, 1) + ' M' } }],
        series: [
          { name: 'Cumulative cost', type: 'line', data: cost, symbol: 'none', areaStyle: { opacity: 0.08 } },
          { name: 'Cumulative sell', type: 'line', data: sell, symbol: 'none' },
          { name: 'Cumulative volume', type: 'line', yAxisIndex: 1, data: vol, symbol: 'none', lineStyle: { type: 'dashed' } },
        ] }
    }
    return { ...base, tooltip: { trigger: 'axis', valueFormatter: (v: number) => (v == null ? '' : num(v, 1)) },
      yAxis: [{ type: 'value', name: 'units' }, { type: 'value', name: 'people', splitLine: { show: false } }],
      series: [
        { name: 'Average trucks', type: 'line', step: 'middle', data: s.average_trucks, symbol: 'none' },
        { name: 'Average loaders', type: 'line', step: 'middle', data: s.average_loaders, symbol: 'none' },
        { name: 'Equipment units', type: 'bar', data: s.equipment_units, itemStyle: { opacity: 0.3 } },
        { name: 'Labour hours ÷ 1,000', type: 'line', yAxisIndex: 1, data: (s.labour_hours ?? []).map((x) => (x == null ? null : x / 1000)), symbol: 'none', lineStyle: { type: 'dotted' } },
      ] }
  }, [p, cur, view])
  return (
    <Card title="Tracking by period" hint="watch the rate, the S-curve and the fleet over the life of the job"
      actions={<div className="seg no-print">{([['rate', 'Rate'], ['curve', 'S-curve'], ['fleet', 'Fleet and people']] as const).map(([k, l]) => (
        <button key={k} className={view === k ? 'active' : ''} onClick={() => setView(k)}>{l}</button>))}</div>}>
      <Chart option={option} className="chart tall" />
    </Card>
  )
}
