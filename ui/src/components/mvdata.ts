// The Model View's data, read as columns of numbers in binary (see build_mine_plan_binary on the server), so a
// model of tens of thousands of items and a hundred periods loads in a fraction of a second.
import { useEffect, useState } from 'react'
import { api, ApiError } from '../api'
import { useApp } from '../state'

export interface Field { field: string; label: string; unit: string; input: boolean }
export interface Attribute { name: string; label: string; level: boolean; used: boolean; values: string[] }
export interface Period { key: string; label: string; phase: string; number: number }
export interface FleetTime { fleet: string; name: string; rows: (Field & { values: (number | null)[]; keys: (string | null)[] })[] }
/** One schedule item. `values` is its schedule by period column (0 where nothing is scheduled). */
export interface Row {
  i: number
  key: string
  attrs: Record<string, string>
  values: Float64Array
  errors: number[]
  /** Fleets the item is scheduled with when a schedule row names another than its own. */
  fleets: string[]
  /** The block the row is: its own key, or the block of a row for another fleet ("block|fleet"). */
  block: string
  /** For a block's row for another fleet than its own: that fleet. */
  via?: string
}
export interface MvData {
  n: number
  measure: Field
  measures: Field[]
  block_fields: Field[]
  fleet_fields: string[]
  fleet_capable: string[]
  available_block_fields: Field[]
  attributes: Attribute[]
  periods: Period[]
  time_based: (Field & { values: (number | null)[]; from_items?: string })[]
  fleets: { key: string; name: string }[]
  fleet_time: FleetTime[]
  available_time_fields: Field[]
  rows: Row[]
  byKey: Map<string, Row>
  /** A physical or calculation of every item (NaN where blank or in error). */
  col: (field: string) => Float64Array | undefined
  /** The same calculation with one fleet, by fleet key. */
  fleetCol: (field: string, fleet: string) => Float64Array | undefined
  /** Schedule rows behind a cell: how many, and the position of the first one in the Block Quantity table. */
  count: (r: Row, c: number) => number
  firstRow: (r: Row, c: number) => number
  /** A period total worked out again from the items given (by row number), when the data carries the schedule
   *  rows' own figures for it (asked for with item_time=1); undefined otherwise. */
  itemTime: (field: string, rows: Uint8Array) => Float64Array | undefined
}

interface Buf { offset: number; type: string; length: number }
const TYPES: Record<string, (b: ArrayBuffer, o: number, n: number) => ArrayLike<number>> = {
  float64: (b, o, n) => new Float64Array(b, o, n),
  int32: (b, o, n) => new Int32Array(b, o, n),
  uint8: (b, o, n) => new Uint8Array(b, o, n),
}

// What only changes with the rows: kept from the last read, so after an edit only the numbers come again.
interface Static { tag: string; keys: string[]; attributes: Attribute[]; periods: Period[]; multi: Record<string, string[]>; split: [number, string][]; sr: Int32Array; sc: Int32Array; sq: Int32Array; codes: Int32Array[] }
let lastStatic: Static | null = null
export const staticTag = () => lastStatic?.tag ?? ''
class StaleStatic extends Error {}

