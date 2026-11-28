import {
  addEdge, Background, Controls, MiniMap, ReactFlow, useEdgesState, useNodesState,
  type Connection, type Edge, type Node,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, STATUS_COLORS, type Agent, type Project } from '../api'
import { useLive } from '../store'
import { Badge, Btn, Card, ErrorNote, PageHeader, fmtDate } from '../ui'

type Kind = 'input' | 'agent' | 'approval'
type NData = { label: string; kind: Kind; agent?: string }
type DefNode = { id: string; type: Kind; agent?: string; position: { x: number; y: number } }
type Def = { nodes: DefNode[]; edges: { source: string; target: string }[] }
type Validation = { ok: boolean; errors: string[]; warnings: string[]; steps: string[]; deps: Record<string, string[]>; approval: boolean }

const baseStyle = { color: '#F8FAFC', borderRadius: 10, fontSize: 12, width: 210, padding: 8 }

function toFlow(def: Def, agents: Agent[]): { nodes: Node<NData>[]; edges: Edge[] } {
  return {
    nodes: def.nodes.map((n) => {
      const a = agents.find((x) => x.code === n.agent)
      const label = n.type === 'input' ? '▶ User Request' : n.type === 'approval' ? '✔ Human Approval' : a ? `${a.name} — ${a.title}` : `⚠ ${n.agent}`
      return {
        id: n.id, position: n.position, type: n.type === 'input' ? 'input' : n.type === 'approval' ? 'output' : 'default',
        data: { label, kind: n.type, agent: n.agent },
      }
    }),
    edges: def.edges.map((e) => ({ id: `${e.source}->${e.target}`, source: e.source, target: e.target, animated: true })),
  }
}

function toDef(nodes: Node<NData>[], edges: Edge[]): Def {
  return {
    nodes: nodes.map((n) => ({ id: n.id, type: n.data.kind, ...(n.data.agent ? { agent: n.data.agent } : {}),
      position: { x: Math.round(n.position.x), y: Math.round(n.position.y) } })),
    edges: edges.map((e) => ({ source: e.source, target: e.target })),
  }
}

