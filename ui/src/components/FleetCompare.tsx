import { useState } from 'react'
import { Card } from './ui'
import { num } from '../format'
import { useApp, useData, useKept } from '../state'
import { useMvData } from './mvdata'
import type { Row } from './mvdata'

type Measure = 'load_and_haul_rate' | 'fleet_productivity' | 'trucks_assigned' | 'truck_cycle_time'
interface Data { fleets: string[]; periods: { keys: string[]; labels: string[] }; by_period: Record<string, Record<string, (number | null)[]>> }

const MEASURES: [Measure, string, number][] = [['load_and_haul_rate', 'Cost per bcm', 2], ['fleet_productivity', 'Fleet bcm/h', 0], ['trucks_assigned', 'Trucks', 1], ['truck_cycle_time', 'Cycle min', 1]]

// Each block in every fleet: the spreadsheet's production per fleet, so the estimator can see which fleet suits
// each block, and each fleet by period once a period is given to another fleet.
export function FleetCompare() {
  const { go, session } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const { data } = useData<Data>('/api/fleets/compare?blocks=0')
  // Each block in every fleet, as columns of numbers: quick at any size of model.
  const { data: bl } = useMvData('/api/mv-data?measure=volume&fields=volume,load_and_haul_rate,fleet_productivity,trucks_assigned,truck_cycle_time&time=volume&fleets=1')
  const [measure, setMeasure] = useKept<Measure>('fleets.measure', 'load_and_haul_rate')
  const [find, setFind] = useState('')
  const [onlyBetter, setOnlyBetter] = useKept('fleets.onlyBetter', false)
  // Only the blocks in the window are drawn: tens of thousands of blocks scroll as quickly as a hundred.
  const [top, setTop] = useState(0)
  if (!data) return null
  // The fleets by period show at once; the block by block comparison when its columns arrive.
  const at = (r: Row, f: string, m: Measure) => { const v = bl?.fleetCol(m, f)?.[r.i]; return v === undefined || Number.isNaN(v) ? null : v }
  const vol = bl?.col('volume')
  const d = MEASURES.find((x) => x[0] === measure)?.[2] ?? 2
  const lowIsBetter = measure === 'load_and_haul_rate' || measure === 'truck_cycle_time' || measure === 'trucks_assigned'
  const best = (r: Row) => {
    const vals = data.fleets.map((f) => at(r, f, measure)).filter((v): v is number => v != null)
    if (!vals.length) return null
    return lowIsBetter ? Math.min(...vals) : Math.max(...vals)
  }
  const q = find.toLowerCase()
  const rows = (bl?.rows ?? []).filter((r) => !r.via && (!q || `${r.key} ${r.attrs.pit} ${r.attrs.bench} ${r.attrs.material}`.toLowerCase().includes(q))
    && (!onlyBetter || (best(r) !== null && at(r, r.attrs.fleet, measure) !== best(r))))
  const RH = 27
  const first = Math.max(0, Math.min(rows.length - 40, Math.floor(top / RH) - 10))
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
        {!bl && <div className="empty">Loading the blocks…</div>}
        {bl && <div style={{ maxHeight: 360, overflow: 'auto' }} onScroll={(e) => setTop(e.currentTarget.scrollTop)}>
          <table className="t">
            <thead><tr><th>Block</th><th>Pit</th><th>Bench</th><th>Material</th><th className="num">Volume</th>{data.fleets.map((f) => <th key={f} className="num">{f}</th>)}</tr></thead>
            <tbody>
              {first > 0 && <tr><td colSpan={5 + data.fleets.length} style={{ height: first * RH, padding: 0, border: 0 }} /></tr>}
              {rows.slice(first, first + 40).map((r) => {
                const b = best(r)
                return (
                  <tr key={r.key} style={{ height: RH }} className="click" onDoubleClick={() => go('grid', { entity: 'Block', key: r.block })}>
                    <td className="mono">{r.key}</td><td>{r.attrs.pit}</td><td>{r.attrs.bench}</td><td>{r.attrs.material}</td><td className="num">{vol && !Number.isNaN(vol[r.i]) ? num(vol[r.i], 0) : ''}</td>
                    {data.fleets.map((f) => {
                      const v = at(r, f, measure)
                      return <td key={f} className={'num' + (f === r.attrs.fleet ? ' home' : '')} style={{ fontWeight: v !== null && v === b ? 650 : undefined }}>{v === null ? '–' : num(v, d)}</td>
                    })}
                  </tr>
                )
              })}
              {first + 40 < rows.length && <tr><td colSpan={5 + data.fleets.length} style={{ height: (rows.length - first - 40) * RH, padding: 0, border: 0 }} /></tr>}
            </tbody>
          </table>
        </div>}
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
