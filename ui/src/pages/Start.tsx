import { FilePlus2, FolderOpen, FolderSearch, Mountain, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api'
import type { ProjectInfo } from '../api'
import { useApp } from '../state'

const RECENT = 'estimator-recent'

export function remember(path: string) {
  const list: string[] = JSON.parse(localStorage.getItem(RECENT) ?? '[]')
  localStorage.setItem(RECENT, JSON.stringify([path, ...list.filter((p) => p !== path)].slice(0, 8)))
}

export function Start() {
  const { mutate, go } = useApp()
  const recent: string[] = JSON.parse(localStorage.getItem(RECENT) ?? '[]')
  const [openPath, setOpenPath] = useState(recent[0] ?? '')
  const [newPath, setNewPath] = useState('')
  const [samplePath, setSamplePath] = useState('Granite Ridge Sample.estimator')
  const [name, setName] = useState('')
  const [readOnly, setReadOnly] = useState(false)
  const [folder, setFolder] = useState('')
  const [dialog, setDialog] = useState(false)

  useEffect(() => {
    api.get<{ folder: string; dialog: boolean }>('/api/folder').then((r) => {
      setFolder(r.folder)
      setDialog(r.dialog)
    }).catch(() => undefined)
  }, [])

  const browse = async (kind: 'open' | 'save', current: string, suggested = '') => {
    const r = await mutate(() => api.post<{ path: string | null }>('/api/browse', { kind, start: current, suggested }))
    return r?.path ?? null
  }
  const browseOpen = async () => {
    const p = await browse('open', openPath)
    if (p) {
      setOpenPath(p)
      await open(p)
    }
  }
  const browseNew = async (sample: boolean) => {
    const current = sample ? samplePath : newPath
    const p = await browse('save', current, (current.split(/[\\/]/).pop() || (sample ? 'Granite Ridge Sample' : name || 'New Project')).replace(/\.estimator$/i, ''))
    if (p) (sample ? setSamplePath : setNewPath)(p)
  }

  const open = async (path: string, ro = readOnly) => {
    const r = await mutate(() => api.post<ProjectInfo>('/api/project/open', { path, read_only: ro }))
    if (r) {
      remember(r.path)
      go('overview')
    }
  }
  const create = async (path: string, sample: boolean) => {
    const r = await mutate(() => api.post<ProjectInfo>('/api/project/new', { path, sample, name }))
    if (r) {
      remember(r.path)
      go('overview')
    }
  }

  return (
    <div className="start">
      <div className="panel">
        <h1><Mountain size={36} color="#F59E0B" />Estimator</h1>
        <p className="lead">Mining estimates you can trace, check and compare. Every value is recalculated the moment anything changes.</p>
        <div className="opts">
          <div className="opt">
            <h2><FolderOpen size={18} />Open a project</h2>
            <p>Browse for an .estimator file, starting in the Estimator folder, or type its full path. A file name alone opens from {folder || 'the Estimator folder'}.</p>
            {dialog && <button className="btn" onClick={browseOpen}><FolderSearch size={16} />Browse…</button>}
            <input className="input" value={openPath} onChange={(e) => setOpenPath(e.target.value)} placeholder="C:\Tenders\Project.estimator" />
            <label className="row small muted"><input type="checkbox" checked={readOnly} onChange={(e) => setReadOnly(e.target.checked)} />Open read-only</label>
            <button className="btn primary" disabled={!openPath.trim()} onClick={() => open(openPath.trim())}>Open</button>
          </div>
          <div className="opt">
            <h2><FilePlus2 size={18} />New project</h2>
            <p>An empty project with a twelve-month calendar, ready for your fleets and blocks.</p>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Project name" />
            <div className="row"><input className="input" style={{ flex: 1 }} value={newPath} onChange={(e) => setNewPath(e.target.value)} placeholder="C:\Tenders\New Project.estimator" />{dialog && <button className="btn" title="Choose where to save" onClick={() => browseNew(false)}><FolderSearch size={16} /></button>}</div>
            <button className="btn primary" disabled={!newPath.trim()} onClick={() => create(newPath.trim(), false)}>Create</button>
          </div>
          <div className="opt">
            <h2><Sparkles size={18} />Sample project</h2>
            <p>Granite Ridge Tender: synthetic data with two fleets, 100 blocks and a pre-project phase, to explore every feature.</p>
            <div className="row"><input className="input" style={{ flex: 1 }} value={samplePath} onChange={(e) => setSamplePath(e.target.value)} />{dialog && <button className="btn" title="Choose where to save" onClick={() => browseNew(true)}><FolderSearch size={16} /></button>}</div>
            <button className="btn accent" disabled={!samplePath.trim()} onClick={() => create(samplePath.trim(), true)}>Create sample</button>
          </div>
        </div>
        {recent.length > 0 && (
          <div className="recent">
            <div className="small" style={{ color: '#98a2b3', marginBottom: 4 }}>Recent projects</div>
            {recent.map((p) => <button key={p} onClick={() => open(p)}>{p}</button>)}
          </div>
        )}
      </div>
    </div>
  )
}
