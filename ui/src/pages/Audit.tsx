import { Undo2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import type { AuditEntry } from '../api'
import { Card } from '../components/ui'
import { when } from '../format'
import { useApp, useData } from '../state'

const ACTION: Record<string, string> = {
  create: 'Project created', input: 'Input changed', override: 'Override set', remove_override: 'Override removed', add_row: 'Row added',
  delete_row: 'Row deleted', replace_rows: 'Rows replaced', schedule_of_rates: 'Schedule of Rates changed', project_setting: 'Project setting changed',
  save_version: 'Version saved', version_status: 'Version status changed', restore_version: 'Version restored',
}

const REVERTIBLE = ['input', 'set_value', 'override', 'add_row', 'delete_row']

export function Audit() {
  const { go, mutate, session } = useApp()
  const ro = session?.project?.read_only
  const revert = (a: AuditEntry) => mutate(() => api.post(`/api/audit/${a.id}/revert`), `Reverted: ${ACTION[a.action] ?? a.action} ${a.entity} ${a.key} ${a.field}`)
  const [q, setQ] = useState('')
  const { data } = useData<{ entries: AuditEntry[] }>('/api/audit?limit=2000')
  const rows = (data?.entries ?? []).filter((a) => !q || JSON.stringify(a).toLowerCase().includes(q.toLowerCase()))
  return (
    <div className="page">
      <Card title="Audit trail" hint="every change, who made it, when and why; it cannot be edited or deleted" pad={false}
        actions={<input className="input" style={{ width: 240 }} placeholder="Filter by user, table, key or reason" value={q} onChange={(e) => setQ(e.target.value)} />}>
        <table className="t">
          <thead><tr><th>When</th><th>Who</th><th>What</th><th>Where</th><th>Before</th><th>After</th><th>Reason</th><th /></tr></thead>
          <tbody>
            {rows.map((a) => (
              <tr key={a.id} className={a.entity && a.key && !['Version', 'Project', 'ScheduleOfRates'].includes(a.entity) ? 'click' : ''}
                onClick={() => a.entity && a.key && !['Version', 'Project', 'ScheduleOfRates'].includes(a.entity) && go('grid', { entity: a.entity, key: a.key, field: a.field || undefined })}>
                <td className="nowrap">{when(a.at)}</td><td>{a.author}</td><td>{ACTION[a.action] ?? a.action}</td>
                <td className="mono">{[a.entity, a.key && `[${a.key}]`, a.field && `.${a.field}`].filter(Boolean).join('')}</td>
                <td className="mono small">{short(a.old)}</td><td className="mono small">{short(a.new)}</td><td>{a.reason}</td>
                <td>{!ro && REVERTIBLE.includes(a.action) && (
                  <button className="btn small icon" title="Put back what this line changed, as a new change (refused if the cell changed again since)"
                    onClick={(e) => { e.stopPropagation(); void revert(a) }}><Undo2 size={13} /></button>
                )}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {rows.length === 0 && <div className="empty">No entries.</div>}
      </Card>
    </div>
  )
}

const short = (s: string | null) => (s === null ? '' : s.length > 60 ? s.slice(0, 60) + '…' : s)
