import { BarChart3, Search, ChevronsLeft, ChevronsRight, Redo2, Undo2, Bomb, CalendarRange, Layers, Settings2, ClipboardCheck, DollarSign, GitCompare, History, LayoutDashboard, Mountain, Table2, Truck, X } from 'lucide-react'
import type { ReactNode } from 'react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api'
import { money } from './format'
import type { Page } from './state'
import { useApp } from './state'
import { Start } from './pages/Start'
import { Overview } from './pages/Overview'
import { ModelGrid } from './pages/ModelGrid'
import { Fleets } from './pages/Fleets'
import { Rates } from './pages/Rates'
import { Checks } from './pages/Checks'
import { Versions } from './pages/Versions'
import { Sensitivity } from './pages/Sensitivity'
import { Audit } from './pages/Audit'
import { Settings } from './pages/Settings'
import { Schedules } from './pages/Schedules'
import { ModelView } from './pages/ModelView'
import { TipLayer } from './components/Tips'
import { Palette } from './components/Palette'
import { DrillBlast } from './pages/DrillBlast'

// Simple mode keeps the menu to the pages for building and reading an estimate; the rest stay one Ctrl+K away.
const ADVANCED = new Set<Page>(['grid', 'sensitivity', 'audit'])

const PAGES: { id: Page; label: string; icon: ReactNode; group: string }[] = [
  { id: 'overview', label: 'Overview', icon: <LayoutDashboard size={17} />, group: 'Estimate' },
  { id: 'settings', label: 'Project and Calendar', icon: <Settings2 size={17} />, group: 'Estimate' },
  { id: 'mineplan', label: 'Model View', icon: <Layers size={17} />, group: 'Estimate' },
  { id: 'grid', label: 'Database', icon: <Table2 size={17} />, group: 'Estimate' },
  { id: 'drillblast', label: 'Drill and Blast', icon: <Bomb size={17} />, group: 'Estimate' },
  { id: 'fleets', label: 'Fleets', icon: <Truck size={17} />, group: 'Estimate' },
  { id: 'schedules', label: 'Schedules', icon: <CalendarRange size={17} />, group: 'Estimate' },
  { id: 'rates', label: 'Rate Builder', icon: <DollarSign size={17} />, group: 'Estimate' },
  { id: 'checks', label: 'Checks', icon: <ClipboardCheck size={17} />, group: 'Review' },
  { id: 'sensitivity', label: 'Sensitivity', icon: <BarChart3 size={17} />, group: 'Review' },
  { id: 'versions', label: 'Versions', icon: <GitCompare size={17} />, group: 'Review' },
  { id: 'audit', label: 'Audit Trail', icon: <History size={17} />, group: 'Review' },
]

