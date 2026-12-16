// Application state. Every change made anywhere bumps the revision, and every page that
// shows calculated values reloads when the revision changes, so nothing on screen is stale.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import type { Dispatch, ReactNode, RefObject, SetStateAction } from 'react'
import { api, ApiError } from './api'
import { money } from './format'
import type { EntityInfo, Session, Summary } from './api'

export type Page = 'settings' | 'overview' | 'grid' | 'mineplan' | 'drillblast' | 'fleets' | 'rates' | 'schedules' | 'checks' | 'versions' | 'sensitivity' | 'audit'
export interface Target { entity: string; key?: string; field?: string }

interface Ctx {
  session: Session | null
  summary: Summary | null
  revision: number
  busy: boolean
  page: Page
  target: Target | null
  go: (p: Page, t?: Target) => void
  /** Back to the page (and cell) shown before the last jump; false when there is nothing to go back to. */
  back: () => boolean
  canBack: boolean
  refresh: () => Promise<void>
  mutate: <T extends object>(fn: () => Promise<T>, okMessage?: string) => Promise<T | null>
  toast: (msg: string, bad?: boolean) => void
}

const AppCtx = createContext<Ctx | null>(null)

// What each page was showing (cell, filters, scroll) when it was left, so coming back, by Back or by the
// menu, shows it exactly as it was. Kept for the open project only.
const kept = new Map<string, unknown>()
let keptFor: string | null = null

/** useState that survives leaving the page: the value comes back when the page is shown again. */
/** Sets a kept value before its page opens: another page can open the Model View on what it points at. */
export const keep = (key: string, value: unknown) => kept.set(key, value)
export function useKept<T>(key: string, init: T | (() => T)): [T, Dispatch<SetStateAction<T>>] {
  const [v, setV] = useState<T>(() => (kept.has(key) ? (kept.get(key) as T) : init instanceof Function ? init() : init))
  kept.set(key, v)
  return [v, setV]
}

/** Keeps the scroll position of a scrolling box and puts it back, once `ready`, when the page is shown again. */
export function useKeptScroll(ref: RefObject<HTMLElement | null>, key: string, ready: boolean): boolean {
  const restored = useRef(false)
  useEffect(() => {
    const el = ref.current
    if (!el || !ready) return
    if (!restored.current) {
      restored.current = true
      const at = kept.get(key) as { top: number; left: number } | undefined
      if (at) { el.scrollTop = at.top; el.scrollLeft = at.left }
    }
    // Read once the scroll has settled: reading the position on every scroll event makes the browser lay out
    // the freshly drawn rows there and then, which on a very large grid costs more than the frame.
    let timer = 0
    const save = () => { window.clearTimeout(timer); timer = window.setTimeout(() => kept.set(key, { top: el.scrollTop, left: el.scrollLeft }), 150) }
    el.addEventListener('scroll', save, { passive: true })
    return () => { el.removeEventListener('scroll', save); window.clearTimeout(timer) }
  }, [ref, key, ready])
  return kept.has(key)
}

function keepFor(path: string | null) {
  if (path !== keptFor) { kept.clear(); keptFor = path }
}

