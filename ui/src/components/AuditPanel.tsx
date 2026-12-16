// The auditor: a panel on the right that shows how the selected value is calculated, what it feeds and who
// changed it. It folds away to a thin strip with an arrow, so the grid gets the whole width, and opens again
// from the same arrow. Open or closed is remembered, and is the same in the Model View and the Database view.
import { ArrowLeft, ChevronLeft, ChevronRight, ExternalLink, SearchCheck } from 'lucide-react'
import type { ReactNode } from 'react'
import { useEffect, useState } from 'react'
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

/** The auditor for one cell of the Model View. Clicking a reference in its rule, or a line of its tree, follows
 *  it here in the auditor; the trail above goes back step by step (or Alt+←), without leaving the grid. */
export function CellAudit({ target: start }: { target: AuditTarget | null }) {
  const { go, session } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const fieldInfo = useFields()
  const [trail, setTrail] = useState<AuditTarget[]>(start ? [start] : [])
  useEffect(() => { setTrail(start ? [start] : []) }, [start])
  const target = trail.length ? trail[trail.length - 1] : null
  const back = (to = trail.length - 2) => { if (to >= 0) setTrail((t) => t.slice(0, to + 1)) }
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.altKey && e.key === 'ArrowLeft' && trail.length > 1) { e.preventDefault(); setTrail((t) => t.slice(0, -1)) } }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [trail.length])
  const f = target?.field ? fieldInfo(target.entity, target.field) : undefined
  const traced = !!(target?.key && f && f.kind !== 'text' && f.kind !== 'ref')
  const trace = useData<TraceNode>(traced ? `/api/trace?entity=${target!.entity}&field=${f!.name}&key=${encodeURIComponent(target!.key!)}&depth=2` : null)
  const history = useData<{ entries: AuditEntry[] }>(target?.key ? `/api/audit?limit=20&entity=${target.entity}&key=${encodeURIComponent(target.key)}` : null)
  if (!target) return <div className="empty small">Click a cell of the grid to see how it is calculated, what it feeds and who changed it.</div>
  const open = (n: { entity: string; key: string | null; field: string | null }) => go('grid', { entity: n.entity, key: n.key ?? undefined, field: n.field ?? undefined })
  // A reference to one cell is followed here; a sum over many rows opens them in the Database view.
  const drill = (n: TraceNode) => {
    const key = n.key ?? (n.keys?.length === 1 ? n.keys[0] : null)
    if (!key || !n.field) { open({ entity: n.entity, key: n.keys?.[0] ?? null, field: n.field || null }); return }
    if (key === target.key && n.entity === target.entity && n.field === target.field) return
    setTrail((t) => [...t, { entity: n.entity, key, field: n.field }])
  }
  const name = (a: AuditTarget) => (a.field ? fieldInfo(a.entity, a.field)?.label ?? a.field : a.title ?? a.key ?? a.entity)
  const t = trace.data
  const v = t?.value
  const u = (x: string) => (x === 'AUD' ? cur : unitLabel(x))
  return (
    <>
      {trail.length > 1 && (
        <div className="trail">
          <button className="btn small" onClick={() => back()} title="Back to the value you came from (Alt+←)"><ArrowLeft size={13} />Back</button>
          <span className="crumbs">
            {trail.map((a, i) => (
              <span key={i}>{i > 0 && <span className="faint"> › </span>}
                {i === trail.length - 1 ? <b>{name(a)}</b> : <span className="crumb" onClick={() => back(i)} title={`${a.entity}${a.key ? `[${a.key}]` : ''}`}>{name(a)}</span>}
              </span>
            ))}
          </span>
        </div>
      )}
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
          <div className="formula-box"><Formula structured text={t.rule ?? ''} terms={t.terms} onGo={drill} /></div>
          <TraceTree nodes={t.inputs ?? []} onGo={drill} />
        </section>
      )}
      {t && (
        <section>
          <h3>Used by</h3>
          {(t.used_by ?? []).length === 0 ? <div className="muted small">No rule reads this field.</div> : (t.used_by ?? []).map((x) => {
            const [e, fl] = x.split('.')
            return <span key={x} className="chip" onClick={() => drill({ entity: e, field: fl, key: e === target.entity ? target.key : null })}>{x}</span>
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
