// Application state. Every change made anywhere bumps the revision, and every page that
// shows calculated values reloads when the revision changes, so nothing on screen is stale.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { api, ApiError } from './api'
import type { Session, Summary } from './api'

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
  refresh: () => Promise<void>
  mutate: <T extends object>(fn: () => Promise<T>, okMessage?: string) => Promise<T | null>
  toast: (msg: string, bad?: boolean) => void
}

const AppCtx = createContext<Ctx | null>(null)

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
  const [page, setPage] = useState<Page>('overview')
  const [target, setTarget] = useState<Target | null>(null)
  const [toastMsg, setToast] = useState<{ msg: string; bad: boolean } | null>(null)
  const timer = useRef<number | undefined>(undefined)

  const toast = useCallback((msg: string, bad = false) => {
    setToast({ msg, bad })
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setToast(null), bad ? 9000 : 3500)
  }, [])

  const refresh = useCallback(async () => {
    try {
      const s = await api.get<Session>('/api/session')
      setSession(s)
      setSummary(s.project ? await api.get<Summary>('/api/summary') : null)
      setRevision((r) => r + 1)
    } catch (e) {
      toast(e instanceof ApiError ? e.message : String(e), true)
    }
  }, [toast])

  const mutate = useCallback(async <T extends object>(fn: () => Promise<T>, okMessage?: string) => {
    setBusy(true)
    try {
      const r = await fn()
      if ('totals' in r && 'checks' in r) setSummary(r as unknown as Summary)
      else setSummary(await api.get<Summary>('/api/summary').catch(() => null))
      const s = await api.get<Session>('/api/session')
      setSession(s)
      setRevision((v) => v + 1)
      if (okMessage) toast(okMessage)
      return r
    } catch (e) {
      toast(e instanceof ApiError ? e.message : String(e), true)
      return null
    } finally {
      setBusy(false)
    }
  }, [toast])

  const go = useCallback((p: Page, t?: Target) => {
    setPage(p)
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
    <AppCtx.Provider value={{ session, summary, revision, busy, page, target, go, refresh, mutate, toast }}>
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
export function useData<T>(path: string | null, extra: unknown[] = []): { data: T | null; error: string | null; loading: boolean; reload: () => void } {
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
  const data = path !== null && got?.path === path ? got.data : null
  return { data, error: path ? error : null, loading, reload: () => setN((x) => x + 1) }
}
