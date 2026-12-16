// Local API client. The session token arrives in the address fragment and stays in this tab.

const fromHash = new URLSearchParams(location.hash.replace(/^#/, '')).get('token')
if (fromHash) {
  sessionStorage.setItem('estimator-token', fromHash)
  history.replaceState(null, '', location.pathname)
}
const token = () => sessionStorage.getItem('estimator-token') ?? ''

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: { 'content-type': 'application/json', 'x-estimator-token': token() },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) {
    let msg = res.statusText
    try {
      const j = await res.json()
      msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail)
    } catch {
      /* keep status text */
    }
    throw new ApiError(res.status, msg)
  }
  return res.json() as Promise<T>
}

export const api = {
  get: <T = Record<string, unknown>>(p: string) => call<T>('GET', p),
  post: <T = Record<string, unknown>>(p: string, b?: unknown) => call<T>('POST', p, b ?? {}),
  put: <T = Record<string, unknown>>(p: string, b?: unknown) => call<T>('PUT', p, b ?? {}),
  /** A binary answer (the Model View's columns of numbers), as raw bytes. */
  async bin(path: string): Promise<ArrayBuffer> {
    const res = await fetch(path, { headers: { 'x-estimator-token': token() } })
    if (!res.ok) throw new ApiError(res.status, res.statusText)
    return res.arrayBuffer()
  },
  async download(path: string, fallbackName: string) {
    const res = await fetch(path, { headers: { 'x-estimator-token': token() } })
    if (!res.ok) throw new ApiError(res.status, res.statusText)
    const cd = res.headers.get('content-disposition') ?? ''
    const name = /filename="([^"]+)"/.exec(cd)?.[1] ?? fallbackName
    const url = URL.createObjectURL(await res.blob())
    const a = document.createElement('a')
    a.href = url
    a.download = name
    a.click()
    URL.revokeObjectURL(url)
  },
}

// Types returned by the API
export interface ProjectInfo {
  path: string
  name: string
  client: string
  currency: string
  read_only: boolean
  safety?: FileSafety
  author: string
  versions: number
  note: string
  created_at?: string
  created_by?: string
  calendar?: { start: string; first_number: number; segments: { granularity: string; periods: number; phase: string }[] }
}
export interface FileSafety {
  sync: string
  conflicts: string[]
  backup_folder: string
  backups: number
  last_backup: string | null
  advice: string
  copies?: { file: string; name: string; at: string; size: number }[]
}

export interface Session {
  app_version: string
  author: string
  rules: number
  project: ProjectInfo | null
}
export interface FieldInfo {
  name: string
  label: string
  unit: string
  kind: 'input' | 'calc' | 'ref' | 'text'
  target: string | null
  choices: string[] | null
  derived: boolean
  options: string[] | null
  option_labels?: string[] | null
  option_label_field?: string | null
  suggestions?: string[] | null
  help?: string
  /** Where the field lives in the legacy spreadsheet, when known. */
  sheet?: string | null
  used_by?: string[]
  rule: string | null
  source: string | null
}
export interface EntityInfo {
  name: string
  label: string
  singleton: boolean
  generated: boolean
  rows: number
  fields: FieldInfo[]
}
export interface Column {
  values: (number | string | null)[]
  errors: Record<string, string>
  overrides?: Record<string, { reason: string; author: string; set_at: string }>
}
export interface TableData {
  entity: string
  total_rows: number
  offset: number
  keys: string[]
  columns: Record<string, Column>
  current: boolean
}
export interface Summary {
  totals: Record<string, number | null>
  periods: Record<string, Record<string, number | null>>
  rates: Record<string, RateResult>
  coverage: Record<string, { total: number; unrecovered: number; recovered_twice: number }>
  current: boolean
  checks: { passed: number; failed_blocking: number; warnings: number; can_issue: boolean }
  elements?: Elements | null
  history?: { undo: string | null; redo: string | null }
  elapsed_ms?: number
}
export interface Elements {
  areas: { id: string; label: string }[]
  rows: { element: string; label: string; cells: Record<string, number>; total: number; kind: string }[]
  wet_mass: number | null
  volume: number | null
  depreciation: number | null
}
export interface RateResult {
  description: string
  unit: string
  quantity: number | null
  cost_rate: number | null
  sell_rate: number | null
  amount: number | null
  error: string
}
export interface CheckResult {
  code: string
  title: string
  severity: 'Blocking' | 'Warning' | 'Information'
  passed: boolean
  detail: string
  links: string[] | null
  blocks?: string[] | null
  area?: string
  pending?: boolean
}
export interface TraceNode {
  entity: string
  field: string
  key: string | null
  label?: string
  unit?: string
  value?: number | null
  error?: string | null
  kind?: string
  rule?: string
  inputs?: TraceNode[]
  keys?: string[]
  count?: number
  override?: { value: number; reason: string; author: string; set_at: string; calculated: number }
  used_by?: string[]
  affects?: number
  terms?: FormulaTerm[]
}
export interface FormulaTerm {
  start: number
  end: number
  entity: string
  field: string | null
  key?: string | null
  keys?: string[]
  count?: number
  aggregate?: string
  label?: string
  unit?: string
  kind?: string
  value?: number | string | null
  error?: string | null
}
export interface Version {
  number: number
  label: string
  status: 'Draft' | 'In Review' | 'Issued'
  created_at: string
  author: string
  note: string
  content_hash: string
  issued_at: string | null
  issued_by: string | null
}
export interface AuditEntry {
  id: number
  at: string
  author: string
  action: string
  entity: string
  field: string
  key: string
  old: string | null
  new: string | null
  reason: string
}
