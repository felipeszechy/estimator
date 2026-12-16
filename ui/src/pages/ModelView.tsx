// Model View: the estimate laid out as the engineer sees it, in one grid.
//
//   Item | Schedule by period (volume, tonnes, hours, cost...) | Item physicals (inputs) | Physical base calculations
//        | Time-based calculations by period (under the same period columns)
//
// One row per schedule item (a block: bench, material, weathering...). The schedule moves the physical base
// to the time base and back. Every value is read from the same tables as the Database view, and a change typed
// here recalculates everything.
import { BarChart3, Bookmark, ChevronDown, ChevronRight, ChevronsDownUp, ChevronsUpDown, Columns3, Copy, Filter, Sigma, Trash2, X } from 'lucide-react'
import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import type { KeyboardEvent as ReactKey, ReactNode } from 'react'
import { api } from '../api'
import { fieldTip, useFields } from '../components/Tips'
import type { AuditTarget } from '../components/AuditPanel'
import { CellAudit, SidePanel, useAuditor } from '../components/AuditPanel'
import { ScheduleImport } from '../components/ScheduleImport'
import { PickMenu } from '../components/PickMenu'
import type { ChartSpec } from '../components/QuickChart'
import { QuickChart } from '../components/QuickChart'
import { usePrompt } from '../components/ui'
import { num, smart, unitLabel } from '../format'
import { keep, useApp, useKept, useKeptScroll } from '../state'
import type { MvView } from '../components/views'
import { APPLY_VIEW, VIEWS_CHANGED, listViews, openView, saveViews } from '../components/views'
import type { Field, FleetTime, Row } from '../components/mvdata'
import { clearKeys, decode, rowKey, useMvData } from '../components/mvdata'

// A physical column: a field of the item, or, side by side, the same calculation for one fleet.
interface Col extends Field { id: string; fleet?: string }

// Areas of the estimate: each one is the same grid with the schedule measure, physicals, calculations and
// time-based rows that matter for it, so the whole model never has to be read at once.
interface Area { id: string; label: string; short?: string; measure: string; groupBy: string[]; inputs: string[]; calcs: string[]; time: string[] }
const HAUL_IN = ['loaded_haul_distance', 'unloaded_haul_distance', 'ramp_distance', 'loaded_travel_time', 'unloaded_travel_time', 'other_cycle_time']
const AREAS: Area[] = [
  { id: 'overview', label: 'Overview', measure: 'volume', groupBy: ['bench'], inputs: [...HAUL_IN, 'blast_share', 'dry_density', 'moisture', 'dilution', 'recovery', 'source_volume'],
    calcs: ['volume', 'in_situ_density_wet', 'wet_mass', 'dry_mass', 'rom_ore_volume', 'load_and_haul_rate', 'drill_and_blast_rate', 'direct_rate', 'direct_cost'],
    time: ['volume', 'equipment_units', 'headcount', 'variable_cost', 'fixed_cost', 'establishment_cost', 'total_cost', 'sell_value'] },
  { id: 'haul', label: 'Load and Haul', short: 'Load & Haul', measure: 'volume', groupBy: ['fleet'], inputs: [...HAUL_IN, 'loader_efficiency_override', 'truck_efficiency_override', 'truck_fuel_burn', 'dig_rate_override'],
    calcs: ['wet_mass', 'bucket_load', 'passes', 'truck_load', 'load_time', 'loaded_travel_time_used', 'unloaded_travel_time_used', 'equivalent_flat_haul', 'equivalent_flat_haul_ratio', 'truck_cycle_time', 'loader_productivity', 'truck_productivity',
      'trucks_required', 'trucks_assigned', 'loader_hours', 'truck_hours', 'loader_cost', 'truck_cost', 'ancillary_cost', 'load_and_haul_cost', 'load_and_haul_rate'],
    time: ['volume', 'average_haul_distance', 'loader_hours', 'truck_hours', 'average_loaders', 'average_trucks', 'load_and_haul_cost'] },
  { id: 'blast', label: 'Drill and Blast', short: 'Drill & Blast', measure: 'blasted_volume', groupBy: ['blast_pattern'], inputs: ['blast_share', 'presplit_area'],
    calcs: ['blasted_volume', 'drill_holes', 'drill_metres', 'drill_hours', 'main_drill_hours', 'explosive_mass', 'explosive_diesel', 'stemming_volume',
      'drill_cost', 'explosive_cost', 'accessories_cost', 'stemming_cost', 'charging_labour_cost', 'blasting_cost',
      'presplit_drill_metres', 'presplit_drill_hours', 'presplit_cost', 'drill_and_blast_cost', 'drill_and_blast_rate'],
    time: ['drill_metres', 'drill_holes', 'drill_hours', 'explosive_mass', 'explosive_diesel', 'drill_and_blast_cost'] },
  { id: 'fleet', label: 'Equipment and Support', short: 'Equipment', measure: 'volume', groupBy: ['fleet'], inputs: [],
    calcs: ['trucks_assigned', 'loader_hours', 'truck_hours', 'ancillary_cost'],
    time: ['equipment_units', 'equipment_hours', 'fuel_litres', 'capital_expenditure', 'equipment_mobilisation_cost', 'equipment_fixed_cost', 'support_equipment_cost', 'misc_cost', 'equipment_ownership_cost', 'equipment_minimum_hours_cost', 'equipment_majors_cost', 'equipment_maintenance_cost', 'equipment_get_cost', 'equipment_tyre_cost', 'equipment_fuel_cost', 'equipment_operator_cost', 'equipment_maintainer_cost', 'equipment_element_cost', 'equipment_depreciation'] },
  { id: 'people', label: 'People and Overheads', short: 'People', measure: 'volume', groupBy: ['bench'], inputs: [], calcs: ['volume'],
    time: ['headcount', 'labour_hours', 'mandays', 'camp_mandays', 'round_trips', 'dig_shifts', 'manning_cost', 'indirect_cost', 'establishment_cost'] },
  { id: 'cost', label: 'Cost', measure: 'load_and_haul_cost', groupBy: ['bench'], inputs: [],
    calcs: ['volume', 'load_and_haul_cost', 'drill_and_blast_cost', 'direct_cost', 'load_and_haul_rate', 'drill_and_blast_rate', 'direct_rate'],
    time: ['variable_cost', 'fixed_cost', 'establishment_cost', 'total_cost', 'sell_value', 'equipment_element_cost', 'equipment_fuel_cost', 'equipment_operator_cost', 'equipment_maintainer_cost'] },
]
// Column widths: fixed, so the browser lays out only the rows drawn and not the whole table on each scroll.
const W_ITEM = 230
const W_PERIOD = 76
const W_PHYS = 92
// The width a number needs: its digits, the thousands commas and the cell's padding.
const widthFor = (v: number) => { const d = Math.max(1, Math.floor(Math.log10(Math.abs(v) || 1)) + 1); return Math.ceil((d + Math.floor((d - 1) / 3)) * 7.4 + 22) }
// Quantities that add up over items; rates, times and distances do not, so their subtotal is left blank.
const ADDS = new Set(['bcm', 'wmt', 'dmt', 'lcm', 'h', 'm', 'kg', 'AUD', 't', 'm**2'])
const PEAK = new Set(['equipment_units', 'headcount'])
// Loads of one bucket or one truck: in bcm or lcm, but a load of each item, so they are not added up.
const PER_LOAD = new Set(['bucket_load', 'bucket_load_bank', 'truck_load', 'truck_limit'])

// Columns and time-based rows are shown in themed groups, so where Load and Haul ends and Drill and Blast starts,
// and what is money and what is physical, can be seen at a glance.
const isMoney = (unit: string, cur: string) => unit === cur || unit.startsWith(`${cur}/`) || /\bAUD\b/.test(unit)
const THEMES = [
  { id: 'gen', label: 'General' },
  { id: 'lh', label: 'Load and Haul' },
  { id: 'db', label: 'Drill and Blast' },
  { id: 'lh$', label: 'Load and Haul cost', money: true },
  { id: 'db$', label: 'Drill and Blast cost', money: true },
  { id: 'dir$', label: 'Direct cost', money: true },
] as const
type Theme = (typeof THEMES)[number]['id']
const themeOf = (f: { field: string; unit: string }, cur: string): Theme => {
  const n = f.field
  const db = /drill|blast|explosive|presplit|pattern/.test(n)
  const lh = !db && /load|haul|truck|bucket|passes|cycle|travel|ancillary|fleet|efficiency|distance/.test(n)
  if (/^direct_/.test(n)) return 'dir$'
  if (isMoney(f.unit, cur)) return db ? 'db$' : lh ? 'lh$' : 'dir$'
  return db ? 'db' : lh ? 'lh' : 'gen'
}
const byTheme = <F extends { field: string; unit: string }>(list: F[], cur: string) => {
  const order = (f: F) => THEMES.findIndex((t) => t.id === themeOf(f, cur))
  return list.map((f, i) => ({ f, i })).sort((a, b) => order(a.f) - order(b.f) || a.i - b.i).map((x) => x.f)
}
const SECTIONS = [
  { id: 'phys', label: 'Physical quantities', hint: 'volumes, masses, metres, distances, fuel' },
  { id: 'res', label: 'Hours, equipment and people', hint: 'hours, units on site, headcount, days, trips' },
  { id: 'money', label: 'Cost and sell value', hint: 'money' },
] as const
const sectionOf = (unit: string, cur: string) => (isMoney(unit, cur) ? 'money' : ['h', 'd', 'trip', ''].includes(unit) ? 'res' : 'phys')

// The year and phase of a period, for the Quick choice of periods: 'Oct 2025' → ['2025', 'Operations'].
const periodTags = (p: { label: string; phase: string }) => [...(p.label.match(/\b(19|20)\d{2}\b/g) ?? []), ...(p.phase ? [p.phase] : [])]
const sum = (xs: (number | null | undefined)[]) => xs.reduce<number>((a, v) => a + (v ?? 0), 0)
function fmt(v: number | null | undefined, unit: string, currency: string): string {
  if (v === null || v === undefined) return ''
  if (unit === 'AUD' || unit === currency) return num(v, 0)
  return Number.isInteger(v) || Math.abs(v) >= 100 ? num(v, 0) : smart(v)
}
const unitText = (u: string, cur: string) => (u === 'AUD' ? cur : unitLabel(u))

// A cell of the grid: its item and its column, 'p:<period index>' for the schedule or 'f:<field>' for a physical.
type Edit = { row: string; col: string; text: string }

// What a chart shows: items' schedule by period (split by a level), rows by period, or a physical across the items.
type ChartSrc =
  | { kind: 'sched'; title: string; rows: string[] }
  | { kind: 'series'; title: string; unit: string; series: { name: string; values: (number | null)[] }[]; adds: boolean }
  | { kind: 'field'; col: string; title: string; rows: string[] }
  | { kind: 'bars'; title: string; unit: string; labels: string[]; values: (number | null)[] }
type MenuItem = { label: string; run: () => void | Promise<void> }