export function App() {
  const { session, summary, page, go, busy, mutate, toast } = useApp()
  const readOnly = session?.project?.read_only ?? true
  const waiting = useRef<boolean | null>(null)
  // The menu folds to icons to give the pages the width; remembered between sessions.
  const [folded, setFolded] = useState(() => localStorage.getItem('estimator.nav') === 'folded')
  const [simple, setSimple] = useState(() => localStorage.getItem('estimator.simple') === '1')
  const toggleSimple = () => setSimple((v) => { localStorage.setItem('estimator.simple', v ? '0' : '1'); return !v })
  const fold = () => setFolded((f) => { localStorage.setItem('estimator.nav', f ? 'open' : 'folded'); return !f })
  const undo = useCallback((redo: boolean) => {
    const label = redo ? summary?.history?.redo : summary?.history?.undo
    if (readOnly) return
    // Pressed while the last change is still recalculating: run it as soon as that finishes.
    if (busy) { waiting.current = redo; return }
    if (!label) { toast(redo ? 'Nothing to redo: redo follows an undo, and a new change clears it' : 'Nothing to undo since the project was opened', true); return }
    void mutate(() => api.post(redo ? '/api/redo' : '/api/undo'), `${redo ? 'Redone' : 'Undone'}: ${label}`)
  }, [summary, readOnly, busy, mutate, toast])
  useEffect(() => {
    if (busy || waiting.current === null) return
    const redo = waiting.current
    waiting.current = null
    undo(redo)
  }, [busy, undo])
  // Ctrl+Z and Ctrl+Y (or Ctrl+Shift+Z) undo and redo changes to the model from any page, as in Excel.
  // Inside a text box they keep their usual meaning for the text being typed.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey) return
      const t = e.target as HTMLElement | null
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT' || t.isContentEditable)) return
      if (document.querySelector('.modal-back')) return
      // By physical key as well as by letter, so it works whatever the keyboard layout.
      const k = e.code === 'KeyZ' ? 'z' : e.code === 'KeyY' ? 'y' : e.key.toLowerCase()
      if (k === 'z' && !e.shiftKey) { e.preventDefault(); undo(false) }
      else if (k === 'y' || (k === 'z' && e.shiftKey)) { e.preventDefault(); undo(true) }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [undo])
  if (!session) return <div className="empty">Starting Estimator…</div>
  const p = session.project
  if (!p) return <Start />
  const ck = summary?.checks
  const current = summary?.current ?? false
  let lastGroup = ''
  return (
    <div className="shell">
      <TipLayer />
      <Palette pages={PAGES} />
      <nav className={'nav' + (folded ? ' folded' : '')} aria-label="Main">
        <div className="brand"><Mountain size={22} color="#F59E0B" /><span>Estimator</span>
          <button className="fold" onClick={fold} title={folded ? 'Show the menu names' : 'Fold the menu to icons, to give the page more width'}>{folded ? <ChevronsRight size={15} /> : <ChevronsLeft size={15} />}</button>
        </div>
        {PAGES.filter((x) => !simple || !ADVANCED.has(x.id) || page === x.id).map((x) => {
          const head = x.group !== lastGroup ? <><div className="section">{x.group}</div>{lastGroup && <div className="section-line" />}</> : null
          lastGroup = x.group
          return (
            <div key={x.id}>
              {head}
              <button className={page === x.id ? 'active' : ''} onClick={() => go(x.id)} title={x.label}>
                {x.icon}<span>{x.label}</span>
                {x.id === 'checks' && ck && (ck.failed_blocking ? <span className="badge bad">{ck.failed_blocking}</span> : ck.warnings ? <span className="badge warn">{ck.warnings}</span> : <span className="badge ok">OK</span>)}
              </button>
            </div>
          )
        })}
        <div className="foot">
          <b>{p.versions} {p.versions === 1 ? 'version' : 'versions'} saved</b>
          <div>{p.read_only ? 'Open read-only' : `Open by ${p.author}`}</div>
          <div style={{ opacity: 0.7 }}>Estimator {session.app_version} · {session.rules} rules</div>
          <label className="simple-toggle" title="Simple mode hides Database, Sensitivity and Audit Trail from the menu; Ctrl+K still opens them">
            <input type="checkbox" checked={simple} onChange={toggleSimple} /> Simple menu</label>
        </div>
      </nav>
      <div className="main">
        <header className="topbar">
          <h1>{p.name}</h1>
          <span className="sub">{p.client}</span>
          {p.read_only && <span className="badge warn">Read-only</span>}
          {p.safety?.sync && <span className="badge click" title={p.safety.advice + ' Automatic copies are kept on this computer (Project and Calendar, File safety).'} onClick={() => go('settings')}>{p.safety.sync}</span>}
          {!!p.safety?.conflicts.length && (
            <span className="badge bad click" title={`${p.safety.sync || 'A sync service'} made ${p.safety.conflicts.length === 1 ? 'a conflicted copy' : 'conflicted copies'} of this project: ${p.safety.conflicts.join(', ')}. Two computers changed it at once; check which holds the work you want.`}
              onClick={() => go('settings')}>{p.safety.conflicts.length} conflicted {p.safety.conflicts.length === 1 ? 'copy' : 'copies'}</span>
          )}
          <span className="spacer" />
          <button className="btn small search-btn" title="Search pages, tables, fields (also by spreadsheet name), blocks, saved views and commands. Press ? for every shortcut." onClick={() => window.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', code: 'KeyK', ctrlKey: true }))}><Search size={13} />Search<kbd>Ctrl K</kbd></button>
          <span className="row small muted" title="Every value shown reflects every input and override">
            <span className={'status-dot' + (busy || !current ? ' busy' : '')} />
            {busy ? 'Recalculating' : current ? 'All values current' : 'Recalculating'}
            {summary?.elapsed_ms !== undefined && !busy && <span className="faint">· {summary.elapsed_ms} ms</span>}
          </span>
          <span className="badge">{money(summary?.totals.sell_value, p.currency, true)} sell</span>
          {ck && (ck.can_issue ? <span className="badge ok">Ready to issue</span> : <span className="badge bad">Not ready to issue</span>)}
          {!p.read_only && (
            <>
              <button className="btn small icon" title={summary?.history?.undo ? `Undo ${summary.history.undo} (Ctrl+Z)` : 'Nothing to undo'} disabled={!summary?.history?.undo || busy} onClick={() => undo(false)}><Undo2 size={14} /></button>
              <button className="btn small icon" title={summary?.history?.redo ? `Redo ${summary.history.redo} (Ctrl+Y)` : 'Nothing to redo'} disabled={!summary?.history?.redo || busy} onClick={() => undo(true)}><Redo2 size={14} /></button>
            </>
          )}
          <button className="btn small" title="Close project" onClick={() => mutate(() => api.post('/api/project/close'))}><X size={14} />Close</button>
        </header>
        <PageView page={page} />
      </div>
    </div>
  )
}

function PageView({ page }: { page: Page }) {
  switch (page) {
    case 'overview': return <Overview />
    case 'grid': return <ModelGrid />
    case 'fleets': return <Fleets />
    case 'mineplan': return <ModelView />
    case 'drillblast': return <DrillBlast />
    case 'schedules': return <Schedules />
    case 'rates': return <Rates />
    case 'checks': return <Checks />
    case 'versions': return <Versions />
    case 'sensitivity': return <Sensitivity />
    case 'audit': return <Audit />
    case 'settings': return <Settings />
  }
}
