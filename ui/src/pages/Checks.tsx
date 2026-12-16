import { Layers, ShieldCheck, ShieldAlert } from 'lucide-react'
import { presetModelView } from './ModelView'
import type { CheckResult } from '../api'
import { Card, SeverityIcon } from '../components/ui'
import { useEffect, useState } from 'react'
import { api } from '../api'
import { useApp, useData } from '../state'

const LINK = /^([A-Za-z]+)\.([a-z_]+)\[([^\]]+)\]/

export function Checks() {
  const { go } = useApp()
  type Res = { can_issue: boolean; checks: CheckResult[]; pending?: boolean }
  // While K01 runs, asking again answers only { pending: true }.
  // The full recalculation behind K01 runs in the background: the other checks show at once, K01 when it is done.
  const { data: first, error } = useData<Res>('/api/checks?verify=background')
  const [later, setLater] = useState<Res | null>(null)
  useEffect(() => {
    setLater(null)
    if (!first?.pending) return
    let live = true
    const ask = () => api.get<Res>('/api/checks?verify=poll').then((r) => {
      // still running: only { pending: true }; done: the whole list
      if (!live) return
      if (r.pending) window.setTimeout(ask, 400)
      else setLater(r)
    }).catch(() => undefined)
    const t = window.setTimeout(ask, 300)
    return () => { live = false; window.clearTimeout(t) }
  }, [first])
  const data = later ?? first
  if (error) return <div className="page"><div className="error-box">{error}</div></div>
  if (!data) return <div className="page empty">Running checks…</div>
  const groups: [string, CheckResult[]][] = [
    ['Blocking', data.checks.filter((c) => c.severity === 'Blocking')],
    ['Warning', data.checks.filter((c) => c.severity === 'Warning')],
    ['Information', data.checks.filter((c) => c.severity === 'Information')],
  ]
  const open = (link: string, code: string) => {
    const m = LINK.exec(link)
    if (m) go('grid', { entity: m[1], field: m[2], key: m[3] })
    else go('grid', { entity: code === 'K10' ? 'Block' : 'BlockQuantity', key: link, field: code === 'K10' ? 'trucks_required' : undefined })
  }
  return (
    <div className="page">
      <div className="stack">
        <div className="card" style={{ padding: 18, display: 'flex', gap: 14, alignItems: 'center', background: data.can_issue ? 'var(--ok-soft)' : 'var(--bad-soft)' }}>
          {data.can_issue ? <ShieldCheck size={32} color="#12b76a" /> : <ShieldAlert size={32} color="#d92d20" />}
          <div>
            <div style={{ fontWeight: 650, fontSize: 16 }}>{data.can_issue ? 'Every blocking check passes: this estimate can be issued' : 'This estimate cannot be issued until the blocking checks pass'}</div>
            <div className="small muted">{data.pending ? 'K01 is recalculating everything from scratch to prove no value is stale; the other checks are shown already.' : 'Checks run on the current values every time you open this page and before a version is issued.'}</div>
          </div>
        </div>
        {groups.map(([g, list]) => list.length > 0 && (
          <Card key={g} title={g === 'Blocking' ? 'Blocking checks' : g === 'Warning' ? 'Warnings' : 'Information'} hint={`${list.filter((c) => c.passed).length} of ${list.length} pass`} pad={false}>
            {list.map((c) => (
              <div className="check" key={c.code}>
                <span className="ic"><SeverityIcon severity={c.severity} passed={c.passed} /></span>
                <div className="grow">
                  <div className="t1"><span className="mono muted">{c.code}</span> {c.title}{c.detail && <span className="d"> · {c.detail}</span>}</div>
                  {c.links && c.links.length > 0 && (
                    <div style={{ marginTop: 3 }}>{c.links.slice(0, 20).map((l) => <span key={l} className="chip" onClick={() => open(l, c.code)} title="Show in the Database view">{l.length > 70 ? l.slice(0, 70) + '…' : l}</span>)}</div>
                  )}
                </div>
                {!c.passed && !!c.blocks?.length && (
                  <button className="btn small" title={`Open the Model View with only these ${c.blocks.length} blocks, on the figures this check looks at`}
                    onClick={() => { presetModelView(c.area || 'overview', { __items: c.blocks ?? [] }); go('mineplan') }}><Layers size={13} />{c.blocks.length} in Model View</button>
                )}
                {c.pending ? <span className="badge">Checking…</span> : c.passed ? <span className="badge ok">Pass</span> : <span className={'badge ' + (c.severity === 'Blocking' ? 'bad' : 'warn')}>{c.severity === 'Blocking' ? 'Fail' : 'Review'}</span>}
              </div>
            ))}
          </Card>
        ))}
      </div>
    </div>
  )
}