// A group of items at one level of the grouping (Pit, then Bench, then Fleet...), with the groups or items inside it.
interface GroupNode { path: string; attr: string; value: string; depth: number; rows: Row[]; children: GroupNode[] }
const SEP = '\u241f'
const naturalSort = (attr: string) => (a: string, b: string) => {
  const na = a !== '' && !Number.isNaN(Number(a)); const nb = b !== '' && !Number.isNaN(Number(b))
  // Benches read from the top down, as in the pit; other levels in natural order (Stage 2 before Stage 10).
  if (attr === 'bench' && na && nb) return Number(b) - Number(a)
  return a.localeCompare(b, undefined, { numeric: true })
}
function buildTree(rows: Row[], levels: string[], depth = 0, parent = ''): GroupNode[] {
  if (depth >= levels.length) return []
  const attr = levels[depth]
  const by = new Map<string, Row[]>()
  for (const r of rows) { const v = r.attrs[attr] || '(blank)'; if (!by.has(v)) by.set(v, []); by.get(v)!.push(r) }
  return [...by.keys()].sort(naturalSort(attr)).map((value) => {
    const path = parent + SEP + attr + '=' + value
    const rs = by.get(value)!
    return { path, attr, value, depth, rows: rs, children: buildTree(rs, levels, depth + 1, path) }
  })
}
const allNodes = (nodes: GroupNode[]): GroupNode[] => nodes.flatMap((n) => [n, ...allNodes(n.children)])

// Open the Model View on an area, with filters: what another page links to.
/** Filter key for a list of items picked elsewhere, such as the blocks a check reports. */
export const ITEMS = '__items'

/** The areas of the Model View, for the search (Ctrl+K). */
export const MV_AREAS = AREAS.map((a) => ({ id: a.id, label: a.label }))

export function presetModelView(areaId: string, filters: Record<string, string[]>) {
  const a = AREAS.find((x) => x.id === areaId) ?? AREAS[0]
  keep('mv.area', a.id); keep('mv.measure', a.measure); keep('mv.inputs', a.inputs); keep('mv.calcs', a.calcs); keep('mv.time', a.time)
  keep('mv.levels', a.groupBy); keep('mv.filters', filters); keep('mv.collapsed', new Set()); keep('mv.find', ''); keep('mv.scroll', { top: 0, left: 0 })
}

