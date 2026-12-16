// A table of the Database view read a page at a time: the keys of every row first (to find, jump and select),
// then the values of the rows in the window only. A table of 100,000 rows opens as quickly as one of 100.
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError } from '../api'
import type { Column } from '../api'
import { useApp } from '../state'

export const PAGE = 400
export interface Page { offset: number; keys: string[]; columns: Record<string, Column> }
export interface TableKeys { entity: string; total_rows: number; keys: string[]; current: boolean }
interface Got { entity: string; revision: number; pages: Map<number, Page> }

export function usePagedTable(entity: string) {
  const { revision } = useApp()
  const [keys, setKeys] = useState<TableKeys | null>(null)
  const [error, setError] = useState<string | null>(null)
  // Pages of this revision, and of the one before while they are read again, so nothing blinks after an edit.
  const fresh = useRef<Got>({ entity, revision, pages: new Map() })
  const old = useRef<Got | null>(null)
  const asked = useRef(new Map<number, Promise<void>>())
  const [, setTick] = useState(0)

  useEffect(() => {
    let live = true
    if (fresh.current.entity !== entity || fresh.current.revision !== revision) {
      old.current = fresh.current.entity === entity ? fresh.current : null
      fresh.current = { entity, revision, pages: new Map() }
      asked.current = new Map()
    }
    api.get<TableKeys>(`/api/table-keys/${entity}`)
      .then((k) => { if (live) { setKeys(k); setError(null) } })
      .catch((e) => live && setError(e instanceof ApiError ? e.message : String(e)))
    return () => { live = false }
  }, [entity, revision])

  const fetchPages = useCallback((first: number, count: number): Promise<void> => {
    const got = fresh.current
    const p = api.get<{ offset: number; keys: string[]; columns: Record<string, Column> }>(`/api/table/${got.entity}?offset=${first * PAGE}&limit=${count * PAGE}`)
      .then((d) => {
        if (fresh.current !== got) return
        for (let i = 0; i < count; i++) {
          const off = (first + i) * PAGE
          const a = off - d.offset
          if (a >= d.keys.length) break
          const cols: Record<string, Column> = {}
          for (const [name, c] of Object.entries(d.columns)) {
            const errors: Record<string, string> = {}
            for (const [j, msg] of Object.entries(c.errors)) { const n = Number(j) - a; if (n >= 0 && n < PAGE) errors[String(n)] = msg }
            cols[name] = { values: c.values.slice(a, a + PAGE), errors, overrides: c.overrides }
          }
          got.pages.set(first + i, { offset: off, keys: d.keys.slice(a, a + PAGE), columns: cols })
        }
        setTick((t) => t + 1)
      })
      .catch((e) => { if (fresh.current === got) setError(e instanceof ApiError ? e.message : String(e)) })
    for (let i = 0; i < count; i++) asked.current.set(first + i, p)
    return p
  }, [])

  // Read the pages that hold these rows, in runs of pages read together.
  const need = useCallback((rows: number[], chunk = 4): Promise<void> => {
    const want = [...new Set(rows.map((r) => Math.floor(r / PAGE)))].filter((p) => !asked.current.has(p)).sort((a, b) => a - b)
    const waits: Promise<void>[] = rows.map((r) => asked.current.get(Math.floor(r / PAGE))).filter((x): x is Promise<void> => !!x)
    let i = 0
    while (i < want.length) {
      let n = 1
      while (i + n < want.length && want[i + n] === want[i] + n && n < chunk) n++
      waits.push(fetchPages(want[i], n))
      i += n
    }
    return Promise.all(waits).then(() => undefined)
  }, [fetchPages])

  // The page and place of a row: from this revision, else the last one while it is read again.
  const at = (row: number): { page: Page; j: number } | null => {
    const p = Math.floor(row / PAGE)
    const page = fresh.current.entity === entity ? fresh.current.pages.get(p) ?? (old.current?.entity === entity ? old.current.pages.get(p) : undefined) : undefined
    return page ? { page, j: row - page.offset } : null
  }
  const loaded = (rows: number[]) => rows.every((r) => fresh.current.pages.has(Math.floor(r / PAGE)))
  const data = keys && keys.entity === entity ? keys : null
  return { data, error, at, need, loaded }
}
