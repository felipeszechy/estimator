// A chart of what the engineer is looking at in the Model View, opened with a right-click: a row by period, the
// selected items split by a level, one fleet against another, or a physical across the items. One chart at a time,
// docked under the grid, so the table stays in view.
import { BarChart3, LineChart, Sigma, X } from 'lucide-react'
import { useMemo } from 'react'
import { Chart, palette } from './Chart'
import { num, smart } from '../format'
import { useKept } from '../state'

export interface ChartSpec {
  title: string
  unit: string
  axis: 'period' | 'items'
  labels: string[]
  series: { name: string; values: (number | null)[] }[]
  // Whether the values add up (volumes, hours, cost); a rate or a time is drawn without the stack or the cumulative line.
  adds: boolean
}

const MAX_SERIES = 12

export function QuickChart({ spec, onClose, splits, split, setSplit }: {
  spec: ChartSpec
  onClose: () => void
  splits?: { name: string; label: string }[]
  split?: string
  setSplit?: (s: string) => void
}) {
  const [kind, setKind] = useKept<'bar' | 'line'>('qc.kind', 'bar')
  const [cumulative, setCumulative] = useKept('qc.cumulative', false)
  const cum = cumulative && spec.adds && spec.axis === 'period'
  const option = useMemo(() => {
    // The largest series first; past a dozen the rest are drawn together as Other.
    const totals = spec.series.map((s) => s.values.reduce<number>((a, v) => a + Math.abs(v ?? 0), 0))
    let series = spec.series.map((s, i) => ({ ...s, t: totals[i] }))
    if (series.length > MAX_SERIES && spec.adds) {
      const sorted = [...series].sort((a, b) => b.t - a.t)
      const keep = sorted.slice(0, MAX_SERIES - 1)
      const rest = sorted.slice(MAX_SERIES - 1)
      series = [...series.filter((s) => keep.includes(s)),
        { name: `Other (${rest.length})`, values: spec.labels.map((_, j) => rest.reduce<number>((a, s) => a + (s.values[j] ?? 0), 0)), t: 0 }]
    }
    const run = (vs: (number | null)[]) => { let a = 0; return vs.map((v) => (a += v ?? 0)) }
    const stacked = spec.adds && series.length > 1
    const fmt = (v: number) => (Math.abs(v) >= 100 ? num(v, 0) : smart(v))
    return {
      grid: { left: 64, right: 16, top: series.length > 1 ? 34 : 12, bottom: spec.axis === 'items' && spec.labels.length > 12 ? 70 : 28 },
      legend: series.length > 1 ? { type: 'scroll', top: 0, itemWidth: 12, itemHeight: 8, textStyle: { fontSize: 11 } } : undefined,
      tooltip: { trigger: 'axis', axisPointer: { type: kind === 'bar' ? 'shadow' : 'line' }, valueFormatter: (v: number) => (v === null || v === undefined ? '–' : `${fmt(v)} ${spec.unit}`) },
      xAxis: { type: 'category', data: spec.labels, axisLabel: { fontSize: 10.5, rotate: spec.axis === 'items' && spec.labels.length > 12 ? 45 : 0 } },
      yAxis: { type: 'value', name: spec.unit, nameTextStyle: { fontSize: 10.5, align: 'right' }, axisLabel: { fontSize: 10.5, formatter: (v: number) => fmt(v) }, splitLine: { lineStyle: { color: '#eef1f5' } } },
      series: series.map((s, i) => ({
        name: s.name,
        type: cum ? 'line' : kind,
        stack: stacked ? 'all' : undefined,
        areaStyle: stacked && (cum || kind === 'line') ? { opacity: 0.25 } : undefined,
        symbol: 'none',
        smooth: false,
        barMaxWidth: 28,
        itemStyle: { color: palette[i % palette.length] },
        emphasis: { focus: 'series' },
        label: { show: spec.axis === 'items' && series.length === 1 && spec.labels.length <= 24 && kind === 'bar', position: 'top', fontSize: 10, formatter: (p: { value: number }) => (p.value === null || p.value === undefined ? '' : fmt(p.value)) },
        data: cum ? run(s.values) : s.values,
      })),
    }
  }, [spec, kind, cum])
  const total = spec.series.reduce<number>((a, s) => a + s.values.reduce<number>((b, v) => b + (v ?? 0), 0), 0)
  return (
    <div className="qchart">
      <div className="qchart-bar">
        <b>{spec.title}</b>
        <span className="faint">{spec.unit}{spec.adds ? ` · total ${Math.abs(total) >= 100 ? num(total, 0) : smart(total)}` : ''}</span>
        <span className="grow" />
        {splits && setSplit && (
          <label title="Split the chart by a level: one colour for each pit, bench, fleet...">Split by
            <select className="input" value={split ?? ''} onChange={(e) => setSplit(e.target.value)}>
              <option value="">{spec.axis === 'items' ? 'Each item' : 'Nothing (one total)'}</option>
              {splits.map((s) => <option key={s.name} value={s.name}>{s.label}</option>)}
            </select>
          </label>
        )}
        <span className="seg">
          <button className={kind === 'bar' && !cum ? 'active' : ''} title="Bars" onClick={() => { setKind('bar'); setCumulative(false) }}><BarChart3 size={13} /></button>
          <button className={kind === 'line' && !cum ? 'active' : ''} title="Lines" onClick={() => { setKind('line'); setCumulative(false) }}><LineChart size={13} /></button>
          {spec.adds && spec.axis === 'period' && <button className={cum ? 'active' : ''} title="Cumulative, as a tracking curve" onClick={() => setCumulative(!cumulative)}><Sigma size={13} />Cumulative</button>}
        </span>
        <button className="btn small icon" title="Close the chart (Esc)" onClick={onClose}><X size={13} /></button>
      </div>
      <Chart option={option} className="qchart-body" />
    </div>
  )
}
