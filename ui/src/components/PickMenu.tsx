// A drop-down of check lists, used for every "choose what is shown" menu (columns, filters), so they all work
// the same way: one search box for every list, All / None / Default (or Clear / Invert for a filter) on each
// list acting on the items the search shows, "only" beside each item, and Shift+click to tick a run of items.
import { useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { ChevronDown, Search, X } from 'lucide-react'

export interface PickItem { value: string; label: string; hint?: string }
export interface PickGroup {
  label: string
  items: PickItem[]
  chosen: string[]
  set: (v: string[]) => void
  /** The list the area starts with, for a Default button. */
  defaults?: string[]
}

/** `filter`: nothing ticked means everything passes, so the buttons are Clear and Invert instead of All and None. */
export function PickMenu({ summary, title, groups, filter = false, on = false, className = '' }: {
  summary: ReactNode; title: string; groups: PickGroup[]; filter?: boolean; on?: boolean; className?: string
}) {
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  const last = useRef<{ group: string; index: number } | null>(null)
  const [shift, setShift] = useState(0)
  // Keep the menu inside the window: shift it left when it would run off the right edge.
  useLayoutEffect(() => {
    if (!open || !box.current) return
    const r = box.current.getBoundingClientRect()
    // r.right is already moved left by the current shift: measure from where the menu would be without it.
    const over = r.right + shift - (window.innerWidth - 12)
    const want = Math.max(0, Math.round(over))
    if (want !== shift) setShift(want)
  }, [open, shift])
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean)
  const match = (it: PickItem) => words.every((w) => `${it.label} ${it.value} ${it.hint ?? ''}`.toLowerCase().includes(w))
  const total = groups.reduce((a, g) => a + g.items.filter(match).length, 0)

  return (
    <details className={'fmenu pick' + (on ? ' on' : '') + (className ? ' ' + className : '')} open={open}
      onToggle={(e) => { const o = (e.currentTarget as HTMLDetailsElement).open; setOpen(o); if (!o) { setQ(''); setShift(0) } }}>
      <summary title={title}>{summary}<ChevronDown size={12} /></summary>
      {open && (
        <div className="fmenu-list pick-list" ref={box} style={{ left: shift ? -shift : undefined, width: groups.length > 1 ? 'min(92vw, 780px)' : undefined }}>
          <div className="pick-top">
            <label className="pick-search"><Search size={13} className="muted" />
              <input autoFocus className="input" placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Escape' && q) { e.preventDefault(); e.stopPropagation(); setQ('') } }} />
              {q && <button className="btn small icon" title="Clear the search" onClick={() => setQ('')}><X size={12} /></button>}
            </label>
            <span className="faint small">{words.length ? `${total} found · the buttons act on these` : 'Shift+click ticks a run of items'}</span>
          </div>
          <div className="pick-groups">
            {groups.map((g) => {
              const shown = g.items.filter(match)
              if (!shown.length) return null
              const vis = new Set(shown.map((i) => i.value))
              const toggle = (it: PickItem, i: number, tick: boolean, run: boolean) => {
                const l = last.current
                let vals = [it.value]
                if (run && l && l.group === g.label) {
                  const [a, b] = [Math.min(l.index, i), Math.max(l.index, i)]
                  vals = shown.slice(a, b + 1).map((x) => x.value)
                }
                last.current = { group: g.label, index: i }
                g.set(tick ? [...g.chosen.filter((v) => !vals.includes(v)), ...vals] : g.chosen.filter((v) => !vals.includes(v)))
              }
              return (
                <div key={g.label} className="pick-group">
                  <div className="pick-h">
                    <span>{g.label} <span className="faint">{filter ? (g.chosen.length ? `${g.chosen.length} of ${g.items.length}` : 'all') : `${g.chosen.length}/${g.items.length}`}</span></span>
                    <span className="pick-btns">
                      {filter ? (
                        <>
                          <button disabled={!g.chosen.length} title="Show every value again" onClick={() => g.set([])}>Clear</button>
                          <button title="Tick the values not ticked, untick the rest" onClick={() => g.set(shown.map((i) => i.value).filter((v) => !g.chosen.includes(v)))}>Invert</button>
                          {words.length > 0 && <button title="Tick every value found" onClick={() => g.set([...new Set([...g.chosen, ...vis])])}>Tick found</button>}
                        </>
                      ) : (
                        <>
                          <button title={words.length ? 'Tick every item found' : 'Tick every item'} onClick={() => g.set([...g.chosen.filter((v) => !vis.has(v)), ...shown.map((i) => i.value)])}>All</button>
                          <button title={words.length ? 'Untick every item found' : 'Untick every item'} onClick={() => g.set(g.chosen.filter((v) => !vis.has(v)))}>None</button>
                          {g.defaults && <button title="Back to the items this area starts with" onClick={() => g.set(g.defaults!)}>Default</button>}
                        </>
                      )}
                    </span>
                  </div>
                  {shown.map((it, i) => (
                    <div key={it.value} className="pick-item">
                      <label title={it.hint}>
                        <input type="checkbox" checked={g.chosen.includes(it.value)}
                          // No preventDefault here: on a checkbox it makes the browser undo the tick after React has drawn it,
                          // so the tick and the filter could disagree. The list itself is the truth; the box is redrawn from it.
                          onClick={(e) => toggle(it, i, !g.chosen.includes(it.value), e.shiftKey)} onChange={() => undefined} />
                        <span>{it.label}</span>
                      </label>
                      <button className="pick-only" title="Tick only this one" onClick={() => { last.current = { group: g.label, index: i }; g.set([it.value]) }}>only</button>
                    </div>
                  ))}
                </div>
              )
            })}
            {total === 0 && <div className="muted small">Nothing matches “{q}”.</div>}
          </div>
        </div>
      )}
    </details>
  )
}
