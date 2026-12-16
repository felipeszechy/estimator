import { useState } from 'react'
import { Card } from './ui'
import { num } from '../format'
import { useApp, useData, useKept } from '../state'

interface Cell { load_and_haul_rate: number | null; fleet_productivity: number | null; trucks_assigned: number | null; truck_cycle_time: number | null }
interface Row { key: string; fleet: string; pit: string; bench: string; material: string; volume: number | null; by: Record<string, Cell> }
interface Data { fleets: string[]; blocks: Row[]; periods: { keys: string[]; labels: string[] }; by_period: Record<string, Record<string, (number | null)[]>> }

type Measure = keyof Cell
const MEASURES: [Measure, string, number][] = [['load_and_haul_rate', 'Cost per bcm', 2], ['fleet_productivity', 'Fleet bcm/h', 0], ['trucks_assigned', 'Trucks', 1], ['truck_cycle_time', 'Cycle min', 1]]

// Each block in every fleet: the spreadsheet's production per fleet, so the estimator can see which fleet suits
// each block, and each fleet by period once a period is given to another fleet.
export function FleetCompare() {
  const { go, session } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const { data } = useData<Data>('/api/fleets/compare')
  const [measure, setMeasure] = useKept<Measure>('fleets.measure', 'load_and_haul_rate')
  const [find, setFind] = useState('')
  const [onlyBetter, setOnlyBetter] = useKept('fleets.onlyBetter', false)
  if (!data) return null
  const d = MEASURES.find((x) => x[0] === measure)?.[2] ?? 2
  const lowIsBetter = measure === 'load_and_haul_rate' || measure === 'truck_cycle_time' || measure === 'trucks_assigned'
  const best = (r: Row) => {
    const vals = data.fleets.map((f) => r.by[f]?.[measure]).filter((v): v is number => v != null)
    if (!vals.length) return null
    return lowIsBetter ? Math.min(...vals) : Math.max(...vals)
  }
  const rows = data.blocks.filter((r) => (!find || `${r.key} ${r.pit} ${r.bench} ${r.material}`.toLowerCase().includes(find.toLowerCase()))
    && (!onlyBetter || (best(r) !== null && r.by[r.fleet]?.[measure] !== best(r))))
  const live = data.periods.keys.map((_, j) => data.fleets.some((f) => (data.by_period[f].volume[j] ?? 0) > 0))
  return (
    <>
      <Card title="Each block in every fleet" pad={false}
        hint={`${measure === 'load_and_haul_rate' ? cur + '/bcm' : MEASURES.find((x) => x[0] === measure)?.[1]} · its own fleet framed, the best in bold · a period can go to another fleet in Block Quantity`}
        actions={<>
          <input className="input" style={{ width: 160 }} placeholder="Find a block" value={find} onChange={(e) => setFind(e.target.value)} />
          <label className="small nowrap"><input type="checkbox" checked={onlyBetter} onChange={(e) => setOnlyBetter(e.target.checked)} /> Only where another fleet is better</label>
          <div className="seg">{MEASURES.map(([k, l]) => <button key={k} className={measure === k ? 'active' : ''} onClick={() => setMeasure(k)}>{l}</button>)}</div>
        </>}>
        <div style={{ maxHeight: 360, overflow: 'auto' }}>
          <table className="t">
            <thead><tr><th>Block</th><th>Pit</th><th>Bench</th><th>Material</th><th className="num">Volume</th>{data.fleets.map((f) => <th key={f} className="num">{f}</th>)}</tr></thead>
            <tbody>
              {rows.map((r) => {
                const b = best(r)
                return (
                  <tr key={r.key} className="click" onDoubleClick={() => go('grid', { entity: 'Block', key: r.key })}>
                    <td className="mono">{r.key}</td><td>{r.pit}</td><td>{r.bench}</td><td>{r.material}</td><td className="num">{num(r.volume, 0)}</td>
                    {data.fleets.map((f) => {
                      const v = r.by[f]?.[measure] ?? null
                      return <td key={f} className={'num' + (f === r.fleet ? ' home' : '')} style={{ fontWeight: v !== null && v === b ? 650 : undefined }}>{v === null ? '–' : num(v, d)}</td>
                    })}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title="Fleets by period" pad={false} hint="volume (thousand bcm), average loaders and trucks operating">
        <div style={{ overflow: 'auto' }}>
          <table className="t">
            <thead><tr><th>Fleet</th><th /> {data.periods.keys.map((k, j) => live[j] && <th key={k} className="num nowrap">{data.periods.labels[j]}</th>)}</tr></thead>
            <tbody>
              {data.fleets.map((f) => (['volume', 'average_loaders', 'average_trucks'] as const).map((mname, i) => (
                <tr key={f + mname} className={i === 0 ? 'brk' : ''}>
                  <td className="mono">{i === 0 ? f : ''}</td><td className="small muted nowrap">{mname === 'volume' ? 'kbcm' : mname === 'average_loaders' ? 'loaders' : 'trucks'}</td>
                  {data.by_period[f][mname].map((v, j) => live[j] && <td key={j} className="num">{v ? num(mname === 'volume' ? v / 1e3 : v, mname === 'volume' ? 0 : 1) : ''}</td>)}
                </tr>
              )))}
            </tbody>
          </table>
        </div>
      </Card>
    </>
  )
}