export function ModelView() {
  const { session, go, mutate, toast } = useApp()
  const cur = session?.project?.currency ?? 'AUD'
  const ro = !!session?.project?.read_only
  const fieldInfo = useFields()
  const [area, setArea] = useKept('mv.area', AREAS[0].id)
  const [measure, setMeasure] = useKept('mv.measure', AREAS[0].measure)
  const [inputs, setInputs] = useKept<string[]>('mv.inputs', AREAS[0].inputs)
  const [calcs, setCalcs] = useKept<string[]>('mv.calcs', AREAS[0].calcs)
  const [time, setTime] = useKept<string[]>('mv.time', AREAS[0].time)
  const [byFleet, setByFleet] = useKept('mv.byFleet', false)
  const [filters, setFilters] = useKept<Record<string, string[]>>('mv.filters', {})
  const [find, setFind] = useKept('mv.find', '')
  // With items filtered, the period totals that are sums of the schedule are worked out again for the items shown.
  const narrowed = Object.values(filters).some((v) => v.length) || !!find.trim()
  const plan = useMvData(`/api/mv-data?measure=${measure}&fields=${[...inputs, ...calcs].join(',')}&time=${time.join(',')}&fleets=${byFleet ? 1 : 0}${narrowed ? '&item_time=1' : ''}`)
  const data = plan.data
  const [groupBy0, setGroupBy] = useKept<string[]>('mv.levels', AREAS[0].groupBy)
  const groupBy = Array.isArray(groupBy0) ? groupBy0 : []
  const pickArea = (a: Area) => { setArea(a.id); setMeasure(a.measure); setInputs(a.inputs); setCalcs(a.calcs); setTime(a.time); setGroupBy(a.groupBy); setCollapsed(new Set()) }
  const [collapsed, setCollapsed] = useKept<Set<string>>('mv.collapsed', new Set())
  // A saved view picked from the search (Ctrl+K) while this page is open.
  useEffect(() => {
    const on = (e: Event) => {
      const v = (e as CustomEvent<MvView>).detail
      setArea(v.area); setMeasure(v.measure); setInputs(v.inputs); setCalcs(v.calcs); setTime(v.time); setByFleet(v.byFleet)
      setFilters(v.filters); setFind(v.find); setGroupBy(v.levels); setHideEmpty(v.hideEmpty); setCollapsed(new Set())
    }
    window.addEventListener(APPLY_VIEW, on)
    return () => window.removeEventListener(APPLY_VIEW, on)
  })
  const [range, setRange] = useKept<[number, number] | null>('mv.range', null)
  // The cell in focus: its item row and its period column light up across the whole grid, the time-based rows included.
  const [focus, setFocus] = useKept<{ row: string | null; col: number | null }>('mv.focus', { row: null, col: null })
  const [edit, setEdit] = useState<Edit | null>(null)
  const [at, setAt] = useKept<{ row: string; col: string } | null>('mv.at', null)
  // The other corner of a selected block of cells, as in Excel: null when only the active cell is selected.
  const [anc, setAnc] = useKept<{ row: string; col: string } | null>('mv.anc', null)
  const dragging = useRef(false)
  const prompt = usePrompt()
  const [hideEmpty, setHideEmpty] = useKept('mv.hideEmpty', false)
  // The chart under the grid, and the right-click menu that opens it.
  const [chartSrc, setChartSrc] = useState<ChartSrc | null>(null)
  const [chartSplit, setChartSplit] = useKept('mv.chartSplit', '')
  const [menu, setMenu] = useState<{ x: number; y: number; items: MenuItem[] } | null>(null)
  // Sections of the time-based rows that are folded.
  const [tfold, setTfold] = useKept<Set<string>>('mv.tfold', new Set())
  // The cell the auditor explains.
  const [sel, setSel] = useKept<AuditTarget | null>('mv.sel', null)
  const [auditor, toggleAuditor] = useAuditor()
  const settled = useRef(false)
  const gridRef = useRef<HTMLDivElement>(null)
  const pending = useRef('')
  // Only the rows in the window are drawn: the grid stays as quick with 100,000 items as with 100.
  const [win, setWin] = useState({ top: 0, height: 800, left: 0, width: 1400 })
  const rowH = useRef(22)
  const headH = useRef(80)
  useEffect(() => {
    const el = gridRef.current
    if (!el) return
    let raf = 0
    const read = () => {
      raf = 0
      // Row and heading heights are measured from what is drawn, so the window and the spacers stay exact.
      const tr = el.querySelector<HTMLElement>('tbody.items tr.item')
      if (tr && tr.offsetHeight) rowH.current = tr.offsetHeight
      const th = el.querySelector<HTMLElement>('thead')
      if (th && th.offsetHeight) headH.current = th.offsetHeight
      // The window moves in steps of 8 rows and 160 px: the rows drawn beyond the edges cover the scroll in
      // between, so most frames of a scroll are the browser's alone, with no redraw of the grid.
      const step = rowH.current * 8
      const top = Math.floor(el.scrollTop / step) * step
      const left = Math.floor(el.scrollLeft / 160) * 160
      setWin((w) => (w.top === top && w.height === el.clientHeight && w.left === left && w.width === el.clientWidth ? w
        : { top, height: el.clientHeight, left, width: el.clientWidth }))
    }
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(read) }
    el.addEventListener('scroll', onScroll, { passive: true })
    const ro = new ResizeObserver(onScroll)
    ro.observe(el)
    read()
    return () => { el.removeEventListener('scroll', onScroll); ro.disconnect(); if (raf) cancelAnimationFrame(raf) }
  })
  useEffect(() => {
    const close = (e: MouseEvent) => {
      document.querySelectorAll('details.fmenu[open]').forEach((d) => { if (!d.contains(e.target as Node)) d.removeAttribute('open') })
      if (!(e.target as HTMLElement).closest?.('.ctxmenu')) setMenu(null)
    }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') { setMenu(null); document.querySelectorAll('details.fmenu[open]').forEach((d) => d.removeAttribute('open')) } }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc) }
  }, [])

  const view = useMemo(() => {
    if (!data) return null
    const options: Record<string, string[]> = {}
    for (const a of data.attributes) { const seen = new Set<string>(); for (const r of data.rows) seen.add(r.attrs[a.name] ?? ''); options[a.name] = [...seen].sort() }
    const q = find.trim().toLowerCase()
    const fs = Object.entries(filters).filter(([k, vs]) => vs.length && k !== ITEMS).map(([k, vs]) => [k, new Set(vs)] as const)
    // Items picked elsewhere (the blocks a check reports) narrow the view like any filter.
    const only = filters[ITEMS]?.length ? new Set(filters[ITEMS]) : null
    const rows0 = !q && !fs.length && !only ? data.rows : data.rows.filter((r) => (!q || r.key.toLowerCase().includes(q)) && (!only || only.has(r.block)) && fs.every(([k, vs]) => vs.has(r.attrs[k] ?? '')))
    const [from, to] = range ?? [0, data.periods.length - 1]
    const cols = data.periods.map((_, i) => i).filter((i) => i >= from && i <= to)
    const rows = hideEmpty ? rows0.filter((r) => cols.some((c) => r.values[c])) : rows0
    const levels = groupBy.filter((g) => data.attributes.some((a) => a.name === g))
    const tree = buildTree(rows, levels)
    const nodes = allNodes(tree)
    // Subtotals by period of every group, added up once from its items (not each time a heading is drawn).
    const P = data.periods.length
    const subs = new Map<string, Float64Array>()
    const addUp = (n: GroupNode): Float64Array => {
      const acc = new Float64Array(P)
      if (n.children.length) for (const ch of n.children) { const a = addUp(ch); for (let c = 0; c < P; c++) acc[c] += a[c] }
      else for (const r of n.rows) { const v = r.values; for (let c = 0; c < P; c++) acc[c] += v[c] }
      subs.set(n.path, acc)
      return acc
    }
    for (const n of tree) addUp(n)
    const all = new Float64Array(P)
    for (const r of rows) { const v = r.values; for (let c = 0; c < P; c++) all[c] += v[c] }
    const ins: Col[] = byTheme(data.block_fields.filter((f) => f.input), cur).map((f) => ({ ...f, id: f.field }))
    // Fleets side by side: each calculation that depends on the fleet is shown once per fleet, the home fleet first in bold.
    const fleetsShown = (data.fleets ?? []).filter((fl) => !(filters.fleet ?? []).length || filters.fleet.includes(fl.key) || rows.some((r) => r.fleets.includes(fl.key)))
    const outs: Col[] = byTheme(data.block_fields.filter((f) => !f.input), cur).flatMap((f) =>
      byFleet && data.fleet_fields.includes(f.field) ? fleetsShown.map((fl) => ({ ...f, id: `${f.field}@${fl.key}`, fleet: fl.key })) : [{ ...f, id: f.field }])
    // The largest number of the schedule shown, a subtotal included, sets the width of the period columns.
    let big = 0
    for (const a of [all, ...subs.values()]) for (const c of cols) { const v = Math.abs(a[c]); if (v > big) big = v }
    // Period totals of the items shown, for those that are plain sums of the schedule.
    const itemT = new Map<string, (number | null)[]>()
    if (rows.length !== data.rows.length) {
      const keep = new Uint8Array(data.n)
      for (const r of rows) keep[r.i] = 1
      for (const t of data.time_based) {
        const got = t.from_items ? data.itemTime(t.from_items, keep) : undefined
        if (got) itemT.set(t.field, Array.from(got))
      }
    }
    // The time-based rows share the period columns: their numbers count for the width too.
    for (const t of data.time_based) { const vs = itemT.get(t.field) ?? t.values; for (const c of cols) { const v = Math.abs(vs[c] ?? 0); if (v > big) big = v } }
    for (const ft of data.fleet_time ?? []) for (const t of ft.rows) for (const c of cols) { const v = Math.abs(t.values[c] ?? 0); if (v > big) big = v }
    return { options, rows, cols, tree, nodes, levels, ins, outs, subs, all, big, itemT, physSub: new Map<string, number>() }
  }, [data, filters, find, groupBy, range, hideEmpty, cur, byFleet])
  // Coming back to the page (Back, or the menu) shows the grid scrolled as it was left.
  useKeptScroll(gridRef, 'mv.scroll', !!view)

  // The order of the grid (group headings and items) and the cells that keys move through, worked out once per
  // change of the data, filters, grouping or folding, not on every scroll.
  const nav = useMemo(() => {
    if (!view) return null
    const navCols = [...view.cols.map((c) => `p:${c}`), ...[...view.ins, ...view.outs].map((f) => `f:${f.id}`)]
    const navRows: Row[] = []
    // What the grid shows, in order: group headings and items. Only the part in the window is drawn (see below).
    type Line = { g: GroupNode; r?: undefined; depth: number } | { r: Row; g?: undefined; depth: number }
    const lines: Line[] = []
    const walk = (ns: GroupNode[]) => {
      for (const n of ns) {
        lines.push({ g: n, depth: n.depth })
        if (collapsed.has(n.path)) continue
        if (n.children.length) walk(n.children)
        else for (const r of n.rows) { lines.push({ r, depth: n.depth + 1 }); navRows.push(r) }
      }
    }
    if (view.levels.length) walk(view.tree); else for (const r of view.rows) { lines.push({ r, depth: 0 }); navRows.push(r) }
    const lineOf = new Map<string, number>()
    lines.forEach((l, i) => { if (l.r) lineOf.set(l.r.key, i) })
    const navIdx = new Map<string, number>()
    navRows.forEach((r, i) => navIdx.set(r.key, i))
    const colIdx = new Map<string, number>()
    navCols.forEach((c, i) => colIdx.set(c, i))
    return { navCols, navRows, lines, lineOf, navIdx, colIdx }
  }, [view, collapsed])
  useEffect(() => { clearKeys() }, [data])
  if (plan.error) return <div className="page"><div className="error-box">{plan.error}</div></div>
  if (!data || !view) return <div className="page empty">Loading…</div>

  const m = data.measure
  const areaNow = AREAS.find((x) => x.id === area) ?? AREAS[0]
  const scheduleEditable = m.field === 'volume' && !ro
  const nFilters = Object.values(filters).filter((v) => v.length).length + (find ? 1 : 0)
  const rowTotal = (r: Row) => { let t = 0; for (const c of view.cols) t += r.values[c]; return t }
  const subTotal = (n: GroupNode | null, c: number) => (n ? view.subs.get(n.path)! : view.all)[c]
  const subRowTotal = (n: GroupNode | null) => { const a = n ? view.subs.get(n.path)! : view.all; let t = 0; for (const c of view.cols) t += a[c]; return t }
  const nPhys = view.ins.length + view.outs.length

  // Cells move as in Excel: a click selects, typing replaces the value, F2 or a double-click edits it, Enter moves
  // down and Tab across, Delete clears, and Ctrl+C / Ctrl+V copy and paste a block of cells to and from Excel.
  const { navCols, navRows, lines, lineOf, navIdx, colIdx } = nav!
  const scrollToLine = (i: number) => {
    const el = gridRef.current
    if (!el || i < 0) return
    const y = headH.current + i * rowH.current
    if (y < el.scrollTop + headH.current) el.scrollTop = Math.max(0, y - headH.current)
    else if (y + rowH.current > el.scrollTop + el.clientHeight) el.scrollTop = y + rowH.current - el.clientHeight + 4
  }
  const OVER = 20
  // Columns too: the grid draws the columns in the window and one empty cell for those on each side.
  const P = view.cols.length
  const nPhysCols = view.ins.length + view.outs.length
  const NC = P + 1 + nPhysCols
  // Each column as wide as its largest number (a subtotal of the periods, the total, a physical's subtotal).
  const physList = [...view.ins, ...view.outs]
  const wPeriod = Math.min(150, Math.max(W_PERIOD, widthFor(view.big)))
  const wTotal = Math.max(W_PERIOD + 14, widthFor(view.all.reduce((a, v) => a + v, 0)))
  const widths = [...view.cols.map(() => wPeriod), wTotal, ...physList.map(() => W_PHYS)]
  const xs = new Float64Array(NC + 1)
  for (let j = 0; j < NC; j++) xs[j + 1] = xs[j] + widths[j]
  const colW = (j: number) => widths[j]
  const colX = (j: number) => xs[j]
  const colAt = (x: number) => { let lo = 0; let hi = NC - 1; while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (xs[mid] <= x) lo = mid; else hi = mid - 1 } return lo }
  const HOVER = 3
  const cFirst = Math.max(0, colAt(Math.max(0, win.left)) - HOVER)
  const cLast = Math.min(NC - 1, colAt(Math.max(0, win.left + 160 + win.width - W_ITEM)) + HOVER)
  const inWin = (j: number) => j >= cFirst && j <= cLast
  const scrollToCol = (j: number) => {
    const el = gridRef.current
    if (!el || j < 0) return
    const x = colX(j)
    if (x < el.scrollLeft) el.scrollLeft = x
    else if (x + colW(j) > el.scrollLeft + el.clientWidth - W_ITEM) el.scrollLeft = x + colW(j) - el.clientWidth + W_ITEM + 4
  }
  // The empty cells standing for the columns left and right of the window.
  const padL = (th = false) => (cFirst > 0 ? (th ? <th key="hl" className="hpad" colSpan={cFirst} /> : <td key="hl" className="hpad" colSpan={cFirst} />) : null)
  const padR = (th = false) => (cLast < NC - 1 ? (th ? <th key="hr" className="hpad" colSpan={NC - 1 - cLast} /> : <td key="hr" className="hpad" colSpan={NC - 1 - cLast} />) : null)
  // A row of wide cells (a band over the periods, one over the physicals...), cut to the window.
  const spans = (th: boolean, parts: [number, (n: number, k: number) => ReactNode][]) => {
    const out: ReactNode[] = [padL(th)]
    let j = 0
    parts.forEach(([n, el], k) => { const a = Math.max(j, cFirst); const b = Math.min(j + n - 1, cLast); if (n > 0 && b >= a) out.push(el(b - a + 1, k)); j += n })
    out.push(padR(th))
    return out
  }
  // A row of the time-based calculations: values by period, a total, and nothing under the physicals.
  const timeCells = (cell: (c: number, i: number) => ReactNode, total: ReactNode) => [
    padL(), ...view.cols.map((c, i) => (inWin(i) ? cell(c, i) : null)), inWin(P) ? total : null,
    nPhysCols > 0 && cLast > P ? <td key="void" className="void" colSpan={cLast - Math.max(P + 1, cFirst) + 1} /> : null, padR(),
  ]
  const first = Math.max(0, Math.floor((win.top - headH.current) / rowH.current) - OVER)
  const last = Math.min(lines.length, Math.ceil((win.top + win.height) / rowH.current) + OVER + 8)
  const attrLabel = (a: string) => data.attributes.find((x) => x.name === a)?.label ?? a
  // A group's name: 'Pit North', but 'Stage 1' rather than 'Stage Stage 1' when the value already says what it is.
  const groupName = (a: string, v: string) => (v.toLowerCase().startsWith(attrLabel(a).toLowerCase()) ? v : `${attrLabel(a)} ${v}`)
  // Attributes worth offering: those some item fills (an unused level of the hierarchy is left out).
  const usedAttrs = data.attributes.filter((a) => a.used)
  const usedLevels = usedAttrs.filter((a) => a.level).map((a) => a.name)
  // Show the grouping down to a depth, as Excel's outline buttons: 1 shows the first level only, Items opens all.
  const outline = (d: number | null) => setCollapsed(new Set(d === null ? [] : view.nodes.filter((n) => n.depth >= d).map((n) => n.path)))
  const fieldOf = (col: string) => data.block_fields.find((x) => `f:${x.field}` === col)
  const rowOf = (key: string) => data.byKey.get(key)
  const isPeriod = (col: string) => col.startsWith('p:')
  const colOf = (col: string) => [...view.ins, ...view.outs].find((x) => `f:${x.id}` === col)
  const pv = (r: Row, f: Col | undefined): number | null => {
    if (!f) return null
    const v = (f.fleet ? data.fleetCol(f.field, f.fleet) : data.col(f.field))?.[r.i]
    return v === undefined || Number.isNaN(v) ? null : v
  }
  const pIdx = (col: string) => Number(col.slice(2))
  const typable = (r: Row, col: string) => (isPeriod(col) ? scheduleEditable && data.count(r, pIdx(col)) <= 1 : !!fieldOf(col)?.input && !ro)
  const raw = (r: Row, col: string) => {
    const v = isPeriod(col) ? r.values[pIdx(col)] : pv(r, colOf(col))
    return v === null || v === undefined || (isPeriod(col) && v === 0) ? '' : String(v)
  }
  // What a cell is, for the auditor. A schedule cell is a Block Quantity row, whose key is asked for when needed.
  const auditOf = async (r: Row, col: string): Promise<AuditTarget> => {
    if (!isPeriod(col)) {
      const f = colOf(col)
      if (f?.fleet) return { entity: 'BlockFleet', key: `${r.block}|${f.fleet}`, field: f.field }
      // A block's row for another fleet: its calculations are the block as that fleet loads it.
      if (r.via && f && data.fleet_capable.includes(f.field)) return { entity: 'BlockFleet', key: r.key, field: f.field }
      return { entity: 'Block', key: r.block, field: f?.field ?? col.slice(2) }
    }
    const c = pIdx(col)
    const n = data.count(r, c)
    const key = n ? await rowKey('BlockQuantity', data.firstRow(r, c)) : null
    return key ? { entity: 'BlockQuantity', key, field: m.field, note: n > 1 ? `${n} schedule rows in ${data.periods[c].label}: the first is shown` : undefined }
      : { entity: 'Block', key: r.block, field: null, title: 'Not scheduled', note: `${r.key} has nothing scheduled in ${data.periods[c].label}` }
  }
  const pick = (row: string, col: string, extend = false) => {
    if (extend) { if (!anc) setAnc(at ?? { row, col }) } else setAnc(null)
    setAt({ row, col })
    const r = rowOf(row)
    if (!r) return
    setFocus({ row, col: isPeriod(col) ? pIdx(col) : null })
    const want = `${row}§${col}`
    pending.current = want
    void auditOf(r, col).then((t) => { if (pending.current === want) setSel(t) }).catch(() => undefined)
    scrollToLine(lineOf.get(row) ?? -1)
    const ci = colIdx.get(col) ?? -1
    scrollToCol(ci < 0 ? -1 : ci < P ? ci : ci + 1)
    requestAnimationFrame(() => gridRef.current?.querySelector(`td[data-cell="${CSS.escape(want)}"]`)?.scrollIntoView({ block: 'nearest', inline: 'nearest' }))
  }
  const move = (dr: number, dc: number, extend = false) => {
    if (!at) return
    const ri = navIdx.get(at.row) ?? -1
    const ci = colIdx.get(at.col) ?? -1
    const r = navRows[Math.max(0, Math.min(navRows.length - 1, ri + dr))]
    const c = navCols[Math.max(0, Math.min(navCols.length - 1, ci + dc))]
    if (r && c) pick(r.key, c, extend)
  }
  // The selected block: rows and columns between the anchor and the active cell, in the order shown.
  const rect = (() => {
    if (!anc || !at) return null
    const r = [navIdx.get(anc.row) ?? -1, navIdx.get(at.row) ?? -1]
    const c = [colIdx.get(anc.col) ?? -1, colIdx.get(at.col) ?? -1]
    if (r.some((x) => x < 0) || c.some((x) => x < 0)) return null
    return { r0: Math.min(...r), r1: Math.max(...r), c0: Math.min(...c), c1: Math.max(...c) }
  })()
  const inRect = (r: Row, col: string) => {
    if (!rect) return false
    const ri = navIdx.get(r.key) ?? -1
    const ci = colIdx.get(col) ?? -1
    return ri >= rect.r0 && ri <= rect.r1 && ci >= rect.c0 && ci <= rect.c1
  }
  const rectCells = () => {
    const out: { row: Row; col: string }[] = []
    if (!rect) { const r = at && rowOf(at.row); if (r && at) out.push({ row: r, col: at.col }); return out }
    for (let i = rect.r0; i <= rect.r1; i++) for (let j = rect.c0; j <= rect.c1; j++) out.push({ row: navRows[i], col: navCols[j] })
    return out
  }
  const value = (r: Row, col: string) => (isPeriod(col) ? r.values[pIdx(col)] : pv(r, colOf(col)))
  const stats = (() => {
    if (!rect || (rect.r0 === rect.r1 && rect.c0 === rect.c1)) return null
    const vs = rectCells().map((x) => value(x.row, x.col)).filter((v): v is number => typeof v === 'number')
    const n = (rect.r1 - rect.r0 + 1) * (rect.c1 - rect.c0 + 1)
    return { n, count: vs.length, sum: sum(vs), avg: vs.length ? sum(vs) / vs.length : 0, min: vs.length ? Math.min(...vs) : 0, max: vs.length ? Math.max(...vs) : 0 }
  })()
  const selectAll = () => { if (!navRows.length || !navCols.length) return; setAnc({ row: navRows[0].key, col: navCols[0] }); setAt({ row: navRows[navRows.length - 1].key, col: navCols[navCols.length - 1] }) }
  const selectCol = (col: string, extend: boolean) => {
    if (!navRows.length) return
    const first = { row: navRows[0].key, col: extend && anc ? anc.col : col }
    setAnc(first)
    setAt({ row: navRows[navRows.length - 1].key, col })
    setFocus({ row: null, col: isPeriod(col) ? pIdx(col) : null })
    gridRef.current?.focus({ preventScroll: true })
  }
  const selectRows = (from: string, to: string) => {
    if (!navCols.length) return
    setAnc({ row: from, col: navCols[0] })
    setAt({ row: to, col: navCols[navCols.length - 1] })
    gridRef.current?.focus({ preventScroll: true })
  }
  const write = async (cells: { row: Row; col: string; text: string }[], what: string) => {
    const sched: { block: string; period: string; volume: number; fleet: string }[] = []
    const fields: { entity: string; key: string; field: string; value: string | null }[] = []
    let skipped = 0
    for (const { row, col, text } of cells) {
      if (!typable(row, col)) { skipped++; continue }
      const t = text.trim()
      if (isPeriod(col)) {
        const v = t === '' ? 0 : Number(t.replace(/,/g, ''))
        if (Number.isNaN(v)) { toast(`'${t}' is not a number`, true); return }
        if ((row.values[pIdx(col)] ?? 0) !== v) sched.push({ block: row.block, period: data.periods[pIdx(col)].key, volume: v, fleet: row.via ?? '' })
      } else if (raw(row, col) !== t) fields.push({ entity: 'Block', key: row.block, field: col.slice(2), value: t === '' ? null : t })
    }
    const note = skipped ? `; ${skipped} calculated ${skipped === 1 ? 'cell' : 'cells'} left as ${skipped === 1 ? 'it is' : 'they are'}` : ''
    if (sched.length) await mutate(() => api.post('/api/schedule', { changes: sched, reason: `Model View: ${what}` }), `${what}: ${sched.length === 1 ? 'schedule cell' : `${sched.length} schedule cells`} set${note}`)
    if (fields.length) await mutate(() => api.post('/api/cells', { changes: fields, reason: `Model View: ${what}` }), `${what}: ${fields.length === 1 ? 'item physical' : `${fields.length} item physicals`} changed${note}`)
    if (!sched.length && !fields.length && skipped) toast('Calculated cells are not typed: change the physicals or the schedule they come from', true)
    gridRef.current?.focus({ preventScroll: true })
  }
  const commitEdit = async (dr = 0, dc = 0) => {
    if (!edit) return
    const e = edit
    settled.current = true
    setEdit(null)
    const r = rowOf(e.row)
    if (r) await write([{ row: r, col: e.col, text: e.text }], r.key)
    move(dr, dc)
  }
  const startEdit = (r: Row, col: string, text?: string) => {
    if (!typable(r, col)) { toast(isPeriod(col) ? 'This schedule is calculated: choose Scheduled Volume to type it' : 'A calculated value: change the physicals it comes from, or override it in the Database view', true); return }
    settled.current = false
    setEdit({ row: r.key, col, text: text ?? raw(r, col) })
  }
  const onKey = (e: ReactKey) => {
    if (edit || !at || e.altKey) return
    const r = rowOf(at.row)
    if (!r) return
    const k = e.key
    const ctrl = e.ctrlKey || e.metaKey
    const ext = e.shiftKey
    if (ctrl && (k === 'a' || k === 'A')) selectAll()
    else if (ctrl && k === ' ') selectCol(at.col, false)
    else if (ext && k === ' ') selectRows(at.row, at.row)
    else if (k === 'Escape' && anc) setAnc(null)
    else if (k === 'ArrowDown') move(1, 0, ext)
    else if (k === 'ArrowUp') move(-1, 0, ext)
    else if (k === 'ArrowRight') move(0, 1, ext)
    else if (k === 'ArrowLeft') move(0, -1, ext)
    else if (k === 'Tab') move(0, e.shiftKey ? -1 : 1)
    else if (k === 'Enter') move(e.shiftKey ? -1 : 1, 0)
    else if (k === 'F2') startEdit(r, at.col)
    else if (k === 'Delete' || k === 'Backspace') void write(rectCells().map((x) => ({ ...x, text: '' })), rect ? 'Selection cleared' : `${r.key} cleared`)
    else if (k.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) startEdit(r, at.col, k)
    else return
    e.preventDefault()
  }
  const onPaste = (text: string) => {
    if (!at || ro) return
    const lines = text.replace(/\r\n?/g, '\n').replace(/\n$/, '').split('\n').map((l) => l.split('\t'))
    // One value pasted on a selected block fills the whole block, as in Excel.
    if (rect && lines.length === 1 && lines[0].length === 1) { void write(rectCells().map((x) => ({ ...x, text: lines[0][0] })), 'Pasted into the selection'); return }
    if (rect) { const top = navRows[rect.r0]; const left = navCols[rect.c0]; if (top && left) return pasteAt(top.key, left, lines) }
    pasteAt(at.row, at.col, lines)
  }
  const pasteAt = (row: string, col: string, lines: string[][]) => {
    const ri = navIdx.get(row) ?? -1
    const ci = colIdx.get(col) ?? -1
    if (ri < 0 || ci < 0) return
    const cells: { row: Row; col: string; text: string }[] = []
    lines.forEach((line, i) => line.forEach((t, j) => { const r = navRows[ri + i]; const c = navCols[ci + j]; if (r && c) cells.push({ row: r, col: c, text: t }) }))
    void write(cells, `Pasted ${lines.length} × ${lines[0]?.length ?? 0}`)
  }
  const rangeText = () => {
    if (!rect) { const r = at && rowOf(at.row); return r && at ? raw(r, at.col) : '' }
    const out: string[] = []
    for (let i = rect.r0; i <= rect.r1; i++) out.push(navCols.slice(rect.c0, rect.c1 + 1).map((c) => raw(navRows[i], c)).join('\t'))
    return out.join('\n')
  }
  // Change every typed cell of the selection at once: set a value, add, scale or add a percentage.
  const apply = async () => {
    const cells = rectCells().filter((x) => typable(x.row, x.col))
    if (!cells.length) { toast('Select typed cells first (white cells): the schedule in Scheduled Volume, or item physicals', true); return }
    const v = await prompt.ask(`Change ${cells.length} typed ${cells.length === 1 ? 'cell' : 'cells'}`, [
      { name: 'op', label: 'Change: =5 sets 5 · +2 or -2 adds · *1.1 or /2 scales · +10% or -5% changes by a percentage', value: '+10%', required: true },
    ])
    if (!v) return
    const m = v.op.replace(/\s|,/g, '').match(/^(=|\+|-|\*|x|×|\/)?(-?\d*\.?\d+)(%)?$/i)
    if (!m) { toast(`'${v.op}' is not understood: try =5, +2, *1.1 or +10%`, true); return }
    const [, op = '=', n, pct] = m
    const k = Number(n)
    const f = (x: number) => (pct ? (op === '-' ? x * (1 - k / 100) : x * (1 + k / 100))
      : op === '+' ? x + k : op === '-' ? x - k : op === '/' ? x / k : op === '=' ? k : x * k)
    await write(cells.map((x) => { const old = value(x.row, x.col) ?? 0; const nv = f(old); return { ...x, text: String(Math.round(nv * 1e6) / 1e6) } }), `Changed the selection (${v.op})`)
  }
  const editor = () => (
    <input autoFocus className="cell-input" value={edit!.text} onChange={(e) => setEdit({ ...edit!, text: e.target.value })}
      onBlur={() => { if (!settled.current) void commitEdit() }}
      onKeyDown={(e) => {
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && rect) { e.preventDefault(); settled.current = true; const t = edit!.text; setEdit(null); void write(rectCells().map((x) => ({ ...x, text: t })), 'Filled the selection'); return }
        if (e.key === 'Enter') { e.preventDefault(); void commitEdit(e.shiftKey ? -1 : 1, 0) }
        if (e.key === 'Tab') { e.preventDefault(); void commitEdit(0, e.shiftKey ? -1 : 1) }
        if (e.key === 'Escape') { e.preventDefault(); settled.current = true; setEdit(null); gridRef.current?.focus({ preventScroll: true }) }
      }} />
  )
  const cellProps = (r: Row, col: string) => ({
    'data-cell': `${r.key}§${col}`,
    onMouseDown: (e: { button: number; shiftKey: boolean; preventDefault: () => void }) => {
      if (e.button !== 0 || (edit && edit.row === r.key && edit.col === col)) return
      if (e.shiftKey) e.preventDefault() // no text selection while a block is chosen
      pick(r.key, col, e.shiftKey)
      if (!e.shiftKey) { dragging.current = true; setAnc({ row: r.key, col }) }
      gridRef.current?.focus({ preventScroll: true })
    },
    onMouseEnter: () => { if (dragging.current && at && (at.row !== r.key || at.col !== col)) setAt({ row: r.key, col }) },
    onDoubleClick: () => { if (typable(r, col)) startEdit(r, col); else void auditOf(r, col).then((a) => go('grid', { entity: a.entity, key: a.key ?? undefined, field: a.field ?? undefined })) },
  })
  const isAt = (r: Row, col: string) => (at && at.row === r.key && at.col === col ? ' cur' : '') + (inRect(r, col) ? ' inrange' : '')
  const editing = (r: Row, col: string) => !!edit && edit.row === r.key && edit.col === col

  const copy = () => {
    const head = ['Item', ...data.attributes.map((a) => a.label), ...view.cols.map((c) => data.periods[c].label), 'Total',
      ...[...view.ins, ...view.outs].map((f) => `${f.label}${f.fleet ? `, ${f.fleet}` : ''} (${unitText(f.unit, cur)})`)]
    const body = view.rows.map((r) => [r.key, ...data.attributes.map((a) => r.attrs[a.name]), ...view.cols.map((c) => String(r.values[c] ?? '')), String(rowTotal(r)),
      ...[...view.ins, ...view.outs].map((f) => String(pv(r, f) ?? ''))])
    const time = data.time_based.map((t) => [t.label, ...data.attributes.map(() => ''), ...view.cols.map((c) => String(t.values[c] ?? '')), String(sum(view.cols.map((c) => t.values[c])))])
    void navigator.clipboard.writeText([head, ...body, [], ...time].map((x) => x.join('\t')).join('\n'))
    toast(`${view.rows.length} items and the time-based calculations copied`)
  }

  const colClass = (c: number) => (focus.col === c ? ' xcol' : '')

  // Charts: one click (right-click, or the Chart button) from what is on screen to a picture of it.
  const splitBy = (rows: Row[], attr: string) => {
    const by = new Map<string, Row[]>()
    for (const r of rows) { const k = attr ? (attr === 'fleet' && r.fleets.length > 1 ? r.fleets.join('+') : r.attrs[attr] || '(blank)') : 'All'; if (!by.has(k)) by.set(k, []); by.get(k)!.push(r) }
    return [...by.entries()].sort((a, b) => naturalSort(attr)(a[0], b[0]))
  }
  const chartSpec: ChartSpec | null = (() => {
    if (!chartSrc) return null
    const labels = view.cols.map((c) => data.periods[c].label)
    if (chartSrc.kind === 'bars') return { title: chartSrc.title, unit: unitText(chartSrc.unit, cur), axis: 'items', labels: chartSrc.labels, adds: false, series: [{ name: chartSrc.title, values: chartSrc.values }] }
    if (chartSrc.kind === 'series') return { title: chartSrc.title, unit: unitText(chartSrc.unit, cur), axis: 'period', labels, adds: chartSrc.adds, series: chartSrc.series.map((x) => ({ name: x.name, values: view.cols.map((c) => x.values[c]) })) }
    const rows = chartSrc.rows.map(rowOf).filter((r): r is Row => !!r)
    if (chartSrc.kind === 'sched') {
      return { title: chartSrc.title, unit: unitText(m.unit, cur), axis: 'period', labels, adds: ADDS.has(m.unit),
        series: splitBy(rows, chartSplit).map(([name, rs]) => ({ name, values: view.cols.map((c) => sum(rs.map((r) => r.values[c]))) })) }
    }
    const f = colOf(chartSrc.col)
    if (!f) return null
    const adds = ADDS.has(f.unit) && !PER_LOAD.has(f.field)
    if (!chartSplit) return { title: chartSrc.title, unit: unitText(f.unit, cur), axis: 'items', labels: rows.map((r) => r.key), adds, series: [{ name: f.label, values: rows.map((r) => pv(r, f) ?? null) }] }
    // By a level: the sum of a quantity, or the volume-weighted average of a rate, time or distance.
    const groups = splitBy(rows, chartSplit)
    const agg = (rs: Row[]) => {
      if (adds) return sum(rs.map((r) => pv(r, f)))
      const w = rs.map((r) => (pv(r, f) === null || pv(r, f) === undefined ? 0 : sum(view.cols.map((c) => r.values[c])) || 0))
      const tw = sum(w)
      return tw ? sum(rs.map((r, i) => (pv(r, f) ?? 0) * w[i])) / tw : null
    }
    return { title: `${chartSrc.title}${adds ? '' : ', weighted by the schedule shown'}`, unit: unitText(f.unit, cur), axis: 'items', labels: groups.map((g) => g[0]), adds, series: [{ name: f.label, values: groups.map((g) => agg(g[1])) }] }
  })()
  const levelName = (a: string) => (a ? attrLabel(a) : '')
  // The level to split a chart by: the first of the grouping, else of the item levels, that has more than one value.
  const splits = (l: string) => (view.options[l] ?? []).filter((x) => x).length > 1
  const firstSplit = (exclude: string[] = []) => view.levels.find((l) => !exclude.includes(l) && splits(l)) ?? usedLevels.find((l) => !exclude.includes(l) && splits(l)) ?? ''
  const openSched = (title: string, rows: Row[], split: string) => { setChartSplit(split); setChartSrc({ kind: 'sched', title, rows: rows.map((r) => r.key) }) }
  const openField = (col: string, rows: Row[], split: string) => { const f = colOf(col); if (!f) return; setChartSplit(split); setChartSrc({ kind: 'field', col, title: `${f.label}${f.fleet ? ` with ${f.fleet}` : ''}`, rows: rows.map((r) => r.key) }) }
  const selectedRows = () => (rect ? navRows.slice(rect.r0, rect.r1 + 1) : [])
  const showMenu = (e: { clientX: number; clientY: number; preventDefault: () => void }, items: MenuItem[]) => { e.preventDefault(); setMenu({ x: e.clientX, y: e.clientY, items }) }
  const schedMenu = (r: Row | null, group: GroupNode | null) => {
    const items: MenuItem[] = []
    const sl = selectedRows()
    if (r) items.push({ label: `Chart ${r.key} by period`, run: () => openSched(`${m.label}: ${r.key}`, [r], '') })
    if (group) {
      const next = view.levels[group.depth + 1] ?? ''
      items.push({ label: `Chart ${groupName(group.attr, group.value)} by period${next ? `, split by ${attrLabel(next)}` : ''}`, run: () => openSched(`${m.label}: ${groupName(group.attr, group.value)}`, group.rows, next) })
    }
    if (sl.length > 1) items.push({ label: `Chart the ${sl.length} selected items by period`, run: () => openSched(`${m.label}: ${sl.length} selected items`, sl, firstSplit()) })
    const s0 = firstSplit()
    items.push({ label: `Chart all items shown by period${s0 ? `, split by ${levelName(s0)}` : ''}`, run: () => openSched(`${m.label}${nFilters ? ': items shown' : ''}`, view.rows, s0) })
    if (s0 !== 'fleet' && usedAttrs.some((a) => a.name === 'fleet')) items.push({ label: 'Chart all items shown by period, split by Fleet', run: () => openSched(`${m.label} by fleet`, view.rows, 'fleet') })
    if (r && !ro) items.push({ label: `Blast ${r.block} with several designs…`, run: () => void splitByDesign(r.block) })
    return items
  }
  // A block blasted with several designs (the spreadsheet's BD1%..BD3%): it keeps the first design and its share,
  // and each other design gets a block of its own with its share of the schedule.
  const splitByDesign = async (block: string) => {
    const now = r0Pattern(block)
    const opts = fieldInfo('Block', 'blast_pattern')?.options ?? []
    const v = await prompt.ask(`Blast ${block} with several designs`, [
      { name: 'p1', label: `Design 1 (the block keeps it) · designs: ${opts.join(', ')}`, value: now, required: true },
      { name: 's1', label: 'Share of design 1, %', value: '50', required: true },
      { name: 'p2', label: 'Design 2', required: true },
      { name: 's2', label: 'Share of design 2, %', value: '50', required: true },
      { name: 'p3', label: 'Design 3 (optional)' },
      { name: 's3', label: 'Share of design 3, %' },
    ])
    if (!v) return
    const parts = [1, 2, 3].map((i) => ({ pattern: (v[`p${i}`] ?? '').trim(), share: Number((v[`s${i}`] ?? '').replace(',', '.')) }))
      .filter((x) => x.pattern && x.share > 0)
    await mutate(() => api.post('/api/blocks/split-by-design', { block, parts, reason: 'Model View: several blast designs' }),
      `${block} blasted with ${parts.length} designs: ${parts.map((x) => `${x.pattern} ${x.share}%`).join(', ')}`)
  }
  const r0Pattern = (block: string) => data.rows.find((x) => x.key === block)?.attrs.blast_pattern ?? ''
  const fieldMenu = (col: string, group: GroupNode | null) => {
    const f = colOf(col)
    if (!f) return []
    const name = `${f.label}${f.fleet ? ` with ${f.fleet}` : ''}`
    const items: MenuItem[] = []
    const scope = group ? group.rows : view.rows
    const where = group ? ` in ${groupName(group.attr, group.value)}` : ''
    const s0 = (group ? view.levels[group.depth + 1] : firstSplit()) ?? ''
    if (s0) items.push({ label: `Chart ${name} by ${levelName(s0)}${where}`, run: () => openField(col, scope, s0) })
    items.push({ label: `Chart ${name} for each item${where}`, run: () => openField(col, scope, '') })
    if (f.fleet || (data.fleet_capable ?? []).includes(f.field)) items.push({ label: `Compare ${f.label} across the fleets${where}`, run: async () => {
      const fl = data.fleets ?? []
      // Each fleet's column of this calculation: on screen with Fleets side by side, else asked for on its own.
      const fx = data.fleet_fields.includes(f.field) ? data : decode(await api.bin(`/api/mv-data?measure=${m.field}&fields=volume,${f.field}&fleets=1`))
      const adds = ADDS.has(f.unit) && !PER_LOAD.has(f.field)
      // Each fleet as if it loaded every item in scope: the sum of a quantity, the volume-weighted average of a rate.
      const vals = fl.map((x) => {
        const fc = fx.fleetCol(f.field, x.key)
        const vol = fx.col('volume')
        const pairs = scope.map((r) => [fc?.[r.i], vol && !Number.isNaN(vol[r.i]) ? vol[r.i] : rowTotal(r)] as const).filter((p): p is readonly [number, number] => typeof p[0] === 'number' && !Number.isNaN(p[0]))
        if (adds) return sum(pairs.map((p) => p[0]))
        const w = sum(pairs.map((p) => p[1] || 0))
        return w ? sum(pairs.map((p) => p[0] * (p[1] || 0))) / w : pairs.length ? sum(pairs.map((p) => p[0])) / pairs.length : null
      })
      setChartSrc({ kind: 'bars', title: `${f.label}${where}, each fleet loading every item (${adds ? 'sum' : 'volume-weighted'})`, unit: f.unit, labels: fl.map((x) => `${x.key} ${x.name}`), values: vals })
    } })
    return items
  }
  const timeMenu = (t: { label: string; unit: string; field: string; values: (number | null)[] }, fleet?: FleetTime) => {
    const adds = !PEAK.has(t.field) && !t.field.startsWith('average_') && (ADDS.has(t.unit) || t.unit === cur)
    const items: MenuItem[] = [{ label: `Chart ${t.label}${fleet ? ` of ${fleet.fleet}` : ''} by period`, run: () => setChartSrc({ kind: 'series', title: `${t.label}${fleet ? `, ${fleet.name}` : ''}`, unit: t.unit, adds, series: [{ name: t.label, values: t.values }] }) }]
    const ft = data.fleet_time ?? []
    if (fleet || ft.some((x) => x.rows.some((y) => y.field === t.field))) {
      items.push({ label: `Chart ${t.label} of every fleet by period`, run: () => setChartSrc({ kind: 'series', title: `${t.label} by fleet`, unit: t.unit, adds,
        series: ft.map((x) => ({ name: x.fleet, values: x.rows.find((y) => y.field === t.field)?.values ?? [] })) }) })
    }
    // Every row of the same section and unit, side by side: cost against cost, hours against hours.
    const same = data.time_based.filter((x) => x.unit === t.unit && x.field !== t.field)
    if (!fleet && same.length) items.push({ label: `Chart ${t.label} with the other ${unitText(t.unit, cur)} rows`, run: () => setChartSrc({ kind: 'series', title: `Time-based rows in ${unitText(t.unit, cur)}`, unit: t.unit, adds: false,
      series: [t, ...same].map((x) => ({ name: x.label, values: x.values })) }) })
    return items
  }
  // A subtotal of the grid explained in the auditor: the groups or items under it, each with its share.
  const explainSum = (title: string, n: GroupNode | null, rows: Row[], c: number | null) => {
    const val = (rs: Row[]) => sum(rs.map((r) => (c === null ? rowTotal(r) : r.values[c])))
    const parts = n && n.children.length
      ? n.children.map((g) => ({ label: `${groupName(g.attr, g.value)}`, value: val(g.rows), count: g.rows.length }))
      : !n && view.levels.length
        ? view.tree.map((g) => ({ label: `${groupName(g.attr, g.value)}`, value: val(g.rows), count: g.rows.length }))
        : rows.map((r) => ({ label: r.key, value: c === null ? rowTotal(r) : r.values[c], onGo: () => pick(r.key, c === null ? `p:${view.cols[0]}` : `p:${c}`) }))
    setFocus({ row: null, col: c })
    setSel({ entity: 'BlockQuantity', key: null, field: null, title, unit: unitText(m.unit, cur), total: val(rows),
      note: `${m.label}${c === null ? ', periods shown' : `, ${data.periods[c].label}`}: the sum of ${rows.length} ${rows.length === 1 ? 'item' : 'items'}`,
      parts: parts.filter((p) => p.value) })
  }
  // The Chart button: the selection if there is one, else the cell in focus, else everything shown.
  const chartNow = () => {
    const sl = selectedRows()
    if (at && !isPeriod(at.col)) { openField(at.col, sl.length > 1 ? sl : view.rows, firstSplit()); return }
    if (sl.length > 1) { openSched(`${m.label}: ${sl.length} selected items`, sl, firstSplit()); return }
    openSched(`${m.label}${nFilters ? ': items shown' : ''}`, view.rows, firstSplit())
  }
  const columnsMenu = (lists: [string, Field[], string[], (v: string[]) => void, string[]][]) => (
    <PickMenu title="Choose the physicals, calculations and time-based rows shown"
      summary={<><Columns3 size={13} />Columns ({lists.reduce((a, l) => a + l[2].length, 0)})</>}
      groups={lists.map(([label, list, chosen, set, defaults]) => ({ label, chosen, set, defaults, items: list.map((f) => ({ value: f.field, label: f.label, hint: unitText(f.unit, cur) })) }))} />
  )
  const goTo = (cls: string) => {
    const j = cls === 'band-s' ? 0 : cls === 'band-i' ? P + 1 : P + 1 + view.ins.length
    gridRef.current?.scrollTo({ left: colX(j), behavior: 'smooth' })
  }
  const isSel = (entity: string, key: string | null, field: string | null) => !!sel && sel.entity === entity && sel.key === key && sel.field === field

  // Each physical column carries its theme: a coloured heading, a divider where a theme starts, a tint for money.
  const phys = [...view.ins, ...view.outs]
  const themeCls = (i: number) => {
    const t = themeOf(phys[i], cur)
    const start = i > 0 && i !== view.ins.length && themeOf(phys[i - 1], cur) !== t
    return ` th-${t.replace('$', 'm')}` + (t.endsWith('$') ? ' money' : '') + (start ? ' themestart' : '')
  }
  const themeRuns = (list: Col[], from: number) => {
    const runs: { t: Theme; n: number; i: number }[] = []
    list.forEach((f, j) => { const t = themeOf(f, cur); const l = runs[runs.length - 1]; if (l && l.t === t) l.n++; else runs.push({ t, n: 1, i: from + j }) })
    return runs
  }
  // A group's subtotal of a physical, added up once and kept until the data or the view changes.
  const physSum = (path: string, rows: Row[], f: Col) => {
    const k = path + SEP + f.id
    let v = view.physSub.get(k)
    if (v === undefined) {
      const a = f.fleet ? data.fleetCol(f.field, f.fleet) : data.col(f.field)
      v = 0
      if (a) for (const x of rows) { const y = a[x.i]; if (!Number.isNaN(y)) v += y }
      view.physSub.set(k, v)
    }
    return v
  }
  const physCells = (r: Row | null, rows: Row[], path = '') => phys.map((f, i) => {
    if (!inWin(P + 1 + i)) return null
    const first = (i === 0 || i === view.ins.length ? ' bandstart' : '') + themeCls(i)
    const band = f.input ? ' band-i' : ' band-c'
    const home = f.fleet && r ? (f.fleet === r.attrs.fleet ? ' homefleet' : ' otherfleet') : ''
    if (!r) return <td key={f.id} data-pi={i} className={'num' + band + first}><b>{ADDS.has(f.unit) && !PER_LOAD.has(f.field) ? fmt(physSum(path, rows, f), f.unit, cur) : ''}</b></td>
    const v = pv(r, f)
    const col = `f:${f.id}`
    if (editing(r, col)) return <td key={f.id} className={'num editing' + band + first}>{editor()}</td>
    const can = f.input && !ro
    return (
      <td key={f.id} className={'num click' + band + first + home + (can ? ' editable' : '') + isAt(r, col)}
        title={can ? 'Item physical: type to replace it, F2 or double-click to edit, Ctrl+V to paste from Excel'
          : f.fleet ? `${f.label} if ${f.fleet} loads this item${f.fleet === r.attrs.fleet ? ' (its own fleet, the one the estimate uses)' : ''}: double-click to see how, in the Database view`
          : 'Calculated from the item physicals: double-click to see how, in the Database view'}
        {...cellProps(r, col)} onContextMenu={(e) => showMenu(e, fieldMenu(col, null))}>
        {fmt(v, f.unit, cur)}
      </td>
    )
  })

  const itemRow = (r: Row, depth = 0) => {
    const xr = focus.row === r.key ? ' xrow' : ''
    // The attributes the grouping does not already show, as a tag beside the item.
    const tag = ['block_name', 'material_class', 'weathering', 'fleet'].filter((a) => !view.levels.includes(a) && r.attrs[a]).map((a) => (a === 'fleet' && r.fleets.length > 1 ? r.fleets.join('+') : r.attrs[a]))
    return (
      <tr key={r.key} className={'item' + xr}>
        <td className="stick click" style={depth ? { paddingLeft: 8 + depth * 14 } : undefined} onContextMenu={(e) => showMenu(e, schedMenu(r, null))} title="Click: select the item's row (Shift+click: a run of rows) · Double-click: open it in the Database view · Right-click: chart it" onMouseDown={(e) => { if (e.shiftKey) e.preventDefault() }} onClick={(e) => { selectRows(e.shiftKey && anc ? anc.row : r.key, r.key); setFocus({ row: r.key, col: null }); setSel({ entity: 'Block', key: r.block, field: null, title: r.via ? `Schedule item loaded by ${r.via}` : 'Schedule item', note: usedLevels.filter((a) => r.attrs[a]).map((a) => `${attrLabel(a)} ${r.attrs[a]}`).join(' · ') }) }} onDoubleClick={() => go('grid', r.via ? { entity: 'BlockFleet', key: r.key } : { entity: 'Block', key: r.block })}>
          <span className="mono">{r.key}</span> <span className="small faint">{tag.join(' · ')}</span>
        </td>
        {padL()}
        {view.cols.map((c, i) => {
          if (!inWin(i)) return null
          const v = r.values[c]
          const err = r.errors.includes(c)
          const col = `p:${c}`
          if (editing(r, col)) return <td key={c} className={'num editing' + (i === 0 ? ' bandstart' : '')}>{editor()}</td>
          return (
            <td key={c} className={'num click' + (i === 0 ? ' bandstart' : '') + colClass(c) + isAt(r, col) + (err ? ' up' : '') + (v ? '' : ' faint') + (scheduleEditable ? ' editable' : '')}
              title={scheduleEditable ? 'Type the volume of this item in this period (0 or Delete takes it out); Ctrl+V pastes a block from Excel' : 'Calculated: double-click to see how, in the Database view'}
              {...cellProps(r, col)} onContextMenu={(e) => showMenu(e, schedMenu(r, null))}>
              {err ? '#ERROR' : v ? fmt(v, m.unit, cur) : '–'}
            </td>
          )
        })}
        {inWin(P) && <td className="num"><b>{fmt(rowTotal(r), m.unit, cur)}</b></td>}
        {physCells(r, [])}
        {padR()}
      </tr>
    )
  }
  const renderGroup = (n: GroupNode): ReactNode => {
    const closed = collapsed.has(n.path)
    const toggle = (e: { altKey: boolean; shiftKey: boolean }) => {
      if (e.shiftKey && !closed) { const vis = n.rows.filter((x) => navIdx.has(x.key)); if (vis.length) selectRows(vis[0].key, vis[vis.length - 1].key); return }
      if (e.altKey) { const same = view.nodes.filter((x) => x.depth === n.depth).map((x) => x.path); const c = new Set(collapsed); for (const p of same) { if (closed) c.delete(p); else c.add(p) } setCollapsed(c); return }
      const c = new Set(collapsed); if (closed) c.delete(n.path); else c.add(n.path); setCollapsed(c)
    }
    return (
        <tr key={n.path} className={'group click gdepth-' + Math.min(n.depth, 3)} title="Click: fold or open · Alt+click: fold or open every group of this level · Shift+click: select every row of the group" onMouseDown={(e) => { if (e.shiftKey) e.preventDefault() }} onClick={toggle} onContextMenu={(e) => {
          const td = (e.target as HTMLElement).closest('td')
          const idx = td?.dataset.pi !== undefined ? Number(td.dataset.pi) : -1
          showMenu(e, idx >= 0 && phys[idx] ? [...fieldMenu(`f:${phys[idx].id}`, n), ...schedMenu(null, n)] : schedMenu(null, n))
        }}>
          <td className="stick" style={{ paddingLeft: 6 + n.depth * 14 }}>{closed ? <ChevronRight size={13} /> : <ChevronDown size={13} />} <b>{groupName(n.attr, n.value)}</b> <span className="faint">{n.rows.length}</span></td>
          {padL()}
          {view.cols.map((c, i) => { if (!inWin(i)) return null; const v = subTotal(n, c); return <td key={c} className={'num' + (i === 0 ? ' bandstart' : '') + colClass(c) + (v ? '' : ' faint')} title="Click: what adds up to this subtotal, in the auditor" onClick={(e) => { if (e.altKey || e.shiftKey) return; e.stopPropagation(); explainSum(`${groupName(n.attr, n.value)}`, n, n.rows, c) }}>{v ? fmt(v, m.unit, cur) : '–'}</td> })}
          {inWin(P) && <td className="num" title="Click: what adds up to this total, in the auditor" onClick={(e) => { if (e.altKey || e.shiftKey) return; e.stopPropagation(); explainSum(`${groupName(n.attr, n.value)}`, n, n.rows, null) }}><b>{fmt(subRowTotal(n), m.unit, cur)}</b></td>}
          {physCells(null, n.rows, n.path)}
          {padR()}
        </tr>
    )
  }

  return (
    <div className="page fill">
      <div className="mv-bar">
        <div className="seg" role="tablist" aria-label="Area of the estimate">
          {AREAS.map((a) => <button key={a.id} role="tab" aria-selected={area === a.id} className={area === a.id ? 'active' : ''} title={a.label} onClick={() => pickArea(a)}>{a.short ?? a.label}</button>)}
        </div>
        <input className="input" style={{ width: 120 }} placeholder="Find an item" value={find} onChange={(e) => setFind(e.target.value)} />
        <PickMenu filter on={nFilters > 0} title="Narrow the items by any attribute"
          summary={<><Filter size={12} />Filters{nFilters ? ` (${nFilters})` : ''}</>}
          groups={data.attributes.filter((a) => a.used || (filters[a.name] ?? []).length).map((a) => ({ label: a.label, chosen: filters[a.name] ?? [], set: (v: string[]) => setFilters({ ...filters, [a.name]: v }),
            items: view.options[a.name].map((v) => ({ value: v, label: v || '(blank)' })) }))} />
        {data.attributes.filter((a) => (filters[a.name] ?? []).length).map((a) => {
          const chosen = filters[a.name]
          return <span key={a.name} className="chip on" title="Remove this filter" onClick={() => setFilters({ ...filters, [a.name]: [] })}>{a.label}: {chosen.length === 1 ? chosen[0] || '(blank)' : `${chosen.length} values`} <X size={11} /></span>
        })}
        {!!filters[ITEMS]?.length && <span className="chip on" title="Only the blocks picked on the Checks page; click to show every block" onClick={() => setFilters({ ...filters, [ITEMS]: [] })}>Picked blocks: {filters[ITEMS].length} <X size={11} /></span>}
        {nFilters > 0 && <button className="btn small" onClick={() => { setFilters({}); setFind('') }}><X size={12} />Clear</button>}
        <ViewsMenu project={session?.project?.path} current={() => ({ name: '', area, measure, inputs, calcs, time, byFleet,
          filters: Object.fromEntries(Object.entries(filters).filter(([k, v]) => k !== ITEMS && v.length)), find, levels: groupBy, hideEmpty })}
          ask={async () => (await prompt.ask('Save this view', [{ name: 'name', label: 'Name', required: true }]))?.name?.trim() ?? ''} />
        <span className="grow" />
        {stats && <span className="selstat" title={`Of the numbers in the ${stats.n} selected cells: ${stats.count} numbers, min ${smart(stats.min)}, max ${smart(stats.max)}. Esc clears the selection.`}>{stats.n} cells · Σ {smart(stats.sum)} · avg {smart(stats.avg)}</span>}
        {!ro && <button className="btn small" title="Change every typed cell of the selection at once: set a value, add, scale or add a percentage. Select cells first (drag, Shift+click, a heading, Ctrl+A); typing a value and Ctrl+Enter also fills the selection." onClick={() => void apply()}><Sigma size={13} />Change…</button>}
        <ScheduleImport />
        <button className={'btn small' + (chartSrc ? ' on' : '')} title="Chart the selection, the column in focus or every item shown, by period. Right-click any row, cell, group or heading for more charts." onClick={() => (chartSrc ? setChartSrc(null) : chartNow())}><BarChart3 size={13} />Chart</button>
        <button className="btn small icon" onClick={copy} title="Copy the grid to paste into Excel"><Copy size={13} /></button>
      </div>
      <div className="mv-bar">
        <label>Schedule in
          <select className="input" style={{ maxWidth: 170 }} value={m.field} onChange={(e) => setMeasure(e.target.value)} {...fieldTip(fieldInfo('BlockQuantity', m.field), cur)}>
            {data.measures.map((x) => <option key={x.field} value={x.field}>{x.label} ({unitText(x.unit, cur)}){x.input ? ', typed' : ''}</option>)}
          </select>
        </label>
        <span className="levels" title="Group the items by one or more levels, the widest first (Pit, then Bench, then Fleet...). Each group has its subtotal and folds or opens with a click.">
          Group by
          {view.levels.map((g, i) => (
            <span key={g} className="chip on" title="Remove this level">{i > 0 && <span className="faint">› </span>}{attrLabel(g)}<X size={11} className="click" onClick={() => { setGroupBy(groupBy.filter((x) => x !== g)); setCollapsed(new Set()) }} /></span>
          ))}
          <select className="input" style={{ maxWidth: 110 }} value="" onChange={(e) => {
            const v = e.target.value
            if (v === '__levels') setGroupBy(usedLevels.filter((l) => l !== 'material_class' && l !== 'weathering'))
            else if (v === '__none') setGroupBy([])
            else if (v) setGroupBy([...groupBy.filter((x) => x !== v), v])
            setCollapsed(new Set())
          }}>
            <option value="">{view.levels.length ? '+ level' : 'None'}</option>
            {usedLevels.length > 1 && <option value="__levels">All item levels ({usedLevels.filter((l) => l !== 'material_class' && l !== 'weathering').map(attrLabel).join(' › ')})</option>}
            {usedAttrs.filter((a) => !view.levels.includes(a.name)).map((a) => <option key={a.name} value={a.name}>{a.label}</option>)}
            {view.levels.length > 0 && <option value="__none">No grouping</option>}
          </select>
          {view.levels.length > 0 && (
            <span className="seg outline" title="Fold or open the groups down to a level, as Excel's outline buttons">
              {view.levels.map((g, d) => <button key={g} onClick={() => outline(d)} title={`Show the ${attrLabel(g)} subtotals only`}>{d === 0 ? <ChevronsDownUp size={12} /> : null}{attrLabel(g)}</button>)}
              <button onClick={() => outline(null)} title="Open every group down to the items"><ChevronsUpDown size={12} />Items</button>
            </span>
          )}
        </span>
        <label>Periods
          <select className="input" value={range?.[0] ?? 0} onChange={(e) => setRange([Number(e.target.value), range?.[1] ?? data.periods.length - 1])}>
            {data.periods.map((p, i) => <option key={p.key} value={i}>{p.label}</option>)}
          </select>
          to
          <select className="input" value={range?.[1] ?? data.periods.length - 1} onChange={(e) => setRange([range?.[0] ?? 0, Number(e.target.value)])}>
            {data.periods.map((p, i) => <option key={p.key} value={i}>{p.label}</option>)}
          </select>
          <select className="input" style={{ maxWidth: 70 }} value="" title="Show a whole year or phase at once" onChange={(e) => { const v = e.target.value; if (v === 'all') setRange(null); else { const idx = data.periods.map((p, i) => (periodTags(p).includes(v) ? i : -1)).filter((i) => i >= 0); if (idx.length) setRange([idx[0], idx[idx.length - 1]]) } }}>
            <option value="" disabled>Quick…</option>
            <option value="all">All periods</option>
            {[...new Set(data.periods.flatMap(periodTags))].map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        </label>
        {columnsMenu([
          ['Item physicals', data.available_block_fields.filter((f) => f.input), inputs, setInputs, areaNow.inputs],
          ['Physical calculations', data.available_block_fields.filter((f) => !f.input), calcs, setCalcs, areaNow.calcs],
          ['Time-based rows', data.available_time_fields, time, setTime, areaNow.time],
        ])}
        <label title="Hide the items with nothing in the periods shown"><input type="checkbox" checked={hideEmpty} onChange={(e) => setHideEmpty(e.target.checked)} />Hide empty rows</label>
        <label title="Show each calculation that depends on the fleet once per fleet, side by side: what the item would cost and take with each fleet. The item's own fleet, the one the estimate uses, is in bold."><input type="checkbox" checked={byFleet} onChange={(e) => setByFleet(e.target.checked)} />Fleets side by side</label>
        <span className="grow" />
        <span className="seg" title="Scroll the grid to a band">
          <button onClick={() => goTo('band-s')}>Schedule</button>
          <button onClick={() => goTo('band-i')}>Physicals</button>
          <button onClick={() => goTo('band-c')}>Calculations</button>
        </span>
      </div>
      <div className="mv-body">
        <div className="mv-wrap" ref={gridRef} tabIndex={0} onKeyDown={onKey}
          onMouseUp={() => { dragging.current = false }} onMouseLeave={() => { dragging.current = false }}
          onCopy={(e) => { if (edit || !at) return; e.preventDefault(); e.clipboardData.setData('text/plain', rangeText()) }}
          onPaste={(e) => { if (edit) return; e.preventDefault(); onPaste(e.clipboardData.getData('text/plain')) }}>
            <table className="t schedule mineplan mv" style={{ width: W_ITEM + xs[NC] }}>
              <colgroup>
                <col style={{ width: W_ITEM }} />
                {widths.map((w, j) => <col key={j} style={{ width: w }} />)}
              </colgroup>
              <thead>
                <tr className="bands">
                  <th className="stick" rowSpan={3} title={scheduleEditable ? 'Scheduled volume and item physicals (white cells) are typed in place. Click a cell to light up its item and period and explain it in the auditor; double-click to open it in the Database view.' : 'Click a cell to explain it in the auditor; double-click to open it in the Database view.'}>Schedule item<div className="faint" style={{ fontWeight: 400 }}>{view.rows.length === data.rows.length ? `${data.rows.length} items` : `${view.rows.length} of ${data.rows.length} items`}{scheduleEditable ? ' · white cells are typed' : ''}</div></th>
                  {spans(true, [
                    [P + 1, (n, k) => <th key={k} className="band-s bandstart" colSpan={n}><span className="pin">Schedule: {m.label} <span className="faint">{unitText(m.unit, cur)}{m.input ? ', typed' : ', calculated'}</span></span></th>],
                    [view.ins.length, (n, k) => <th key={k} className="band-i bandstart" colSpan={n}><span className="pin">Item physicals <span className="faint">typed</span></span></th>],
                    [view.outs.length, (n, k) => <th key={k} className="band-c bandstart" colSpan={n}><span className="pin">Physical base calculations</span></th>],
                  ])}
                </tr>
                <tr className="themes">
                  {spans(true, [
                    [P + 1, (n, k) => <th key={k} className="band-s bandstart" colSpan={n} />],
                    ...[...themeRuns(view.ins, 0), ...themeRuns(view.outs, view.ins.length)].map((run): [number, (n: number, k: number) => ReactNode] => {
                      const def = THEMES.find((t) => t.id === run.t)!
                      return [run.n, (n, k) => <th key={k} colSpan={n} className={'theme' + themeCls(run.i) + (run.i === 0 || run.i === view.ins.length ? ' bandstart' : '')} title={def.label}><span className="pin">{'money' in def ? '$ ' : ''}{def.label}</span></th>]
                    }),
                  ])}
                </tr>
                <tr>
                  {padL(true)}
                  {view.cols.map((c, i) => { if (!inWin(i)) return null; const p = data.periods[c]; return <th key={p.key} className={'num band-s click' + (i === 0 ? ' bandstart' : '') + (p.phase === 'Pre-project' ? ' pre' : '') + colClass(c)} title={`${p.phase}, period ${p.number}\nClick: select the column · Shift+click: a run of columns`} onMouseDown={(e) => e.preventDefault()} onClick={(e) => selectCol(`p:${c}`, e.shiftKey)}>{p.label}</th> })}
                  {inWin(P) && <th className="num band-s">Total</th>}
                  {phys.map((f, i) => !inWin(P + 1 + i) ? null : <th key={f.id} className={'num click' + (f.input ? ' band-i' : ' band-c') + (i === 0 || i === view.ins.length ? ' bandstart' : '') + themeCls(i)} {...fieldTip(fieldInfo(f.fleet ? 'BlockFleet' : 'Block', f.field), cur)} onMouseDown={(e) => e.preventDefault()} onClick={(e) => selectCol(`f:${f.id}`, e.shiftKey)} onContextMenu={(e) => showMenu(e, fieldMenu(`f:${f.id}`, null))}>{f.fleet ? <><span className="fleettag">{f.fleet}</span> {f.label}</> : f.label}<div className="faint">{unitText(f.unit, cur)}</div></th>)}
                  {padR(true)}
                </tr>
              </thead>
              <tbody className="items">
                {first > 0 && <tr className="spacer" aria-hidden><td colSpan={1 + NC} style={{ height: first * rowH.current, padding: 0, border: 0 }} /></tr>}
                {lines.slice(first, last).map((l) => (l.g ? renderGroup(l.g) : itemRow(l.r, l.depth)))}
                {last < lines.length && <tr className="spacer" aria-hidden><td colSpan={1 + NC} style={{ height: (lines.length - last) * rowH.current, padding: 0, border: 0 }} /></tr>}
                <tr className="total" onContextMenu={(e) => showMenu(e, schedMenu(null, null))}>
                  <td className="stick">{nFilters ? 'Items shown' : 'All items'}</td>
                  {padL()}
                  {view.cols.map((c, i) => { if (!inWin(i)) return null; const v = subTotal(null, c); return <td key={c} className={'num click' + (i === 0 ? ' bandstart' : '') + colClass(c)} title="Click: what adds up to this total, in the auditor" onClick={() => explainSum(nFilters ? 'Items shown' : 'All items', null, view.rows, c)}>{v ? fmt(v, m.unit, cur) : '–'}</td> })}
                  {inWin(P) && <td className="num click" onClick={() => explainSum(nFilters ? 'Items shown' : 'All items', null, view.rows, null)}>{fmt(subRowTotal(null), m.unit, cur)}</td>}
                  {physCells(null, view.rows, '*')}
                  {padR()}
                </tr>
              </tbody>
              <tbody className="timebased">
                <tr className="section">
                  <td className="stick"><b>Time-based calculations</b></td>
                  {spans(false, [[P + 1, (n, k) => <td key={k} className="bandstart faint" colSpan={n}><span className="pin">{view.itemT.size ? 'rows marked "shown" add up only the items shown; rows marked "all" are the whole project' : 'whole project, by period' + (nFilters ? '; item filters do not apply' : '')}</span></td>], [nPhys, (n, k) => <td key={k} className="void" colSpan={n} />]])}
                </tr>
                {SECTIONS.map((sec) => {
                  const list = data.time_based.filter((t) => sectionOf(t.unit, cur) === sec.id)
                  if (!list.length) return null
                  const closed = tfold.has(sec.id)
                  return (
                    <Fragment key={sec.id}>
                      <tr className={'tsect click tsect-' + sec.id} title={`${sec.hint}. Click to fold or open; Alt+click folds or opens every section`}
                        onClick={(e) => { if (e.altKey) { setTfold(closed ? new Set() : new Set(SECTIONS.map((x) => x.id))); return } const n = new Set(tfold); if (closed) n.delete(sec.id); else n.add(sec.id); setTfold(n) }}>
                        <td className="stick">{closed ? <ChevronRight size={13} /> : <ChevronDown size={13} />} <b>{sec.id === 'money' ? '$ ' : ''}{sec.label}</b> <span className="faint">{list.length}</span></td>
                        {spans(false, [[P + 1, (n, k) => <td key={k} className="bandstart" colSpan={n} />], [nPhys, (n, k) => <td key={k} className="void" colSpan={n} />]])}
                      </tr>
                      {!closed && list.map((t0) => { const own = view.itemT.get(t0.field); const t = own ? { ...t0, values: own } : t0; return (
                        <tr key={t.field} className={'click trow-' + sec.id} onContextMenu={(e) => showMenu(e, timeMenu(t))} onDoubleClick={() => go('grid', { entity: 'Period', field: t.field })} title="Double-click to open it in the Database view">
                          <td className="stick" {...fieldTip(fieldInfo('Period', t.field), cur)}>{t.label} <span className="faint">{unitText(t.unit, cur)}</span>{own ? <span className="pin" title="Added up from the items shown"> · shown</span> : nFilters ? <span className="faint" title="Not a sum of the schedule items: shown for the whole project"> · all</span> : null}</td>
                          {timeCells((c, i) => <td key={c} className={'num click' + (i === 0 ? ' bandstart' : '') + colClass(c) + (isSel('Period', data.periods[c].key, t.field) ? ' asel' : '') + (t.values[c] ? '' : ' faint')} onClick={() => { setAt(null); setFocus({ row: null, col: c }); setSel({ entity: 'Period', key: data.periods[c].key, field: t.field }) }}>{t.values[c] ? fmt(t.values[c], t.unit, cur) : '–'}</td>,
                            <td key="tot" className="num"><b>{PEAK.has(t.field) ? `peak ${fmt(Math.max(...view.cols.map((c) => t.values[c] ?? 0)), t.unit, cur)}` : fmt(sum(view.cols.map((c) => t.values[c])), t.unit, cur)}</b></td>)}
                        </tr>
                      ) })}
                    </Fragment>
                  )
                })}
                {(data.fleet_time ?? []).filter((ft) => !(filters.fleet ?? []).length || filters.fleet.includes(ft.fleet)).length > 0 && (() => {
                  const list = data.fleet_time.filter((ft) => !(filters.fleet ?? []).length || filters.fleet.includes(ft.fleet))
                  const closedAll = tfold.has('fleets')
                  return (
                    <Fragment>
                      <tr className="tsect click tsect-fleet" title="Each fleet by period: volume, loaders and trucks working, hours and cost. Click to fold or open; the Fleet filter narrows the fleets shown."
                        onClick={() => { const n = new Set(tfold); if (closedAll) n.delete('fleets'); else n.add('fleets'); setTfold(n) }}>
                        <td className="stick">{closedAll ? <ChevronRight size={13} /> : <ChevronDown size={13} />} <b>Fleets</b> <span className="faint">{list.length}</span></td>
                        {spans(false, [[P + 1, (n, k) => <td key={k} className="bandstart" colSpan={n} />], [nPhys, (n, k) => <td key={k} className="void" colSpan={n} />]])}
                      </tr>
                      {!closedAll && list.map((ft) => {
                        const fk = `fleet:${ft.fleet}`
                        const closed = tfold.has(fk)
                        return (
                          <Fragment key={ft.fleet}>
                            <tr className="click fleethead" title="Click to fold or open this fleet; Alt+click folds or opens every fleet"
                              onClick={(e) => { const n = new Set(tfold); if (e.altKey) { for (const x of list) { if (closed) n.delete(`fleet:${x.fleet}`); else n.add(`fleet:${x.fleet}`) } } else if (closed) n.delete(fk); else n.add(fk); setTfold(n) }}>
                              <td className="stick" style={{ paddingLeft: 14 }}>{closed ? <ChevronRight size={12} /> : <ChevronDown size={12} />} <span className="fleettag">{ft.fleet}</span> {ft.name}</td>
                              {timeCells((c, i) => { const v = ft.rows.find((x) => x.field === 'volume')?.values[c]; return <td key={c} className={'num' + (i === 0 ? ' bandstart' : '') + colClass(c) + (v ? '' : ' faint')}>{closed ? (v ? fmt(v, 'bcm', cur) : '–') : ''}</td> }, <td key="tot" className="num" />)}
                            </tr>
                            {!closed && ft.rows.map((t) => (
                              <tr key={t.field} className="click trow-fleet" onContextMenu={(e) => showMenu(e, timeMenu(t, ft))} onDoubleClick={() => go('grid', { entity: 'FleetPeriod', field: t.field })} title="Double-click to open it in the Database view">
                                <td className="stick" style={{ paddingLeft: 32 }} {...fieldTip(fieldInfo('FleetPeriod', t.field), cur)}>{t.label} <span className="faint">{unitText(t.unit, cur)}</span></td>
                                {timeCells((c, i) => <td key={c} className={'num click' + (i === 0 ? ' bandstart' : '') + colClass(c) + (isSel('FleetPeriod', t.keys[c], t.field) ? ' asel' : '') + (t.values[c] ? '' : ' faint')} onClick={() => { setAt(null); setFocus({ row: null, col: c }); if (t.keys[c]) setSel({ entity: 'FleetPeriod', key: t.keys[c], field: t.field }) }}>{t.values[c] ? fmt(t.values[c], t.unit, cur) : '–'}</td>,
                                  <td key="tot" className="num"><b>{t.field.startsWith('average_') ? `peak ${fmt(Math.max(...view.cols.map((c) => t.values[c] ?? 0)), t.unit, cur)}` : fmt(sum(view.cols.map((c) => t.values[c])), t.unit, cur)}</b></td>)}
                              </tr>
                            ))}
                          </Fragment>
                        )
                      })}
                    </Fragment>
                  )
                })()}
              </tbody>
            </table>
        </div>
        <SidePanel open={auditor} onToggle={toggleAuditor}><CellAudit target={sel} /></SidePanel>
      </div>
      {chartSpec && <QuickChart spec={chartSpec} onClose={() => setChartSrc(null)}
        splits={chartSrc && (chartSrc.kind === 'sched' || chartSrc.kind === 'field') ? usedAttrs.map((a) => ({ name: a.name, label: a.label })) : undefined}
        split={chartSplit} setSplit={setChartSplit} />}
      {menu && (
        <div className="ctxmenu" style={{ left: Math.min(menu.x, window.innerWidth - 340), top: Math.min(menu.y, window.innerHeight - 36 * menu.items.length - 10) }}>
          {menu.items.map((it, i) => <button key={i} onClick={() => { setMenu(null); void it.run() }}><BarChart3 size={12} />{it.label}</button>)}
        </div>
      )}
      {prompt.node}
    </div>
  )
}

