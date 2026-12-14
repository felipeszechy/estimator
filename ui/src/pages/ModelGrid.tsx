import { createPortal } from 'react-dom'
import { Calculator, Download, Plus, Search, Trash2, Undo2, Upload } from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { KeyboardEvent, ReactNode } from 'react'
import { HaulageImport } from '../components/HaulageImport'
import { fieldTip } from '../components/Tips'
import { api } from '../api'
import type { AuditEntry, EntityInfo, FieldInfo, FormulaTerm, TableData, TraceNode } from '../api'
import { Modal, usePrompt } from '../components/ui'
import { smart, unitLabel, when } from '../format'
import { useApp, useData } from '../state'

const GROUPS: [string, string[]][] = [
  ['Project Settings', ['OperatingParameters', 'ShiftLoss', 'MarkupSet', 'Totals']],
  ['Calendar', ['Period']],
  ['Resources', ['Labour', 'EquipmentModel', 'MaterialType']],
  ['Load and Haul', ['Fleet', 'FleetAncillary']],
  ['Drill and Blast', ['BlastPattern', 'DrillString', 'DrillStringComponent', 'PreSplitDesign']],
  ['Mining Schedule', ['Block', 'BlockQuantity']],
  ['Support and Other Work', ['SupportEquipment', 'MiscActivity', 'MiscActivityEquipment', 'MiscQuantity']],
  ['Overheads', ['IndirectItem', 'EstablishmentItem']],
  ['Tender Schedules', ['DayworksItem', 'ResponsibilityItem', 'Note']],
]
// A cell the user can type into: inputs, text and references that are not filled in from other rows.
const typed = (f: FieldInfo) => f.kind !== 'calc' && !f.derived
// A typed cell that offers a list (choices, rows of another table or values in use) shows a ▼ like Excel.
const hasList = (f: FieldInfo) => typed(f) && !!(f.choices ?? f.options ?? f.suggestions)
const ROW_H = 29
const BLAST = 'blast_period'
type Show = 'all' | 'input' | 'calc'

