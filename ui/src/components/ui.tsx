import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { CircleAlert, CircleCheck, Info, TriangleAlert } from 'lucide-react'

export function Card({ title, hint, actions, children, pad = true }: { title?: ReactNode; hint?: ReactNode; actions?: ReactNode; children: ReactNode; pad?: boolean }) {
  return (
    <div className="card">
      {title && (
        <div className="head">
          <h2>{title}</h2>
          {hint && <span className="hint">{hint}</span>}
          <span className="grow" />
          {actions}
        </div>
      )}
      {pad ? <div className="body">{children}</div> : children}
    </div>
  )
}

export function Kpi({ label, value, note, icon }: { label: string; value: ReactNode; note?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="card kpi">
      <div className="label">{icon}{label}</div>
      <div className="value">{value}</div>
      {note && <div className="note">{note}</div>}
    </div>
  )
}

export function SeverityIcon({ severity, passed }: { severity: string; passed: boolean }) {
  if (passed) return <CircleCheck size={18} color="#12b76a" />
  if (severity === 'Blocking') return <CircleAlert size={18} color="#d92d20" />
  if (severity === 'Warning') return <TriangleAlert size={18} color="#f79009" />
  return <Info size={18} color="#2563eb" />
}

export function Status({ status }: { status: string }) {
  const cls = status === 'Issued' ? 'ok' : status === 'In Review' ? 'info' : 'amber'
  return <span className={'badge ' + cls}>{status}</span>
}

export function Modal({ title, children, onClose, onOk, okLabel = 'Save', okDisabled, wide }: { title: string; children: ReactNode; onClose: () => void; onOk: () => void; okLabel?: string; okDisabled?: boolean; wide?: boolean }) {
  // Esc closes the window without saving, as everywhere else.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.preventDefault(); onClose() } }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={wide ? 'modal wide' : 'modal'} role="dialog" aria-label={title}>
        <div className="head">{title}</div>
        <div className="body">{children}</div>
        <div className="foot">
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn primary" onClick={onOk} disabled={okDisabled}>{okLabel}</button>
        </div>
      </div>
    </div>
  )
}

// Ask for a value and a reason in one small form.
export function usePrompt() {
  const [state, setState] = useState<null | { title: string; fields: { name: string; label: string; value: string; required?: boolean; multiline?: boolean }[]; resolve: (v: Record<string, string> | null) => void }>(null)
  const ask = (title: string, fields: { name: string; label: string; value?: string; required?: boolean; multiline?: boolean }[]) =>
    new Promise<Record<string, string> | null>((resolve) =>
      setState({ title, fields: fields.map((f) => ({ ...f, value: f.value ?? '' })), resolve }),
    )
  const node = state && (
    <PromptModal
      {...state}
      onDone={(v) => {
        state.resolve(v)
        setState(null)
      }}
    />
  )
  return { ask, node }
}

function PromptModal({ title, fields, onDone }: { title: string; fields: { name: string; label: string; value: string; required?: boolean; multiline?: boolean }[]; onDone: (v: Record<string, string> | null) => void }) {
  const [vals, setVals] = useState<Record<string, string>>(Object.fromEntries(fields.map((f) => [f.name, f.value])))
  const missing = fields.some((f) => f.required && !vals[f.name]?.trim())
  return (
    <Modal title={title} onClose={() => onDone(null)} onOk={() => onDone(vals)} okLabel="Confirm" okDisabled={missing}>
      {fields.map((f, i) => (
        <label className="field" key={f.name}>
          {f.label}{f.required ? ' (required)' : ''}
          {f.multiline ? (
            <textarea className="input" rows={3} value={vals[f.name]} autoFocus={i === 0} onChange={(e) => setVals({ ...vals, [f.name]: e.target.value })} />
          ) : (
            <input
              className="input"
              value={vals[f.name]}
              autoFocus={i === 0}
              onChange={(e) => setVals({ ...vals, [f.name]: e.target.value })}
              onKeyDown={(e) => e.key === 'Enter' && !missing && onDone(vals)}
            />
          )}
        </label>
      ))}
    </Modal>
  )
}