export function decode(buf: ArrayBuffer): MvData {
  const dv = new DataView(buf)
  const magic = String.fromCharCode(dv.getUint8(0), dv.getUint8(1), dv.getUint8(2), dv.getUint8(3))
  if (magic !== 'MV01') throw new Error('Unexpected Model View data')
  const hlen = dv.getUint32(4, true)
  const head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 8, hlen)))
  const base = 8 + hlen
  const bufs: Record<string, Buf> = head.buffers
  const get = <T extends ArrayLike<number>>(name: string): T | undefined => {
    const b = bufs[name]
    return b ? (TYPES[b.type](buf, base + b.offset, b.length) as T) : undefined
  }
  let st: Static
  if (head.same && lastStatic && lastStatic.tag === head.static) {
    st = lastStatic
    head.keys = st.keys; head.periods = st.periods; head.multi_fleet = st.multi; head.attributes = st.attributes; head.split = st.split
  } else if (head.same) {
    throw new StaleStatic()
  } else {
    st = { tag: head.static, keys: head.keys, attributes: head.attributes, periods: head.periods, multi: head.multi_fleet ?? {}, split: head.split ?? [],
      sr: get<Int32Array>('s:row')!, sc: get<Int32Array>('s:col')!, sq: get<Int32Array>('s:bq')!,
      codes: (head.attributes as Attribute[]).map((a) => get<Int32Array>(`attr:${a.name}`)!) }
    lastStatic = st
  }
  const n: number = head.n
  const P: number = head.periods.length
  const dense = new Float64Array(n * P)
  const cnt = new Uint8Array(n * P)
  const first = new Int32Array(n * P).fill(-1)
  const { sr, sc, sq } = st
  const sv = get<Float64Array>('s:val')!, se = get<Uint8Array>('s:err')!
  const errs = new Map<number, number[]>()
  for (let j = 0; j < sr.length; j++) {
    const k = sr[j] * P + sc[j]
    dense[k] += sv[j]
    if (cnt[k] < 255) cnt[k]++
    if (first[k] < 0) first[k] = sq[j]
    if (se[j]) { const l = errs.get(sr[j]) ?? []; l.push(sc[j]); errs.set(sr[j], l) }
  }
  const attrs: Attribute[] = head.attributes
  const codes = st.codes
  const keys: string[] = head.keys
  const multi: Record<string, string[]> = head.multi_fleet ?? {}
  const split: [number, string][] = head.split ?? []
  const nBlocks = n - split.length
  const rows: Row[] = new Array(n)
  const byKey = new Map<string, Row>()
  for (let i = 0; i < n; i++) {
    const at: Record<string, string> = {}
    for (let a = 0; a < attrs.length; a++) at[attrs[a].name] = attrs[a].values[codes[a][i]]
    const sp = i >= nBlocks ? split[i - nBlocks] : null
    const r: Row = { i, key: keys[i], attrs: at, values: dense.subarray(i * P, i * P + P), errors: errs.get(i) ?? [], fleets: multi[i] ?? (at.fleet ? [at.fleet] : []),
      block: sp ? keys[sp[0]] : keys[i], via: sp ? sp[1] : undefined }
    rows[i] = r
    byKey.set(r.key, r)
  }
  const fleetIdx = new Map<string, number>((head.fleets as { key: string }[]).map((f, k) => [f.key, k]))
  return {
    ...head, rows, byKey,
    col: (f: string) => get<Float64Array>(`f:${f}`),
    fleetCol: (f: string, fleet: string) => { const k = fleetIdx.get(fleet); return k === undefined ? undefined : get<Float64Array>(`ff:${f}:${k}`) },
    count: (r: Row, c: number) => cnt[r.i * P + c],
    firstRow: (r: Row, c: number) => first[r.i * P + c],
    itemTime: (field: string, keep: Uint8Array) => {
      const t = get<Float64Array>(`t:${field}`)
      if (!t) return undefined
      const out = new Float64Array(P)
      for (let j = 0; j < sr.length; j++) if (keep[sr[j]]) out[sc[j]] += t[j]
      return out
    },
  }
}

/** Load the Model View's data, and again whenever anything in the project changes; the last data stays on screen
 *  while new data loads, so the grid never blanks. */
export function useMvData(path: string): { data: MvData | null; error: string | null } {
  const { revision } = useApp()
  const [data, setData] = useState<MvData | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let live = true
    const tag = staticTag()
    api.bin(tag ? `${path}&have=${tag}` : path).then((b) => {
      try { return decode(b) } catch (e) { if (e instanceof StaleStatic) return api.bin(path).then(decode); throw e }
    }).then((d) => { if (live) { setData(d); setError(null) } })
      .catch((e) => live && setError(e instanceof ApiError ? e.message : String(e)))
    return () => { live = false }
  }, [path, revision])
  return { data, error }
}

// Keys of Block Quantity rows by position, asked for once and kept.
const keyCache = new Map<string, string>()
export async function rowKey(entity: string, index: number): Promise<string | null> {
  const ck = `${entity}#${index}`
  if (keyCache.has(ck)) return keyCache.get(ck)!
  const [k] = await api.get<(string | null)[]>(`/api/row-keys?entity=${entity}&index=${index}`)
  if (k) keyCache.set(ck, k)
  return k
}
export const clearKeys = () => keyCache.clear()
