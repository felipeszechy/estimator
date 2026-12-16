// Ctrl+K: one search box for everything: pages, Model View areas and saved views, tables, fields (by their
// name in the app or in the old spreadsheet), rows by key, and the common commands. "?" lists the shortcuts.
import { Search } from 'lucide-react'
import type { ReactNode } from 'react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api'
import type { Page } from '../state'
import { useApp, useSchema, keep } from '../state'
import { MV_AREAS, presetModelView } from '../pages/ModelView'
import { VIEWS_CHANGED, listViews, openView } from './views'
import { ModelMap } from './ModelMap'

interface Item { kind: string; label: string; hint?: string; words: string; run: () => void }

export function Palette({ pages }: { pages: { id: Page; label: string; icon: ReactNode }[] }) {
  const { go, session, revision, toast } = useApp()
  const schema = useSchema().data
  const [open, setOpen] = useState(false)
  const [help, setHelp] = useState(false)
  const [map, setMap] = useState(false)
  const [q, setQ] = useState('')
  const [at, setAt] = useState(0)
  const [blocks, setBlocks] = useState<string[] | null>(null)
  const list = useRef<HTMLDivElement>(null)
  const project = session?.project?.path
  const [viewsTick, setViewsTick] = useState(0)
  useEffect(() => {
    const on = () => setViewsTick((n) => n + 1)
    window.addEventListener(VIEWS_CHANGED, on)
    return () => window.removeEventListener(VIEWS_CHANGED, on)
  }, [])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null
      const typing = !!t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)
      if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.code === 'KeyK' || e.key.toLowerCase() === 'k')) {
        e.preventDefault(); setHelp(false); setOpen((o) => !o); setQ(''); setAt(0)
      } else if (e.key === '?' && !typing && !document.querySelector('.modal-back')) {
        e.preventDefault(); setHelp(true)
      } else if (e.key === 'F1' && !document.querySelector('.modal-back')) {
        e.preventDefault(); setHelp(true)
      }
    }
    const onMap = () => setMap(true)
    window.addEventListener('keydown', onKey, true)
    window.addEventListener('estimator:open-map', onMap)
    return () => { window.removeEventListener('keydown', onKey, true); window.removeEventListener('estimator:open-map', onMap) }
  }, [])
  // The block keys, read once per change of the model and only when the search is open.
  useEffect(() => { setBlocks(null) }, [revision, project])
  useEffect(() => {
    if (!open || blocks) return
    let live = true
    api.get<{ keys: string[] }>('/api/table-keys/Block').then((k) => live && setBlocks(k.keys)).catch(() => undefined)
    return () => { live = false }
  }, [open, blocks])

  const base = useMemo<Item[]>(() => {
    const out: Item[] = []
    const close = () => setOpen(false)
    for (const p of pages) out.push({ kind: 'Page', label: p.label, words: p.label, run: () => { close(); go(p.id) } })
    for (const a of MV_AREAS) out.push({ kind: 'Model View', label: a.label, words: 'model view ' + a.label, run: () => { close(); presetModelView(a.id, {}); go('mineplan') } })
    for (const v of listViews(project)) out.push({ kind: 'Saved view', label: v.name, hint: v.area, words: 'view ' + v.name, run: () => { close(); openView(v); go('mineplan') } })
    out.push({ kind: 'Command', label: 'Output package (Excel)', hint: 'overview, rates, results by period, fleets, levels, overrides, checks, schedules', words: 'export download excel package report output',
      run: () => { close(); toast('Building the output package…'); void api.download('/api/export/package.xlsx', 'Estimate package.xlsx') } })
    out.push({ kind: 'Command', label: 'Print or save as PDF', hint: 'the Overview page', words: 'print pdf report', run: () => { close(); go('overview'); window.setTimeout(() => window.print(), 600) } })
    out.push({ kind: 'Command', label: 'Model map', hint: 'every table and what it refers to', words: 'map model tables links structure diagram', run: () => { close(); setMap(true) } })
    out.push({ kind: 'Command', label: 'Keyboard shortcuts', hint: '?', words: 'help keys shortcuts', run: () => { close(); setHelp(true) } })
    for (const e of schema ?? []) {
      out.push({ kind: 'Table', label: e.label, hint: `${e.rows.toLocaleString()} rows`, words: `table ${e.label} ${e.name}`, run: () => { close(); go('grid', { entity: e.name }) } })
      for (const f of e.fields) {
        out.push({ kind: 'Field', label: `${f.label}`, hint: e.label + (f.sheet ? ` · spreadsheet ${f.sheet}` : ''), words: `${f.label} ${f.name} ${e.label} ${f.sheet ?? ''}`,
          run: () => { close(); go('grid', { entity: e.name, field: f.name }) } })
      }
    }
    return out
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pages, schema, project, go, toast, viewsTick])

  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const shown = useMemo(() => {
    if (!words.length) return base.filter((x) => x.kind === 'Page' || x.kind === 'Saved view' || x.kind === 'Command')
    const score = (x: Item) => {
      const l = x.label.toLowerCase()
      return (l === q.trim().toLowerCase() ? 0 : l.startsWith(words[0]) ? 1 : 2) + (x.kind === 'Field' ? 0.5 : 0) - (x.kind === 'Saved view' ? 1.5 : 0)
    }
    const hits = base.filter((x) => words.every((w) => x.words.toLowerCase().includes(w))).sort((a, b) => score(a) - score(b)).slice(0, 60)
    const term = q.trim()
    if (term.length >= 2 && blocks) {
      const lower = term.toLowerCase()
      const found = blocks.filter((k) => k.toLowerCase().includes(lower)).slice(0, 8)
      for (const k of found) {
        hits.push({ kind: 'Block', label: k, hint: 'in the Database', words: k, run: () => { setOpen(false); go('grid', { entity: 'Block', key: k }) } })
      }
      hits.push({ kind: 'Model View', label: `Find "${term}" in the Model View`, words: term, run: () => {
        setOpen(false); keep('mv.find', term); keep('mv.scroll', { top: 0, left: 0 }); go('mineplan')
      } })
    }
    return hits
  }, [base, words, q, blocks, go])
  useEffect(() => { setAt(0) }, [q])
  useEffect(() => { list.current?.querySelector('.pal-item.on')?.scrollIntoView({ block: 'nearest' }) }, [at])

  if (map) return <ModelMap onClose={() => setMap(false)} />
  if (help) return <Shortcuts onClose={() => setHelp(false)} />
  if (!open) return null
  return (
    <div className="modal-back pal-back" onMouseDown={(e) => e.target === e.currentTarget && setOpen(false)}>
      <div className="pal" role="dialog" aria-label="Search">
        <label className="pal-search"><Search size={15} className="muted" />
          <input autoFocus placeholder="Go to a page, table, field (or its spreadsheet name), block or command…" value={q} onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') { e.preventDefault(); setOpen(false) }
              else if (e.key === 'ArrowDown') { e.preventDefault(); setAt((a) => Math.min(a + 1, shown.length - 1)) }
              else if (e.key === 'ArrowUp') { e.preventDefault(); setAt((a) => Math.max(a - 1, 0)) }
              else if (e.key === 'Enter') { e.preventDefault(); shown[at]?.run() }
            }} />
        </label>
        <div className="pal-list" ref={list}>
          {shown.map((x, i) => (
            <div key={x.kind + x.label + (x.hint ?? '') + i} className={'pal-item' + (i === at ? ' on' : '')} onMouseEnter={() => setAt(i)} onMouseDown={(e) => { e.preventDefault(); x.run() }}>
              <span className="pal-kind">{x.kind}</span><span className="pal-label">{x.label}</span>{x.hint && <span className="pal-hint">{x.hint}</span>}
            </div>
          ))}
          {!shown.length && <div className="faint small" style={{ padding: 10 }}>Nothing found.</div>}
        </div>
        <div className="pal-foot faint small">↑ ↓ to move · Enter to open · Esc to close · ? for every shortcut</div>
      </div>
    </div>
  )
}

