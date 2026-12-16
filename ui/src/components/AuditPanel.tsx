// The auditor: a panel on the right that shows how the selected value is calculated, what it feeds and who
// changed it. It folds away to a thin strip with an arrow, so the grid gets the whole width, and opens again
// from the same arrow. Open or closed is remembered, and is the same in the Model View and the Database view.
import { ChevronLeft, ChevronRight, ExternalLink, SearchCheck } from 'lucide-react'
import type { ReactNode } from 'react'
import { useState } from 'react'
import type { AuditEntry, TraceNode } from '../api'
import { smart, unitLabel, when } from '../format'
import { Formula, TraceTree } from '../pages/ModelGrid'
import { useApp, useData } from '../state'
import { useFields } from './Tips'

const KEY = 'estimator.auditor'

/** Whether the auditor is open, remembered between pages and between sessions. */
export function useAuditor(): [boolean, () => void] {
  // Folded until asked for: the grid gets the width, and the strip says what it would explain.
  const [open, setOpen] = useState(() => localStorage.getItem(KEY) === 'open')
  const toggle = () => setOpen((o) => { localStorage.setItem(KEY, o ? 'closed' : 'open'); return !o })
  return [open, toggle]
}

export function SidePanel({ open, onToggle, children }: { open: boolean; onToggle: () => void; children: ReactNode }) {
  if (!open) {
    return (
      <button className="side-rail" onClick={onToggle} title="Open the auditor: how the selected value is calculated, what it feeds and its history">
        <ChevronLeft size={15} /><SearchCheck size={15} /><span>Auditor</span>
      </button>
    )
  }
  return (
    <aside className="inspector" aria-label="Auditor">
      <div className="side-head">
        <SearchCheck size={15} /><b>Auditor</b><span className="grow" />
        <button className="btn small icon" onClick={onToggle} title="Fold the auditor away to give the grid the whole width"><ChevronRight size={15} /></button>
      </div>
      <div className="side-body">{children}</div>
    </aside>
  )
}

export interface AuditTarget { entity: string; key: string | null; field: string | null; title?: string; note?: string }

/** The auditor for one cell of the Model View: the same story the Database view tells, opened from there. */
export function CellAudit({ target }: { target: AuditTarget | null }) {
  const { go, session } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const fieldInfo = useFields()
  const f = target?.field ? fieldInfo(target.entity, target.field) : undefined
  const traced = !!(target?.key && f && f.kind !== 'text' && f.kind !== 'ref')
  const trace = useData<TraceNode>(traced ? `/api/trace?entity=${target!.entity}&field=${f!.name}&key=${encodeURIComponent(target!.key!)}&depth=2` : null)
  const history = useData<{ entries: AuditEntry[] }>(target?.key ? `/api/audit?limit=20&entity=${target.entity}&key=${encodeURIComponent(target.key)}` : null)
  if (!target) return <div className="empty small">Click a cell of the grid to see how it is calculated, what it feeds and who changed it.</div>
  const open = (n: { entity: string; key: string | null; field: string | null }) => go('grid', { entity: n.entity, key: n.key ?? undefined, field: n.field ?? undefined })
  const t = trace.data
  const v = t?.value
  const u = (x: string) => (x === 'AUD' ? cur : unitLabel(x))
  return (
    <>
      <section>
        <h3>{f ? (f.kind === 'calc' ? 'Calculated value' : f.kind === 'input' ? 'Input' : 'Value') : target.title ?? 'Item'}</h3>
        <div className="muted small">{target.entity}{target.key ? ` · ${target.key}` : ''}</div>
        {f && <div style={{ fontWeight: 600, marginTop: 4 }}>{f.label}</div>}
        {traced && <div className="big">{t?.error ? <span className="up">#ERROR</span> : typeof v === 'number' ? smart(v) : '–'} <span className="muted small">{u(f!.unit)}</span></div>}
        {t?.error && <div className="error-box" style={{ marginTop: 8 }}>{t.error}</div>}
        {target.note && <div className="muted small" style={{ marginTop: 6 }}>{target.note}</div>}
        {t?.override && (
          <div className="card" style={{ marginTop: 10, padding: 10, background: 'var(--override)', boxShadow: 'none' }}>
            <div className="small"><b>Override</b> by {t.override.author}, {when(t.override.set_at)}</div>
            <div className="small">Calculated value {smart(t.override.calculated)} · {t.override.reason}</div>
          </div>
        )}
        {target.key && <button className="btn small" style={{ marginTop: 10 }} onClick={() => open(target)}><ExternalLink size={13} />Open in the Database view</button>}
      </section>
      {f?.kind === 'calc' && t && (
        <section>
          <h3>How it is calculated</h3>
          <div className="mono small" style={{ background: '#f9fafb', padding: 8, borderRadius: 6, marginBottom: 8 }}><Formula text={t.rule ?? ''} terms={t.terms} onGo={open} /></div>
          <TraceTree nodes={t.inputs ?? []} onGo={open} />
        </section>
      )}
      {t && (
        <section>
          <h3>Used by</h3>
          {(t.used_by ?? []).length === 0 ? <div className="muted small">No rule reads this field.</div> : (t.used_by ?? []).map((x) => {
            const [e, fl] = x.split('.')
            return <span key={x} className="chip" onClick={() => open({ entity: e, field: fl, key: e === target.entity ? target.key : null })}>{x}</span>
          })}
          <div className="muted small" style={{ marginTop: 6 }}>A change here recalculates {t.affects ?? 0} fields.</div>
        </section>
      )}
      {target.key && (
        <section>
          <h3>History of this row</h3>
          {(history.data?.entries ?? []).length === 0 && <div className="muted small">No changes since the project was created.</div>}
          {(history.data?.entries ?? []).map((a) => (
            <div key={a.id} className="small" style={{ marginBottom: 8 }}>
              <div><b>{a.field || a.action.replace(/_/g, ' ')}</b> {a.old !== null && <>from {a.old} </>}{a.new !== null && <>to {a.new}</>}</div>
              <div className="muted">{a.author}, {when(a.at)}{a.reason && ` · ${a.reason}`}</div>
            </div>
          ))}
        </section>
      )}
    </>
  )
}