// Saved views: the area, columns, filters and grouping kept by name, one click to come back to.
function ViewsMenu({ project, current, ask }: { project?: string; current: () => MvView; ask: () => Promise<string> }) {
  const [views, setViews] = useState(() => listViews(project))
  useEffect(() => {
    const on = () => setViews(listViews(project))
    on()
    window.addEventListener(VIEWS_CHANGED, on)
    return () => window.removeEventListener(VIEWS_CHANGED, on)
  }, [project])
  if (!project) return null
  const close = (e: { currentTarget: Element }) => e.currentTarget.closest('details')?.removeAttribute('open')
  const save = async () => {
    const name = await ask()
    if (!name) return
    saveViews(project, [...views.filter((v) => v.name !== name), { ...current(), name }].sort((a, b) => a.name.localeCompare(b.name)))
  }
  return (
    <details className="fmenu">
      <summary title="Saved views: this area with its columns, filters and grouping, kept by name. Also found with Ctrl+K."><Bookmark size={12} />Views{views.length ? ` (${views.length})` : ''}<ChevronDown size={12} /></summary>
      <div className="fmenu-list" style={{ minWidth: 220 }}>
        <button className="btn small" style={{ width: '100%', justifyContent: 'flex-start' }} onClick={(e) => { close(e); void save() }}>Save this view…</button>
        {views.map((v) => (
          <div key={v.name} className="row" style={{ gap: 4, marginTop: 4 }}>
            <button className="btn small" style={{ flex: 1, justifyContent: 'flex-start' }} title="Open this view" onClick={(e) => { close(e); openView(v) }}>{v.name}</button>
            <button className="btn small icon" title="Delete this view" onClick={() => saveViews(project, views.filter((x) => x.name !== v.name))}><Trash2 size={12} /></button>
          </div>
        ))}
        {!views.length && <div className="faint small" style={{ padding: 4 }}>No saved views yet.</div>}
      </div>
    </details>
  )
}