export function ModelGrid() {
  const { target, mutate, session, toast } = useApp()
  const schema = useData<EntityInfo[]>('/api/schema')
  const [entity, setEntity] = useState(target?.entity ?? 'Block')
  const [sel, setSel] = useState<{ row: number; col: number }>({ row: 0, col: 0 })
  const [show, setShow] = useState<Show>('all')
  const [filter, setFilter] = useState('')
  const [editing, setEditing] = useState<string | null>(null)
  const [hi, setHi] = useState(0)
  const editCell = useRef<HTMLTableCellElement | null>(null)
  // The cell being edited, as state so the list opens on the first render of the editor.
  const [editEl, setEditEl] = useState<HTMLTableCellElement | null>(null)
  const table = useData<TableData>(`/api/table/${entity}?limit=20000`)
  const prompt = usePrompt()
  const wrap = useRef<HTMLDivElement>(null)
  // Set once Enter or Escape has settled the edit, so the blur that follows neither saves again nor saves a cancelled value.
  const settled = useRef(false)
  const [scroll, setScroll] = useState({ top: 0, height: 600 })
  const readOnly = session?.project?.read_only ?? false

  const info = schema.data?.find((e) => e.name === entity)
  const fields: FieldInfo[] = useMemo(() => {
    const list = (info?.fields ?? []).filter((f) => !(f.derived && f.kind === 'ref' && (f.name === 'totals' || f.name === 'parameters')) && (show === 'all' || (show === 'input' ? typed(f) : !typed(f))))
    // Blasting and pre-split of a block are one piece of work: show where it adds up in one Blast Period column.
    const i = list.findIndex((f) => f.name === 'pattern_period')
    if (i < 0 || !list.some((f) => f.name === 'presplit_period')) return list
    const merged = { ...list[i], name: BLAST, label: 'Blast Period', target: 'PatternPeriod + PreSplitPeriod' }
    return list.filter((f) => f.name !== 'presplit_period').map((f, j) => (j === i ? merged : f))
  }, [info, show])
  const rows: number[] = useMemo(() => {
    const keys = table.data?.keys ?? []
    const q = filter.trim().toLowerCase()
    return keys.map((_, i) => i).filter((i) => !q || keys[i].toLowerCase().includes(q))
  }, [table.data, filter])

  // Jump to a target from another page or from the trace
  const pending = useRef(target)
  useEffect(() => {
    pending.current = target
    if (target?.entity) setEntity(target.entity)
  }, [target])
  useEffect(() => {
    const t = pending.current
    if (!t || !table.data || table.data.entity !== entity || t.entity !== entity) return
    const r = t.key ? rows.indexOf(table.data.keys.indexOf(t.key)) : 0
    const want = t.field === 'pattern_period' || t.field === 'presplit_period' ? BLAST : t.field
    const c = want ? fields.findIndex((f) => f.name === want) : 0
    if (c < 0 && show !== 'all') {
      setShow('all') // the column is hidden by the Inputs or Calculated filter; show every column and try again
      return
    }
    if (r >= 0) {
      setSel({ row: r, col: Math.max(0, c) })
      reveal.current = true
    }
    pending.current = null
  }, [table.data, entity, rows, fields, show])

  // After a jump, bring the selected cell into view, both down and across
  const reveal = useRef(false)
  useEffect(() => {
    if (!reveal.current) return
    reveal.current = false
    // Rows are virtual: scroll down to the row first so it is drawn, then bring the cell across into view.
    const el = wrap.current
    if (el) el.scrollTop = Math.max(0, sel.row * ROW_H - el.clientHeight / 2)
    requestAnimationFrame(() => requestAnimationFrame(() => wrap.current?.querySelector('td.sel')?.scrollIntoView({ block: 'nearest', inline: 'center' })))
  }, [sel])

  const selKey = table.data && table.data.entity === entity && rows[sel.row] !== undefined ? table.data.keys[rows[sel.row]] : null
  const selField = fields[sel.col] ?? null
  const trace = useData<TraceNode>(selKey && selField && selField.kind !== 'text' && selField.kind !== 'ref' ? `/api/trace?entity=${entity}&field=${selField.name}&key=${encodeURIComponent(selKey)}&depth=2` : null)
  const history = useData<{ entries: AuditEntry[] }>(selKey ? `/api/audit?limit=20&entity=${entity}&key=${encodeURIComponent(selKey)}` : null)
  const precedents = useMemo(() => {
    const s = new Set<string>()
    for (const n of trace.data?.inputs ?? []) if (n.entity === entity && n.key === selKey) s.add(n.field)
    return s
  }, [trace.data, entity, selKey])

  const cell = (ri: number, f: FieldInfo) => {
    if (f.name === BLAST && table.data) {
      const i = rows[ri] - table.data.offset
      const parts = ['pattern_period', 'presplit_period'].map((n) => table.data!.columns[n])
      const v = parts.map((c) => c?.values[i]).filter(Boolean).join(' + ')
      const err = parts.map((c) => c?.errors[String(i)]).filter(Boolean).join('; ') || undefined
      return { v: v || null, err, ov: undefined as unknown }
    }
    const col = table.data?.columns[f.name]
    if (!col || !table.data) return { v: null as number | string | null, err: undefined as string | undefined, ov: undefined as unknown }
    const i = rows[ri] - table.data.offset
    const e = col.errors[String(i)]
    // A blank input is shown as blank; any calculation that needs it shows the error
    const err = e && f.kind === 'input' && e.startsWith('Missing value') ? undefined : e
    return { v: col.values[i], err, ov: col.overrides?.[table.data.keys[rows[ri]]] }
  }

  const commit = useCallback(async (value: string) => {
    setEditing(null)
    if (!selKey || !selField) return
    if (selField.kind === 'calc') return
    const v = value.trim()
    const f = selField
    const k = selKey
    // A validated cell takes only a value from its list; a new reference can be created where it belongs.
    if (v && f.choices && !f.choices.includes(v)) {
      toast(`'${v}' is not allowed in ${f.label}. Choose one of: ${f.choices.join(', ')}`, true)
      wrap.current?.focus({ preventScroll: true })
      return
    }
    if (v && f.options && f.target && !f.options.includes(v)) {
      const target = schema.data?.find((e) => e.name === f.target)
      const labelField = f.option_label_field
      const r = await prompt.ask(`${target?.label ?? f.target} '${v}' does not exist. Create it?`, [
        { name: 'key', label: `Key of the new ${target?.label ?? f.target}`, value: v, required: true },
        ...(labelField ? [{ name: 'label', label: humanLabel(labelField), required: true }] : []),
        { name: 'reason', label: 'Reason' },
      ])
      if (!r) {
        toast(`Not changed: ${f.label} must name an existing ${target?.label ?? f.target}`, true)
        wrap.current?.focus({ preventScroll: true })
        return
      }
      const row: Record<string, string> = { key: r.key.trim() }
      if (labelField) row[labelField] = r.label
      const made = await mutate(() => api.post('/api/row', { entity: f.target, row, reason: r.reason || `Created from ${entity} ${k}` }))
      if (!made) return
      await mutate(() => api.post('/api/cell', { entity, key: k, field: f.name, value: r.key.trim(), reason: r.reason }),
        `${target?.label ?? f.target} ${r.key.trim()} created and chosen. Fill in its inputs in the ${target?.label ?? f.target} table; missing values show as errors until then.`)
      wrap.current?.focus({ preventScroll: true })
      return
    }
    if (v && f.suggestions && !f.suggestions.includes(v)) {
      const near = f.suggestions.filter((x) => x.toLowerCase() === v.toLowerCase() || x.toLowerCase().includes(v.toLowerCase()) || v.toLowerCase().includes(x.toLowerCase()))
      const r = await prompt.ask(`'${v}' is a new ${f.label}${near.length ? ` (in use: ${near.join(', ')})` : ''}. Use it?`, [
        { name: 'reason', label: 'Reason (the Schedule of Rates and filters will treat it as a separate value)' },
      ])
      if (!r) {
        toast(`Not changed: ${f.label} kept as it was`, true)
        wrap.current?.focus({ preventScroll: true })
        return
      }
      await mutate(() => api.post('/api/cell', { entity, key: k, field: f.name, value: v, reason: r.reason }))
      wrap.current?.focus({ preventScroll: true })
      return
    }
    await mutate(() => api.post('/api/cell', { entity, key: k, field: f.name, value: v === '' ? null : v, reason: '' }))
    wrap.current?.focus({ preventScroll: true })
  }, [selKey, selField, entity, mutate, prompt, schema.data, toast])

  const override = async (fArg?: FieldInfo, rArg?: number) => {
    const f = fArg ?? selField
    const r0 = rArg ?? sel.row
    const k = table.data && rows[r0] !== undefined ? table.data.keys[rows[r0]] : null
    if (!k || !f || f.kind !== 'calc') return
    const c = cell(r0, f)
    const r = await prompt.ask(`Override ${f.label} for ${k}`, [
      { name: 'value', label: `New value (${unitLabel(f.unit) || 'no unit'}); calculated value ${smart(typeof c.v === 'number' ? c.v : null)}`, value: typeof c.v === 'number' ? String(c.v) : '', required: true },
      { name: 'reason', label: 'Reason', required: true, multiline: true },
    ])
    if (r) await mutate(() => api.post('/api/override', { entity, key: k, field: f.name, value: r.value, reason: r.reason }), 'Override set; everything that depends on it has been recalculated')
  }
  const removeOverride = async () => {
    if (!selKey || !selField) return
    const r = await prompt.ask(`Remove override of ${selField.label}`, [{ name: 'reason', label: 'Reason', multiline: true }])
    if (r) await mutate(() => api.post('/api/override/remove', { entity, key: selKey, field: selField.name, reason: r.reason }), 'Override removed')
  }
  const addRow = async () => {
    const r = await prompt.ask(`Add a row to ${info?.label}`, [{ name: 'key', label: 'Key (unique code)', required: true }, { name: 'reason', label: 'Reason' }])
    if (r) {
      const ok = await mutate(() => api.post('/api/row', { entity, row: { key: r.key }, reason: r.reason }), `Row ${r.key} added. Fill in its inputs; missing values show as errors until then.`)
      if (ok) pending.current = { entity, key: r.key }
    }
  }
  const deleteRow = async () => {
    if (!selKey) return
    const r = await prompt.ask(`Delete ${info?.label} ${selKey}`, [{ name: 'reason', label: 'Reason', required: true, multiline: true }])
    if (r) await mutate(() => api.post('/api/row/delete', { entity, key: selKey, field: '', reason: r.reason }), `Row ${selKey} deleted`)
  }

  const fileInput = useRef<HTMLInputElement>(null)
  const [imp, setImp] = useState<null | { filename: string; content_base64: string; mode: string; reason: string; preview?: { rows: number; added: number; updated: number; removed: number; warnings: string[] }; error?: string }>(null)
  const previewImport = async (next: { filename: string; content_base64: string; mode: string; reason: string }) => {
    try {
      const pv = await api.post<{ rows: number; added: number; updated: number; removed: number; warnings: string[] }>(`/api/import/${entity}`, { ...next, preview: true })
      setImp({ ...next, preview: pv })
    } catch (e) {
      setImp({ ...next, error: String(e instanceof Error ? e.message : e) })
    }
  }
  const pickFile = async (f: File | undefined) => {
    if (!f) return
    const buf = new Uint8Array(await f.arrayBuffer())
    let bin = ''
    for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000))
    await previewImport({ filename: f.name, content_base64: btoa(bin), mode: 'merge', reason: '' })
    if (fileInput.current) fileInput.current.value = ''
  }
  const runImport = async () => {
    if (!imp) return
    const ok = await mutate(() => api.post(`/api/import/${entity}`, { filename: imp.filename, content_base64: imp.content_base64, mode: imp.mode, reason: imp.reason }), `Imported ${imp.preview?.rows ?? 0} rows into ${info?.label}; everything has been recalculated`)
    if (ok) setImp(null)
  }

  const onKey = (e: KeyboardEvent) => {
    if (editing !== null) return
    const max = { r: rows.length - 1, c: fields.length - 1 }
    const move = (dr: number, dc: number) => {
      e.preventDefault()
      setSel((s) => {
        const n = { row: Math.min(max.r, Math.max(0, s.row + dr)), col: Math.min(max.c, Math.max(0, s.col + dc)) }
        const el = wrap.current
        if (el) {
          const y = n.row * ROW_H
          if (y < el.scrollTop) el.scrollTop = y
          if (y + ROW_H * 2 > el.scrollTop + el.clientHeight) el.scrollTop = y + ROW_H * 2 - el.clientHeight
        }
        return n
      })
    }
    if (e.key === 'ArrowDown' && e.altKey && !readOnly && selField && hasList(selField)) {
      e.preventDefault()
      setEditing(String(cell(sel.row, selField).v ?? ''))
    } else if (e.key === 'ArrowDown') move(1, 0)
    else if (e.key === 'ArrowUp') move(-1, 0)
    else if (e.key === 'ArrowRight' || e.key === 'Tab') move(0, e.shiftKey ? -1 : 1)
    else if (e.key === 'ArrowLeft') move(0, -1)
    else if (e.key === 'PageDown') move(20, 0)
    else if (e.key === 'PageUp') move(-20, 0)
    else if (readOnly || !selField) return
    else if (e.key === 'Enter' || e.key === 'F2') {
      e.preventDefault()
      if (selField.kind === 'calc') void override()
      else if (typed(selField)) setEditing(String(cell(sel.row, selField).v ?? ''))
    } else if (e.key === 'Delete' && selField.kind === 'calc' && cell(sel.row, selField).ov) {
      void removeOverride()
    } else if ((e.ctrlKey || e.metaKey) && e.key === 'c') {
      void navigator.clipboard.writeText(String(cell(sel.row, selField).v ?? ''))
    } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && typed(selField)) {
      setEditing(e.key)
      e.preventDefault()
    }
  }

  // Virtual rows
  const first = Math.max(0, Math.floor(scroll.top / ROW_H) - 10)
  const last = Math.min(rows.length, Math.ceil((scroll.top + scroll.height) / ROW_H) + 10)
  useEffect(() => {
    const el = wrap.current
    if (el) setScroll({ top: el.scrollTop, height: el.clientHeight })
  }, [entity, table.data])

  const traceGo = (n: TraceNode) => {
    pending.current = { entity: n.entity, key: n.key ?? n.keys?.[0], field: n.field }
    if (n.entity === entity) {
      const tgt = pending.current
      const r = tgt.key ? rows.indexOf(table.data!.keys.indexOf(tgt.key)) : 0
      const c = fields.findIndex((f) => f.name === tgt.field)
      if (c < 0 && show !== 'all') {
        setShow('all')
        return
      }
      if (r >= 0 && c >= 0) {
        setSel({ row: r, col: c })
        reveal.current = true
      }
      pending.current = null
    } else {
      setEntity(n.entity)
    }
  }

  const selCell = selField ? cell(sel.row, selField) : null
  return (
    <div className="page fill">
      <div className="mg">
        <aside className="mg-tables" aria-label="Tables">
          {GROUPS.map(([g, names]) => (
            <div key={g}>
              <div className="grp">{g}</div>
              {names.map((n) => {
                const e = schema.data?.find((x) => x.name === n)
                return e ? (
                  <button key={n} className={entity === n ? 'active' : ''} onClick={() => { setEntity(n); setSel({ row: 0, col: 0 }); setFilter('') }}>
                    {e.label}<span className="n">{e.singleton ? '' : e.rows}</span>
                  </button>
                ) : null
              })}
            </div>
          ))}
          <div className="grp">Generated</div>
          {(schema.data ?? []).filter((e) => e.generated).map((e) => (
            <button key={e.name} className={entity === e.name ? 'active' : ''} onClick={() => { setEntity(e.name); setSel({ row: 0, col: 0 }) }}>
              {e.label}<span className="n">{e.rows}</span>
            </button>
          ))}
        </aside>
        <div className="mg-centre">
          <div className="row" style={{ padding: '8px 12px', background: '#fff', borderBottom: '1px solid var(--line)' }}>
            <strong>{info?.label}</strong>
            <span className="muted small">{table.data?.total_rows ?? 0} rows · {fields.length} columns</span>
            <span className="grow" />
            <div className="row" style={{ gap: 4 }}>
              {(['all', 'input', 'calc'] as Show[]).map((s) => (
                <button key={s} className={'btn small' + (show === s ? ' primary' : '')} onClick={() => setShow(s)}>
                  {s === 'all' ? 'All columns' : s === 'input' ? 'Inputs' : 'Calculated'}
                </button>
              ))}
            </div>
            {!info?.singleton && (
              <label className="row" style={{ gap: 4 }}><Search size={14} className="muted" />
                <input className="input" style={{ width: 160, padding: '4px 8px' }} placeholder="Find a key" value={filter} onChange={(e) => setFilter(e.target.value)} />
              </label>
            )}
            {!readOnly && info && !info.singleton && !info.generated && (
              <>
                <button className="btn small" onClick={addRow}><Plus size={14} />Add row</button>
                <button className="btn small danger" onClick={deleteRow} disabled={!selKey}><Trash2 size={14} />Delete row</button>
                <button className="btn small" onClick={() => fileInput.current?.click()} title="Import rows from Excel or CSV"><Upload size={14} />Import</button>
                <input ref={fileInput} type="file" accept=".xlsx,.xlsm,.csv,.txt" style={{ display: 'none' }} onChange={(e) => void pickFile(e.target.files?.[0])} />
                {entity === 'Block' && <HaulageImport />}
              </>
            )}
            <button className="btn small" onClick={() => api.download(`/api/export/table/${entity}.xlsx`, `${entity}.xlsx`)} title="Export this table to Excel"><Download size={14} />Export</button>
          </div>
          <div className="fbar">
            <div className="ref" title={selKey ?? ''}>{selKey !== null && selField ? `${entity}[${selKey}].${selField.name}` : ''}</div>
            <div className="fx">fx</div>
            <div className="formula">
              {selField?.kind === 'calc' ? <Formula text={selField.rule ?? ''} terms={trace.data?.rule === selField.rule ? trace.data?.terms : undefined} onGo={traceGo} /> : selField?.derived ? <span className="muted">Filled in from other rows: points to the {selField.target} row this row adds up into</span> : selField?.kind === 'ref' ? <span className="muted">Reference to {selField.target}: type a key to change it</span> : selField?.choices ? <span className="muted">Choose one of: {selField.choices.join(', ')}</span> : selField ? <span className="muted">Input: type to change it, Enter to edit</span> : null}
            </div>
          </div>
          <div className="gridwrap" ref={wrap} tabIndex={0} onKeyDown={onKey} onScroll={(e) => setScroll({ top: e.currentTarget.scrollTop, height: e.currentTarget.clientHeight })}>
            {table.error && <div className="error-box" style={{ margin: 12 }}>{table.error}</div>}
            <table className="gtable">
              <thead>
                <tr>
                  <th className="keycol"><div className="kind" /><div className="h"><div className="l">Key</div><div className="u">&nbsp;</div></div></th>
                  {fields.map((f, ci) => (
                    <th key={f.name} className={'k' + f.kind} style={{ minWidth: f.kind === 'text' ? 140 : 104 }} {...fieldTip(f.name === BLAST ? { ...f, help: 'Blast pattern and pre-split rows (by period) this row adds into. Filled in automatically; a blank pre-split means the block has none.' } : f, session?.project?.currency)} onClick={() => setSel((s) => ({ ...s, col: ci }))}>
                      <div className="kind" />
                      <div className="h"><div className="l">{f.label}</div><div className="u">{unitLabel(f.unit) || (f.kind === 'ref' ? `→ ${f.target}` : ' ')}</div></div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {first > 0 && <tr style={{ height: first * ROW_H }} />}
                {rows.slice(first, last).map((ri, j) => {
                  const r = first + j
                  const key = table.data!.keys[ri]
                  return (
                    <tr key={key}>
                      <td className="keycol" title={key}>{key}</td>
                      {fields.map((f, ci) => {
                        const c = cell(r, f)
                        const isSel = r === sel.row && ci === sel.col
                        const cls = [hasList(f) && !readOnly ? 'haslist' : '', f.kind === 'calc' || f.derived ? 'calc' : '', c.ov ? 'ov' : '', c.err ? 'err' : '', isSel ? 'sel' : '', r === sel.row && precedents.has(f.name) ? 'prec' : '', typeof c.v === 'number' ? 'num' : ''].join(' ')
                        if (isSel && editing !== null) {
                          const picks = pickList(f, editing, String(c.v ?? ''))
                          const done = (value: string) => { settled.current = true; void commit(value); setSel((s) => ({ ...s, row: Math.min(rows.length - 1, s.row + 1) })) }
                          return (
                            <td key={f.name} className="sel" style={{ padding: 0 }} ref={(el) => { editCell.current = el; if (el) setEditEl(el) }}>
                              <input className={'edit' + (f.kind === 'text' || f.kind === 'ref' ? ' text' : '')} autoFocus value={editing} onChange={(e) => { setEditing(e.target.value); setHi(0) }}
                                onFocus={() => { settled.current = false }}
                                onKeyDown={(e) => {
                                  if (picks && e.key === 'ArrowDown') { e.preventDefault(); setHi((h) => Math.min(picks.length - 1, h + 1)) }
                                  if (picks && e.key === 'ArrowUp') { e.preventDefault(); setHi((h) => Math.max(0, h - 1)) }
                                  if (e.key === 'Enter') done(picks && picks[hi] ? picks[hi].key : editing)
                                  if (e.key === 'Escape') { e.preventDefault(); settled.current = true; setEditing(null); wrap.current?.focus({ preventScroll: true }) }
                                }}
                                onBlur={() => { if (!settled.current && editing !== null) void commit(editing) }} />
                              {picks && editEl && editEl.isConnected && (
                                <Picker anchor={editEl} items={picks} hi={hi} current={String(c.v ?? '')} target={f.target} fixed={!!f.choices} onPick={done} />
                              )}
                            </td>
                          )
                        }
                        return (
                          <td key={f.name} className={cls} title={c.err ?? (c.ov ? `Override: ${(c.ov as { reason: string }).reason}` : undefined)}
                            onClick={() => { setSel({ row: r, col: ci }); wrap.current?.focus({ preventScroll: true }) }}
                            onDoubleClick={() => { setSel({ row: r, col: ci }); if (readOnly) return; if (f.kind === 'calc') void override(f, r); else if (typed(f)) setEditing(String(c.v ?? '')) }}>
                            {c.err ? '#ERROR' : typeof c.v === 'number' ? smart(c.v) : (c.v ?? '')}
                            {!readOnly && hasList(f) && (
                              <span className={'dd' + (isSel ? ' on' : '')} title="Choose from the list (Alt+↓)"
                                onMouseDown={(e) => e.preventDefault()}
                                onClick={(e) => { e.stopPropagation(); setSel({ row: r, col: ci }); setEditing(String(c.v ?? '')) }}>▾</span>
                            )}
                          </td>
                        )
                      })}
                    </tr>
                  )
                })}
                {last < rows.length && <tr style={{ height: (rows.length - last) * ROW_H }} />}
              </tbody>
            </table>
          </div>
          <div className="legend">
            <span><i style={{ background: '#fff' }} />Input</span>
            <span><i style={{ background: 'var(--calc)' }} />Calculated</span>
            <span><i style={{ background: 'var(--override)' }} />Override</span>
            <span><i style={{ background: 'var(--bad-soft)' }} />Error</span>
            <span><i style={{ background: '#fff', boxShadow: 'inset 0 0 0 2px #12b76a' }} />Feeds the selected cell</span>
            <span className="grow" />
            <span>Enter edits · Enter on a calculated cell overrides it · Delete removes an override</span>
          </div>
        </div>
        <aside className="inspector" aria-label="Inspector">
          {selField && selKey !== null && selCell ? (
            <>
              <section>
                <h3>{selField.kind === 'calc' ? 'Calculated value' : selField.kind === 'input' ? 'Input' : selField.kind === 'ref' ? 'Reference' : 'Text'}</h3>
                <div className="muted small">{info?.label} · {selKey}</div>
                <div style={{ fontWeight: 600, marginTop: 4 }}>{selField.label}</div>
                <div className="big">{selCell.err ? <span className="up">#ERROR</span> : typeof selCell.v === 'number' ? smart(selCell.v) : String(selCell.v ?? '–')} <span className="muted small">{unitLabel(selField.unit)}</span></div>
                {selCell.err && <div className="error-box" style={{ marginTop: 8 }}>{selCell.err}</div>}
                {trace.data?.override && (
                  <div className="card" style={{ marginTop: 10, padding: 10, background: 'var(--override)', boxShadow: 'none' }}>
                    <div className="small"><b>Override</b> by {trace.data.override.author}, {when(trace.data.override.set_at)}</div>
                    <div className="small">Calculated value {smart(trace.data.override.calculated)}</div>
                    <div className="small">Reason: {trace.data.override.reason}</div>
                    {!readOnly && <button className="btn small" style={{ marginTop: 6 }} onClick={removeOverride}><Undo2 size={13} />Remove override</button>}
                  </div>
                )}
                {!readOnly && selField.kind === 'calc' && !trace.data?.override && <button className="btn small" style={{ marginTop: 10 }} onClick={() => override()}><Calculator size={13} />Override with a reason</button>}
              </section>
              {selField.kind === 'calc' && trace.data && (
                <section>
                  <h3>How it is calculated</h3>
                  <div className="mono small" style={{ background: '#f9fafb', padding: 8, borderRadius: 6, marginBottom: 8 }}><Formula text={trace.data.rule ?? ''} terms={trace.data.terms} onGo={traceGo} /></div>
                  <TraceTree nodes={trace.data.inputs ?? []} onGo={traceGo} />
                </section>
              )}
              {trace.data && (
                <section>
                  <h3>Used by</h3>
                  {(trace.data.used_by ?? []).length === 0 ? <div className="muted small">No rule reads this field.</div> : (trace.data.used_by ?? []).map((u) => {
                    const [e, f] = u.split('.')
                    return <span key={u} className="chip" onClick={() => traceGo({ entity: e, field: f, key: e === entity ? selKey : null })}>{u}</span>
                  })}
                  <div className="muted small" style={{ marginTop: 6 }}>A change here recalculates {trace.data.affects ?? 0} fields.</div>
                </section>
              )}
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
            </>
          ) : (
            <div className="empty">Select a cell to see how it is calculated.</div>
          )}
        </aside>
      </div>
      {prompt.node}
      {imp && (
        <Modal title={`Import ${info?.label} from ${imp.filename}`} onClose={() => setImp(null)} onOk={runImport} okLabel="Import" okDisabled={!imp.preview}>
          {imp.error && <div className="error-box">{imp.error}</div>}
          <label className="field">How to apply the file
            <select className="input" value={imp.mode} onChange={(e) => void previewImport({ ...imp, mode: e.target.value })}>
              <option value="merge">Update matching keys and add new rows</option>
              <option value="replace">Replace every row of this table with the file</option>
            </select>
          </label>
          {imp.preview && (
            <div className="small">
              <div><b>{imp.preview.rows}</b> rows in the file: <b>{imp.preview.added}</b> new, <b>{imp.preview.updated}</b> updated{imp.mode === 'replace' && <>, <b className="up">{imp.preview.removed}</b> removed</>}.</div>
              {imp.preview.warnings.map((w) => <div key={w} className="muted">{w}</div>)}
            </div>
          )}
          <label className="field">Reason<input className="input" value={imp.reason} onChange={(e) => setImp({ ...imp, reason: e.target.value })} placeholder="For example: mine schedule revision 4 from the client" /></label>
          <div className="small muted">The first row must name the columns, by field name or label, and include Key. Calculated columns are ignored.</div>
        </Modal>
      )}
    </div>
  )
}

const KW = /\b(sum|average|minimum|maximum|count|by|if|if_error|is_error|min|max|abs|sin|cos|round_up|round_down|round|annuity_payment|and|or|not)\b/g
function keywords(text: string, base: number) {
  const parts: ReactNode[] = []
  let last = 0
  for (const m of text.matchAll(KW)) {
    parts.push(text.slice(last, m.index), <span key={base + (m.index ?? 0)} className="kw">{m[0]}</span>)
    last = (m.index ?? 0) + m[0].length
  }
  parts.push(text.slice(last))
  return parts
}

function termTitle(t: FormulaTerm) {
  const where = `${t.entity}${t.key ? `[${t.key}]` : ''}${t.field ? `.${t.field}` : ''}`
  if (t.count !== undefined) return `${t.aggregate ?? 'sum'} of ${t.label} over ${t.count} ${t.entity} rows\n${where}\nClick to open them`
  if (t.error) return `${t.label ?? t.field}: ${t.error}\n${where}`
  const v = typeof t.value === 'number' ? smart(t.value) : (t.value ?? '–')
  return `${t.label ?? t.field} = ${v} ${unitLabel(t.unit ?? '')}\n${where}\nClick to go to this cell`
}

/** A rule with every reference live: hover shows its value, click goes to the cell it comes from. */
function Formula({ text, terms, onGo }: { text: string; terms?: FormulaTerm[]; onGo?: (n: TraceNode) => void }) {
  const [tip, setTip] = useState<{ text: string; x: number; y: number } | null>(null)
  if (!terms?.length) return <>{keywords(text, 0)}</>
  const out: ReactNode[] = []
  let last = 0
  for (const t of [...terms].sort((a, b) => a.start - b.start)) {
    if (t.start < last) continue
    out.push(...keywords(text.slice(last, t.start), last))
    out.push(
      <span key={`t${t.start}`} className={'term' + (t.error ? ' bad' : '')}
        onMouseEnter={(e) => { const r = e.currentTarget.getBoundingClientRect(); setTip({ text: termTitle(t), x: r.left, y: r.bottom + 6 }) }}
        onMouseLeave={() => setTip(null)}
        onClick={(e) => { e.stopPropagation(); setTip(null); onGo?.({ entity: t.entity, field: t.field ?? '', key: t.key ?? null, keys: t.keys }) }}>
        {text.slice(t.start, t.end)}
      </span>,
    )
    last = t.end
  }
  out.push(...keywords(text.slice(last), last))
  return <>{out}{tip && <div className="termtip" style={{ left: Math.min(tip.x, window.innerWidth - 340), top: tip.y }}>{tip.text}</div>}</>
}

function TraceTree({ nodes, onGo }: { nodes: TraceNode[]; onGo: (n: TraceNode) => void }) {
  if (!nodes.length) return <div className="muted small">Reads no other values.</div>
  return (
    <ul className="trace">
      {nodes.map((n, i) => (
        <li key={i}>
          <div className="node" onClick={() => onGo(n)} title={n.rule ?? 'Input'}>
            <span className="nm">{n.label ?? n.field}</span>
            <span className="muted small">{n.entity}{n.key ? `[${n.key}]` : n.count !== undefined ? ` · ${n.count} rows` : ''}</span>
            <span className="vl">{n.error?.startsWith('Missing value') ? <span className="muted">blank</span> : n.error ? <span className="up">#ERROR</span> : n.value !== undefined ? smart(n.value) : ''}</span>
          </div>
          {n.inputs && n.inputs.length > 0 && <TraceTree nodes={n.inputs} onGo={onGo} />}
        </li>
      ))}
    </ul>
  )
}

interface PickItem { key: string; label: string; create?: boolean }
const humanLabel = (n: string) => n.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())

// What a reference or choice cell offers while typing: everything when the cell has just been opened,
// then the items whose key or description contain what has been typed, best matches first.
function pickList(f: FieldInfo, text: string, original: string): PickItem[] | null {
  const keys = f.choices ?? f.options ?? f.suggestions
  if (!keys) return null
  const labels = f.choices ? [] : (f.option_labels ?? [])
  const all = keys.map((k, i) => ({ key: k, label: labels[i] ?? '' }))
  const q = text.trim().toLowerCase()
  if (!q || text === original) {
    const i = all.findIndex((x) => x.key === original)
    return i > 0 ? [all[i], ...all.slice(0, i), ...all.slice(i + 1)] : all
  }
  const starts = all.filter((x) => x.key.toLowerCase().startsWith(q))
  const rest = all.filter((x) => !x.key.toLowerCase().startsWith(q) && (x.key.toLowerCase().includes(q) || x.label.toLowerCase().includes(q)))
  const found: PickItem[] = [...starts, ...rest]
  // A reference that names nothing yet can be created; a fixed list of choices cannot grow.
  if (f.options && !keys.includes(text.trim())) found.push({ key: text.trim(), label: `Create a new ${f.target ?? 'row'} '${text.trim()}'…`, create: true })
  if (f.suggestions && !keys.includes(text.trim())) found.push({ key: text.trim(), label: `Use '${text.trim()}' as a new ${f.label}…`, create: true })
  return found
}

function Picker({ anchor, items, hi, current, target, fixed, onPick }: { anchor: HTMLElement; items: PickItem[]; hi: number; current: string; target: string | null; fixed?: boolean; onPick: (key: string) => void }) {
  const r = anchor.getBoundingClientRect()
  const below = window.innerHeight - r.bottom > 260
  const list = useRef<HTMLDivElement>(null)
  useEffect(() => { list.current?.querySelector('.hi')?.scrollIntoView({ block: 'nearest' }) }, [hi])
  return createPortal(
    <div className="picker" ref={list} style={{ left: r.left, minWidth: Math.max(r.width, 240), ...(below ? { top: r.bottom + 2 } : { bottom: window.innerHeight - r.top + 2 }) }}>
      {<div className="picker-head">{items.filter((x) => !x.create).length ? `${items.filter((x) => !x.create).length} ${target ? `in ${target}` : fixed ? 'allowed' : 'in use'}` : 'No matches'}</div>}
      {items.map((x, i) => (
        <div key={(x.create ? '+' : '') + x.key} className={'picker-item' + (i === hi ? ' hi' : '') + (x.key === current ? ' cur' : '') + (x.create ? ' create' : '')}
          onMouseDown={(e) => { e.preventDefault(); onPick(x.key) }}>
          {x.create ? <span>{x.label}</span> : <><span className="mono">{x.key}</span>{x.label && <span className="muted">{x.label}</span>}</>}
        </div>
      ))}
    </div>,
    document.body,
  )
}
