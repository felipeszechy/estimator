import { FilePlus2, FolderOpen, Mountain, Sparkles } from 'lucide-react'
import { useState } from 'react'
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
            <p>Full path of an .estimator file, for example on the company’s shared folder. A file name alone opens from Documents\Estimator.</p>
            <input className="input" value={openPath} onChange={(e) => setOpenPath(e.target.value)} placeholder="C:\Tenders\Project.estimator" />
            <label className="row small muted"><input type="checkbox" checked={readOnly} onChange={(e) => setReadOnly(e.target.checked)} />Open read-only</label>
            <button className="btn primary" disabled={!openPath.trim()} onClick={() => open(openPath.trim())}>Open</button>
          </div>
          <div className="opt">
            <h2><FilePlus2 size={18} />New project</h2>
            <p>An empty project with a twelve-month calendar, ready for your fleets and blocks.</p>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Project name" />
            <input className="input" value={newPath} onChange={(e) => setNewPath(e.target.value)} placeholder="C:\Tenders\New Project.estimator" />
            <button className="btn primary" disabled={!newPath.trim()} onClick={() => create(newPath.trim(), false)}>Create</button>
          </div>
          <div className="opt">
            <h2><Sparkles size={18} />Sample project</h2>
            <p>Granite Ridge Tender: synthetic data with two fleets, 100 blocks and a pre-project phase, to explore every feature.</p>
            <input className="input" value={samplePath} onChange={(e) => setSamplePath(e.target.value)} />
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