export function useApp(): Ctx {
  const c = useContext(AppCtx)
  if (!c) throw new Error('No app context')
  return c
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null)
  const [summary, setSummary] = useState<Summary | null>(null)
  const [revision, setRevision] = useState(0)
  const [busy, setBusy] = useState(false)
  // The page last used opens again next time.
  const [page, setPage] = useState<Page>(() => (localStorage.getItem('estimator.page') as Page | null) ?? 'overview')
  const [target, setTarget] = useState<Target | null>(null)
  const [toastMsg, setToast] = useState<{ msg: string; bad: boolean } | null>(null)
  const timer = useRef<number | undefined>(undefined)
  const last = useRef<Summary | null>(null)
  last.current = summary

  const toast = useCallback((msg: string, bad = false) => {
    setToast({ msg, bad })
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setToast(null), bad ? 9000 : 3500)
  }, [])

  const refresh = useCallback(async () => {
    try {
      const s = await api.get<Session>('/api/session')
      // Session, summary and revision change together: the page asks for its data once, not twice.
      const sum = s.project ? await api.get<Summary>('/api/summary') : null
      keepFor(s.project?.path ?? null)
      setSession(s)
      setSummary(sum)
      setRevision((r) => r + 1)
    } catch (e) {
      toast(e instanceof ApiError ? e.message : String(e), true)
    }
  }, [toast])

  const mutate = useCallback(async <T extends object>(fn: () => Promise<T>, okMessage?: string) => {
    setBusy(true)
    try {
      const before = last.current?.totals
      const r = await fn()
      const after = 'totals' in r && 'checks' in r ? (r as unknown as Summary) : await api.get<Summary>('/api/summary').catch(() => null)
      setSummary(after)
      const s = await api.get<Session>('/api/session')
      keepFor(s.project?.path ?? null)
      setSession(s)
      setRevision((v) => v + 1)
      // Say what the change did to the price, so its effect is seen without looking for it.
      if (okMessage) toast(okMessage + effect(before, after?.totals, s.project?.currency ?? 'AUD'))
      return r
    } catch (e) {
      toast(e instanceof ApiError ? e.message : String(e), true)
      return null
    } finally {
      setBusy(false)
    }
  }, [toast])

  const here = useRef<{ page: Page; target: Target | null }>({ page, target })
  here.current = { page, target }
  const hist = useRef<{ page: Page; target: Target | null }[]>([])
  const [depth, setDepth] = useState(0)
  const back = useCallback(() => {
    const h = hist.current.pop()
    setDepth(hist.current.length)
    if (!h) return false
    // The page comes back as it was left (see useKept), so it is not sent to the cell it was first opened at.
    setPage(h.page)
    setTarget(null)
    localStorage.setItem('estimator.page', h.page)
    return true
  }, [])
  const go = useCallback((p: Page, t?: Target) => {
    hist.current.push(here.current)
    if (hist.current.length > 50) hist.current.shift()
    setDepth(hist.current.length)
    setPage(p)
    localStorage.setItem('estimator.page', p)
    setTarget(t ?? null)
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  // Tell Estimator this window is still open; it stops itself when the window closes
  useEffect(() => {
    const beat = () => void api.post('/api/heartbeat').catch(() => undefined)
    beat()
    const id = window.setInterval(beat, 10_000)
    return () => window.clearInterval(id)
  }, [])

  return (
    <AppCtx.Provider value={{ session, summary, revision, busy, page, target, go, back, canBack: depth > 0, refresh, mutate, toast }}>
      {children}
      {toastMsg && (
        <div className={'toast' + (toastMsg.bad ? ' bad' : '')} role="status" onClick={() => setToast(null)}>
          {toastMsg.msg}
        </div>
      )}
    </AppCtx.Provider>
  )
}

// Load data and reload whenever anything in the project changes.
/** `keep`: while a new path loads, go on showing what the last one gave (a view changing its columns, not another table). */
export function useData<T>(path: string | null, extra: unknown[] = [], keep = false): { data: T | null; error: string | null; loading: boolean; reload: () => void } {
  const { revision } = useApp()
  // Data is kept with the path it was read from: after the path changes (another table, another cell)
  // nothing from the previous one is shown, while a reload of the same path keeps the old data until the new arrives.
  const [got, setGot] = useState<{ path: string; data: T } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [n, setN] = useState(0)
  useEffect(() => {
    if (!path) return
    let live = true
    setLoading(true)
    api
      .get<T>(path)
      .then((d) => {
        if (live) {
          setGot({ path, data: d })
          setError(null)
        }
      })
      .catch((e) => live && setError(e instanceof ApiError ? e.message : String(e)))
      .finally(() => live && setLoading(false))
    return () => {
      live = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, revision, n, ...extra])
  const data = path !== null && got && (got.path === path || keep) ? got.data : null
  return { data, error: path ? error : null, loading, reload: () => setN((x) => x + 1) }
}

/** ' · Sell +AUD 0.31 m (+0.27%)' when a change moved the sell value; nothing when it did not. */
function effect(before: Record<string, number | null> | undefined, after: Record<string, number | null> | undefined, cur: string): string {
  const a = before?.sell_value
  const b = after?.sell_value
  if (typeof a !== 'number' || typeof b !== 'number') return ''
  const d = b - a
  if (Math.abs(d) < 0.5) return ' · sell value unchanged'
  const pct = a ? ` (${d > 0 ? '+' : ''}${((d / a) * 100).toFixed(2)}%)` : ''
  return ` · sell ${d > 0 ? '+' : '−'}${money(Math.abs(d), cur, true)}${pct}, now ${money(b, cur, true)}`
}

// The tables and fields, read once per change and shared by every part of the page that needs them.
let schemaCache: { revision: string; promise: Promise<EntityInfo[]>; data: EntityInfo[] | null } | null = null
export function useSchema(): { data: EntityInfo[] | null } {
  const { revision: n, session } = useApp()
  const revision = `${session?.project?.path ?? ''}#${n}`
  const [data, setData] = useState<EntityInfo[] | null>(schemaCache?.data ?? null)
  useEffect(() => {
    let live = true
    if (!schemaCache || schemaCache.revision !== revision) {
      const c: NonNullable<typeof schemaCache> = { revision, data: schemaCache?.data ?? null, promise: api.get<EntityInfo[]>('/api/schema') }
      c.promise.then((d) => { c.data = d }).catch(() => { if (schemaCache === c) schemaCache = null })
      schemaCache = c
    }
    schemaCache.promise.then((d) => { if (live) setData(d) }).catch(() => undefined)
    return () => { live = false }
  }, [revision])
  return { data }
}
