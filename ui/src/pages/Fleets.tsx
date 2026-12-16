import { ArrowRight, Truck } from 'lucide-react'
import { Chart } from '../components/Chart'
import { FleetCompare } from '../components/FleetCompare'
import { HaulageImport } from '../components/HaulageImport'
import { Card } from '../components/ui'
import { money, num, smart } from '../format'
import { useApp, useData } from '../state'
import { WhenSeen } from '../components/WhenSeen'

interface FleetRow {
  key: string
  name: string
  loader: string
  truck: string
  [k: string]: unknown
}
interface Equip { key: string; description: string; group: string; [k: string]: number | string | null }

export function Fleets() {
  const { go, session } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const { data, error } = useData<{ fleets: FleetRow[]; equipment: Equip[] }>('/api/fleets?blocks=0')
  if (error) return <div className="page"><div className="error-box">{error}</div></div>
  if (!data) return <div className="page empty">Loading…</div>
  const eq = Object.fromEntries(data.equipment.map((e) => [e.key, e]))
  return (
    <div className="page">
      <div className="stack">
        <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
          <span className="small muted grow">Travel times and haul distances come from the blocks; a haulage simulation export can update them all at once.</span>
          <HaulageImport />
        </div>
        <FleetCompare />
        {data.fleets.map((f) => {
          const n = (k: string) => (typeof f[k] === 'number' ? (f[k] as number) : null)
          const max = n('max_trucks')
          return (
            <Card key={f.key} title={<span className="row"><Truck size={16} />{f.name || f.key}</span>}
              hint={<span className="row">{eq[f.loader]?.description ?? f.loader}<ArrowRight size={12} />{eq[f.truck]?.description ?? f.truck}</span>}
              actions={<button className="btn small" onClick={() => go('grid', { entity: 'Fleet', key: f.key })}>Edit fleet</button>}>
              <div className="minis">
                <Mini label="Volume" value={`${num((n('volume') ?? 0) / 1e6, 2)} Mbcm`} />
                <Mini label="Blocks" value={num(n('blocks'))} />
                <Mini label="Loader Hours" value={num(n('loader_hours'))} />
                <Mini label="Truck Hours" value={num(n('truck_hours'))} />
                <Mini label="Load and Haul Cost" value={money(n('cost'), cur, true)} />
                <Mini label="Cost per bcm" value={`${cur} ${num(n('cost_per_bcm'), 2)}`} />
                <Mini label="Trucks Allowed" value={`${num(n('min_trucks'))} to ${num(max)}`} />
              </div>
              <WhenSeen className="chart short"><FleetTrucks fleet={f.key} max={max} /></WhenSeen>
            </Card>
          )
        })}
        <Card title="Equipment models" hint="hourly rates are calculated from the inputs" pad={false}>
          <div style={{ overflowX: 'auto' }}>
            <table className="t">
              <thead><tr>
                <th>Model</th><th>Group</th>
                <th className="num">Ownership</th><th className="num">Fuel</th><th className="num">Labour</th><th className="num">Maintenance</th><th className="num">Operating Rate</th><th className="num">Dayworks Rate</th>
              </tr></thead>
              <tbody>
                {data.equipment.map((e) => (
                  <tr key={e.key} className="click" onClick={() => go('grid', { entity: 'EquipmentModel', key: e.key, field: 'operating_rate' })}>
                    <td><b>{e.key}</b> <span className="muted">{e.description}</span></td><td>{e.group}</td>
                    <td className="num">{smart(e.ownership_rate as number)}</td><td className="num">{smart(e.fuel_rate as number)}</td>
                    <td className="num">{smart(e.labour_rate as number)}</td><td className="num">{smart(e.maintenance_rate as number)}</td>
                    <td className="num"><b>{smart(e.operating_rate as number)}</b></td><td className="num">{smart(e.dayworks_rate as number)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="small muted" style={{ padding: '8px 12px' }}>Rates in {cur} per hour. Select a model to see how its rate is built.</div>
        </Card>
      </div>
    </div>
  )
}

function Mini({ label, value }: { label: string; value: string }) {
  return (
    <div style={{ background: '#f9fafb', borderRadius: 7, padding: '6px 10px' }}>
      <div className="small muted">{label}</div>
      <div style={{ fontWeight: 650, fontSize: 14.5, marginTop: 1 }}>{value}</div>
    </div>
  )
}

// The trucks each block of the fleet needs and is given, read when the chart comes into view.
function FleetTrucks({ fleet, max }: { fleet: string; max: number | null }) {
  const { go } = useApp()
  const { data: t } = useData<{ block_keys: string[]; trucks_required: (number | null)[]; trucks_assigned: (number | null)[] }>(`/api/fleets/trucks?fleet=${encodeURIComponent(fleet)}`)
  if (!t) return <div className="chart short empty">Loading…</div>
  const option = {
    tooltip: { trigger: 'axis' },
    legend: { top: 0, right: 10 },
    grid: { left: 50, right: 20, top: 36, bottom: 80 },
    xAxis: { type: 'category', data: t.block_keys, axisLabel: { rotate: 60, fontSize: 10, show: t.block_keys.length <= 400 } },
    yAxis: { type: 'value', name: 'Trucks' },
    series: [
      { name: 'Trucks required', type: 'bar', data: t.trucks_required, itemStyle: { opacity: 0.45 }, large: true, largeThreshold: 400 },
      { name: 'Trucks assigned', type: 'line', step: 'middle', data: t.trucks_assigned, symbol: 'none', lineStyle: { width: 2 }, sampling: 'max' },
      ...(max !== null ? [{ name: 'Fleet maximum', type: 'line', data: t.block_keys.map(() => max), symbol: 'none', lineStyle: { type: 'dashed', width: 1.5 } }] : []),
    ],
  }
  return <Chart option={option} className="chart short" onClick={(p) => {
    const name = (p as { name?: string }).name
    if (name) go('grid', { entity: 'Block', key: name, field: 'trucks_required' })
  }} />
}