export default function Workflow() {
  const { agents } = useLive()
  const [list, setList] = useState<any[]>([])
  const [current, setCurrent] = useState<any>(null)
  const [name, setName] = useState('')
  const [nodes, setNodes, onNodesChange] = useNodesState<Node<NData>>([])
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([])
  const [val, setVal] = useState<Validation | null>(null)
  const [projects, setProjects] = useState<Project[]>([])
  const [projectId, setProjectId] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [msg, setMsg] = useState<string | null>(null)
  const [busy, setBusy] = useState('')
  const [dirty, setDirty] = useState(false)
  const counter = useRef(0)

  const loadList = () => api.get('/workflows').then(setList)
  useEffect(() => { loadList(); api.get<Project[]>('/projects').then(setProjects) }, [])

  const open = useCallback(async (id: number) => {
    const w = await api.get(`/workflows/${id}`)
    setCurrent(w); setName(w.is_template ? `${w.name} (custom)` : w.name)
    const f = toFlow(w.definition, agents)
    setNodes(f.nodes); setEdges(f.edges); setDirty(false); setErr(null); setMsg(null)
  }, [agents, setNodes, setEdges])

  // open the default template first
  const inited = useRef(false)
  useEffect(() => { if (!inited.current && list.length && agents.length) { inited.current = true; open(list[0].id) } }, [list, agents, open])

  // live colouring by agent status + label refresh when agents change
  const styled = useMemo(() => nodes.map((n) => {
    if (n.data.kind !== 'agent') return { ...n, style: { ...baseStyle, background: '#1E293B', border: '1px solid #D4AF37', color: '#D4AF37' } }
    const a = agents.find((x) => x.code === n.data.agent)
    const c = STATUS_COLORS[a?.status || 'idle'] || '#64748b'
    const bad = val && !val.ok && val.errors.some((e) => e.includes(`(${n.data.agent})`) || e.includes(`'${n.data.agent}'`))
    return { ...n, style: { ...baseStyle, background: '#111827', border: `2px solid ${bad ? '#ef4444' : c}`, opacity: a?.lifecycle === 'active' ? 1 : 0.5 } }
  }), [nodes, agents, val])

  // debounced validation on every change
  const def = useMemo(() => toDef(nodes, edges), [nodes, edges])
  useEffect(() => {
    if (!nodes.length) { setVal(null); return }
    const t = setTimeout(() => api.post<Validation>('/workflows/validate', { definition: def }).then(setVal).catch(() => {}), 350)
    return () => clearTimeout(t)
  }, [def, nodes.length])

  const onConnect = useCallback((c: Connection) => { setEdges((es) => addEdge({ ...c, animated: true }, es)); setDirty(true) }, [setEdges])

  const addNode = (kind: Kind, agent?: Agent) => {
    if (kind === 'agent' && nodes.some((n) => n.data.agent === agent!.code)) { setErr(`${agent!.name} is already in this workflow`); return }
    if (kind === 'input' && nodes.some((n) => n.data.kind === 'input')) { setErr('Only one Input node is allowed'); return }
    counter.current += 1
    const id = `${kind}_${agent?.code ?? ''}_${Date.now().toString(36)}${counter.current}`
    const maxY = nodes.reduce((m, n) => Math.max(m, n.position.y), 0)
    const label = kind === 'input' ? '▶ User Request' : kind === 'approval' ? '✔ Human Approval' : `${agent!.name} — ${agent!.title}`
    setNodes((ns) => [...ns, { id, position: { x: 80 + (counter.current % 3) * 60, y: maxY + 100 }, type: kind === 'input' ? 'input' : kind === 'approval' ? 'output' : 'default',
      data: { label, kind, agent: agent?.code } }])
    setDirty(true); setErr(null)
  }

  const blank = () => {
    setCurrent(null); setName('New workflow')
    setNodes([{ id: 'input', position: { x: 0, y: 0 }, type: 'input', data: { label: '▶ User Request', kind: 'input' } }])
    setEdges([]); setDirty(true); setMsg(null); setErr(null)
  }

  const save = async () => {
    setBusy('save'); setErr(null); setMsg(null)
    try {
      const w = await api.post('/workflows', { name, definition: def })
      await loadList(); await open(w.id); setMsg(`Saved “${w.name}” as version ${w.version}`)
    } catch (e: any) { setErr(e.message) }
    setBusy('')
  }

  const run = async () => {
    if (!current || dirty) { setErr('Save the workflow before running it'); return }
    setBusy('run'); setErr(null); setMsg(null)
    try {
      const r = await api.post(`/projects/${projectId}/run-workflow/${current.id}`)
      await open(current.id); setMsg(`Started ${r.steps.length} tasks on project #${projectId}.`)
    } catch (e: any) { setErr(e.message) }
    setBusy('')
  }

  const remove = async () => {
    if (!current || current.is_template || !confirm(`Delete workflow “${current.name}” and all its versions?`)) return
    try { await api.del(`/workflows/${current.id}`); setCurrent(null); await loadList() } catch (e: any) { setErr(e.message) }
  }

  const inGraph = new Set(nodes.map((n) => n.data.agent))
  const activeAgents = agents.filter((a) => a.lifecycle === 'active')

  return (
    <div className="flex h-full flex-col">
      <PageHeader title="Workflow Builder" subtitle="Drag to arrange, connect handles to hand work over, select + Delete/Backspace to remove. Every change is validated by the backend." />
      <ErrorNote error={err} />
      {msg && <div className="mb-3 rounded-lg border border-ok/40 bg-ok/10 px-3 py-2 text-sm text-green-300">{msg}</div>}
      <div className="grid min-h-0 flex-1 gap-3 xl:grid-cols-[220px_1fr_300px]">
        {/* left: workflows + palette */}
        <div className="card space-y-4 overflow-y-auto p-3 text-sm">
          <div>
            <div className="muted mb-1 text-xs uppercase">Workflows</div>
            {list.map((w) => (
              <button key={w.id} onClick={() => open(w.id)} className={`block w-full rounded px-2 py-1 text-left hover:bg-white/5 ${current?.name === w.name ? 'bg-white/10' : ''}`}>
                {w.name} <span className="muted text-[10px]">{w.is_template ? 'template' : `v${w.version}`}{!w.valid && ' ⚠'}</span>
              </button>))}
            <button onClick={blank} className="mt-1 text-xs text-electric">+ New blank workflow</button>
          </div>
          <div>
            <div className="muted mb-1 text-xs uppercase">Add node</div>
            <button onClick={() => addNode('input')} className="block w-full rounded px-2 py-1 text-left text-gold hover:bg-white/5">▶ Input (user request)</button>
            <button onClick={() => addNode('approval')} className="block w-full rounded px-2 py-1 text-left text-gold hover:bg-white/5">✔ Human approval</button>
            {activeAgents.map((a) => (
              <button key={a.code} disabled={inGraph.has(a.code)} onClick={() => addNode('agent', a)}
                className="block w-full rounded px-2 py-1 text-left hover:bg-white/5 disabled:opacity-30">
                {a.name} <span className="muted text-[10px]">{a.title}{!a.builtin && ' · hired'}</span></button>))}
            <Link to="/hire" className="mt-1 block text-xs text-electric">+ Hire an employee</Link>
          </div>
        </div>

        {/* canvas */}
        <div className="card flex min-h-[520px] flex-col overflow-hidden">
          <div className="flex flex-wrap items-center gap-2 border-b border-white/10 p-2">
            <input className="!w-64" value={name} onChange={(e) => { setName(e.target.value); setDirty(true) }} placeholder="Workflow name" aria-label="Workflow name" />
            <Btn variant="gold" busy={busy === 'save'} disabled={!val?.ok || !name.trim()} onClick={save}>{current && !current.is_template && name === current.name ? 'Save new version' : 'Save'}</Btn>
            {current && !current.is_template && <Btn variant="ghost" onClick={remove}>Delete</Btn>}
            <span className="mx-1 h-5 w-px bg-white/10" />
            <select className="!w-56" value={projectId} onChange={(e) => setProjectId(e.target.value)} aria-label="Project to run on">
              <option value="">Run on project…</option>{projects.map((p) => <option key={p.id} value={p.id}>#{p.id} {p.name}</option>)}</select>
            <Btn busy={busy === 'run'} disabled={!projectId || !current || dirty || !val?.ok} onClick={run} title={dirty ? 'Save first' : ''}>Run</Btn>
            {dirty && <span className="muted text-xs">unsaved changes</span>}
          </div>
          <div className="min-h-0 flex-1">
            <ReactFlow nodes={styled} edges={edges} onNodesChange={(c) => { onNodesChange(c); if (c.toArray().some((x) => x.type !== 'select' && x.type !== 'dimensions')) setDirty(true) }}
              onEdgesChange={(c) => { onEdgesChange(c); if (c.toArray().some((x) => x.type === 'remove')) setDirty(true) }}
              onConnect={onConnect} deleteKeyCode={['Backspace', 'Delete']} fitView proOptions={{ hideAttribution: true }}>
              <Background /><Controls /><MiniMap pannable zoomable nodeColor="#3B82F6" maskColor="rgba(11,17,32,.7)" />
            </ReactFlow>
          </div>
        </div>

        {/* right: validation, versions, history */}
        <div className="space-y-3 overflow-y-auto">
          <Card title="Validation" actions={val && <Badge status={val.ok ? 'completed' : 'failed'} label={val.ok ? 'Valid' : `${val.errors.length} error(s)`} />}>
            {!val && <p className="muted text-xs">Add nodes to validate.</p>}
            {val?.errors.map((e, i) => <p key={i} className="mb-1 text-xs text-red-300">✕ {e}</p>)}
            {val?.warnings.map((w, i) => <p key={i} className="mb-1 text-xs text-amber-300">! {w}</p>)}
            {val?.ok && (
              <div className="mt-2 text-xs">
                <div className="muted mb-1">Execution order ({val.steps.length} tasks{val.approval ? ' + approval gate' : ', no approval gate'}):</div>
                <ol className="list-decimal pl-4">{val.steps.map((s) => <li key={s}>{agents.find((a) => a.code === s)?.name ?? s}
                  {val.deps[s]?.length ? <span className="muted"> ← {val.deps[s].map((d) => agents.find((a) => a.code === d)?.name ?? d).join(', ')}</span> : <span className="muted"> ← request</span>}</li>)}</ol>
              </div>)}
          </Card>
          {current && (
            <Card title={`Versions of “${current.name}”`}>
              {current.versions.map((v: any) => (
                <button key={v.id} onClick={() => open(v.id)} className={`block w-full text-left text-xs ${v.id === current.id ? 'text-electric' : ''}`}>v{v.version} · {fmtDate(v.created_at)}</button>))}
            </Card>)}
          {current && (
            <Card title="Execution history">
              {!current.executions.length && <p className="muted text-xs">Not run yet.</p>}
              {current.executions.map((x: any) => (
                <Link key={x.id} to={`/projects/${x.project_id}`} className="flex items-center justify-between py-1 text-xs">
                  <span>#{x.id} · {x.project_name}</span><Badge status={x.status === 'running' ? 'running' : x.status} /></Link>))}
            </Card>)}
          <Card title="Rules">
            <ul className="muted list-disc space-y-1 pl-4 text-[11px]">
              <li>One Input node; every node must be reachable from it; no loops (failed steps use retries instead).</li>
              <li>Each employee once per workflow. Paused employees can’t be used.</li>
              <li>A step waits for all steps connected into it. Branches are allowed, but local AI and rendering still run one job at a time.</li>
              <li>Quality Control needs the Video Editor upstream.</li>
              <li>Hired employees receive their upstream colleagues’ results as input.</li>
              <li>Conditional, scheduled and webhook triggers are not supported yet.</li>
            </ul>
          </Card>
        </div>
      </div>
    </div>
  )
}