const KEYS: [string, [string, string][]][] = [
  ['Anywhere', [
    ['Ctrl+K', 'Search: pages, tables, fields (also by their spreadsheet name), blocks, saved views and commands'],
    ['?  or  F1', 'This list'],
    ['Ctrl+Z', 'Undo the last change to the model'],
    ['Ctrl+Y  or  Ctrl+Shift+Z', 'Redo'],
    ['Esc', 'Close a window or menu, clear a selection'],
  ]],
  ['Model View and Database grids', [
    ['Arrows, Tab, Enter, Page Up/Down', 'Move between cells'],
    ['Type, or F2', 'Edit the cell in focus; Enter keeps it, Esc drops it'],
    ['Shift+arrows, Shift+click, drag', 'Select a block of cells; the bar shows its count, sum and average'],
    ['Ctrl+A', 'Select every cell shown'],
    ['Ctrl+C  /  Ctrl+V', 'Copy to and paste from Excel'],
    ['Ctrl+Enter', 'Put the value typed into every selected typed cell'],
    ['Delete', 'Clear the selected typed cells or overrides'],
    ['Right-click', 'Charts, trace and the other actions of a row, cell, group or heading'],
  ]],
]

function Shortcuts({ onClose }: { onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.preventDefault(); onClose() } }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal wide" role="dialog" aria-label="Keyboard shortcuts">
        <div className="head">Keyboard shortcuts</div>
        <div className="body">
          {KEYS.map(([g, rows]) => (
            <table className="t keys" key={g}>
              <thead><tr><th colSpan={2}>{g}</th></tr></thead>
              <tbody>{rows.map(([k, d]) => <tr key={k}><td><kbd>{k}</kbd></td><td>{d}</td></tr>)}</tbody>
            </table>
          ))}
        </div>
        <div className="foot"><button className="btn primary" onClick={onClose}>Close</button></div>
      </div>
    </div>
  )
}
