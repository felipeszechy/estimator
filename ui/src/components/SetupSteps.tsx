// The order to build an estimate in, shown on the Overview while a project is still being set up: each step
// says how many rows it has and opens where it is done. It goes away once every step has something in it.
import { CheckCircle2, Circle } from 'lucide-react'
import type { EntityInfo } from '../api'
import type { Page, Target } from '../state'
import { useApp, useData } from '../state'
import { Card } from './ui'

interface Step { label: string; hint: string; tables: string[]; page: Page; target?: Target }
const STEPS: Step[] = [
  { label: 'Project and calendar', hint: 'name, client, currency and the periods of the schedule', tables: ['Period'], page: 'settings' },
  { label: 'Equipment and labour', hint: 'the equipment models with their rates, and the labour roles', tables: ['EquipmentModel', 'Labour'], page: 'grid', target: { entity: 'EquipmentModel' } },
  { label: 'Materials', hint: 'material types with density, swell and moisture', tables: ['MaterialType'], page: 'grid', target: { entity: 'MaterialType' } },
  { label: 'Fleets', hint: 'loader and truck pairs, with the trucks allowed', tables: ['Fleet'], page: 'grid', target: { entity: 'Fleet' } },
  { label: 'Drill and blast', hint: 'blast patterns and drill strings', tables: ['BlastPattern'], page: 'grid', target: { entity: 'BlastPattern' } },
  { label: 'Blocks', hint: 'the schedule items with their physicals: paste or import them', tables: ['Block'], page: 'grid', target: { entity: 'Block' } },
  { label: 'Schedule', hint: 'the client schedule, periods across, in bcm or tonnes: Import schedule in the Model View', tables: ['BlockQuantity'], page: 'mineplan' },
  { label: 'Overheads', hint: 'indirects and establishment items', tables: ['IndirectItem', 'EstablishmentItem'], page: 'grid', target: { entity: 'IndirectItem' } },
]

export function SetupSteps() {
  const { go } = useApp()
  const schema = useData<EntityInfo[]>('/api/schema')
  if (!schema.data) return null
  const rows = (n: string) => schema.data!.find((e) => e.name === n)?.rows ?? 0
  const state = STEPS.map((s) => ({ ...s, n: s.tables.reduce((a, t) => a + rows(t), 0) }))
  const done = state.filter((s) => s.n > 0).length
  if (done === state.length) return null
  return (
    <Card title="Set up this estimate" hint={`${done} of ${state.length} steps have data · each step opens where it is entered`} pad={false}>
      <div className="steps">
        {state.map((s, i) => (
          <button key={s.label} className={'step' + (s.n ? ' done' : '')} onClick={() => go(s.page, s.target)} title={s.hint}>
            {s.n ? <CheckCircle2 size={15} /> : <Circle size={15} />}
            <span><b>{i + 1}. {s.label}</b><span className="faint"> {s.n ? `${s.n} rows` : s.hint}</span></span>
          </button>
        ))}
      </div>
    </Card>
  )
}
