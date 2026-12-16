// Saved views of the Model View: an area with its columns, filters and grouping, kept by name for the open
// project on this computer, so a look that took a minute to set up is one click the next time.
import { keep } from '../state'

export interface MvView {
  name: string
  area: string
  measure: string
  inputs: string[]
  calcs: string[]
  time: string[]
  byFleet: boolean
  filters: Record<string, string[]>
  find: string
  levels: string[]
  hideEmpty: boolean
}

const storeKey = (project: string) => 'estimator.views.' + project

export function listViews(project: string | undefined): MvView[] {
  if (!project) return []
  try { return JSON.parse(localStorage.getItem(storeKey(project)) ?? '[]') as MvView[] } catch { return [] }
}

export function saveViews(project: string, views: MvView[]) {
  localStorage.setItem(storeKey(project), JSON.stringify(views))
  window.dispatchEvent(new Event(VIEWS_CHANGED))
}

export const VIEWS_CHANGED = 'estimator:views-changed'
/** Sent when a view is picked while the Model View is open: the page applies it to itself. */
export const APPLY_VIEW = 'estimator:apply-view'

/** Opens a saved view: sets what the Model View shows before it opens, and tells it if it is open already. */
export function openView(v: MvView) {
  keep('mv.area', v.area); keep('mv.measure', v.measure); keep('mv.inputs', v.inputs); keep('mv.calcs', v.calcs)
  keep('mv.time', v.time); keep('mv.byFleet', v.byFleet); keep('mv.filters', v.filters); keep('mv.find', v.find)
  keep('mv.levels', v.levels); keep('mv.hideEmpty', v.hideEmpty); keep('mv.collapsed', new Set()); keep('mv.scroll', { top: 0, left: 0 })
  window.dispatchEvent(new CustomEvent(APPLY_VIEW, { detail: v }))
}
