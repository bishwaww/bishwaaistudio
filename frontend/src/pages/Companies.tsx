import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api'
import { Badge, Btn, Card, ErrorNote, PageHeader } from '../ui'

export type Workspace = {
  id: number; name: string; kind: 'own' | 'work'; tagline: string; description: string; services: string[]; color: string
  font: string; folder_path: string; website: string; order: number; has_logo: boolean; folder_online: boolean
  brand_count: number; project_count: number
}

export function WorkspaceLogo({ w, className = 'h-8' }: { w: Pick<Workspace, 'id' | 'name' | 'has_logo' | 'color'>; className?: string }) {
  if (w.has_logo) return <img src={`/api/workspaces/${w.id}/logo`} alt={w.name} className={`${className} w-auto object-contain`} />
  return <span className={`${className} flex aspect-square items-center justify-center rounded-lg text-sm font-bold text-black`} style={{ background: w.color || '#F5B700' }}>{w.name.slice(0, 1)}</span>
}

const EMPTY = { name: '', kind: 'own', tagline: '', description: '', services: [] as string[], color: '#F5B700', font: '', folder_path: '', website: '', order: 9 }

function WorkspaceForm({ initial, onDone }: { initial?: any; onDone: () => void }) {
  const [f, setF] = useState<any>(initial ? { ...initial } : { ...EMPTY })
  const [err, setErr] = useState<string | null>(null)
  const save = async () => {
    setErr(null)
    const body = Object.fromEntries(Object.keys(EMPTY).map((k) => [k, f[k]]))
    try { initial ? await api.put(`/workspaces/${initial.id}`, body) : await api.post('/workspaces', body); onDone() } catch (e: any) { setErr(e.message) }
  }
  return (
    <div className="grid gap-3">
      <ErrorNote error={err} />
      <div className="grid gap-3 md:grid-cols-2">
        <label className="field">Company name<input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label className="field">Type<select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
          <option value="own">My company</option><option value="work">Work (employer)</option></select></label>
        <label className="field md:col-span-2">Tagline<input value={f.tagline} onChange={(e) => setF({ ...f, tagline: e.target.value })} /></label>
        <label className="field">Services (comma-separated)<input value={(f.services || []).join(', ')} onChange={(e) => setF({ ...f, services: e.target.value.split(',').map((s: string) => s.trim()).filter(Boolean) })} /></label>
        <label className="field">Brand colour<div className="flex gap-2"><input type="color" value={f.color} onChange={(e) => setF({ ...f, color: e.target.value })} className="!h-9 !w-12 !p-1" /><input value={f.color} onChange={(e) => setF({ ...f, color: e.target.value })} /></div></label>
        <label className="field">Folder on this PC / external drive<input value={f.folder_path} onChange={(e) => setF({ ...f, folder_path: e.target.value })} placeholder="F:\\Company" /></label>
        <label className="field">Website<input value={f.website} onChange={(e) => setF({ ...f, website: e.target.value })} /></label>
        <label className="field md:col-span-2">About (Claude uses this as context)<textarea rows={3} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
      </div>
      <div className="flex gap-2"><Btn variant="gold" disabled={!f.name.trim()} onClick={save}>Save</Btn><Btn variant="ghost" onClick={onDone}>Cancel</Btn></div>
    </div>
  )
}

export function Companies() {
  const [list, setList] = useState<Workspace[]>([])
  const [adding, setAdding] = useState(false)
  const load = () => api.get<Workspace[]>('/workspaces').then(setList)
  useEffect(() => { load() }, [])
  const own = list.filter((w) => w.kind === 'own'), work = list.filter((w) => w.kind === 'work')
  const tile = (w: Workspace) => (
    <Link key={w.id} to={`/company/${w.id}`} className="card block p-5">
      <div className="flex h-12 items-center"><WorkspaceLogo w={w} className="h-10" /></div>
      <p className="muted mt-3 text-sm">{w.tagline}</p>
      <div className="muted mt-3 flex gap-3 text-xs"><span>{w.brand_count} clients</span><span>{w.project_count} projects</span>
        <span className={w.folder_online ? 'text-ok' : 'text-amber-400'}>{w.folder_path ? (w.folder_online ? 'Folder online' : 'Drive not connected') : 'No folder'}</span></div>
    </Link>)
  return (
    <div className="page">
      <PageHeader title="Companies" subtitle="Your own companies, and your workplace kept separate." actions={<Btn variant="gold" onClick={() => setAdding(true)}>+ Add company</Btn>} />
      {adding && <Card className="mb-4" title="New company"><WorkspaceForm onDone={() => { setAdding(false); load() }} /></Card>}
      <h2 className="muted mb-2 text-xs font-semibold uppercase tracking-widest">My companies</h2>
      <div className="mb-6 grid gap-3 md:grid-cols-2 xl:grid-cols-3">{own.map(tile)}</div>
      <h2 className="muted mb-2 text-xs font-semibold uppercase tracking-widest">Work · employer</h2>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{work.map(tile)}</div>
    </div>
  )
}

export function Company() {
  const { id } = useParams()
  const nav = useNavigate()
  const [w, setW] = useState<any>(null)
  const [all, setAll] = useState<Workspace[]>([])
  const [editing, setEditing] = useState(false)
  const [newClient, setNewClient] = useState({ name: '', folder_path: '' })
  const [err, setErr] = useState<string | null>(null)
  const load = () => api.get(`/workspaces/${id}`).then(setW).catch((e) => setErr(e.message))
  useEffect(() => { load(); api.get<Workspace[]>('/workspaces').then(setAll) }, [id])
  if (!w) return <ErrorNote error={err} />

  const addClient = async () => {
    setErr(null)
    try {
      const b = await api.post('/brands', { name: newClient.name, preferred_language: 'si' })
      await api.patch(`/brands/${b.id}/workspace`, { workspace_id: w.id, folder_path: newClient.folder_path })
      setNewClient({ name: '', folder_path: '' }); load()
    } catch (e: any) { setErr(e.message) }
  }
  const chat = async () => {
    const c = await api.post('/claude/conversations', { title: `${w.name} — chat`, workspace_id: w.id })
    nav(`/claude/${c.id}`)
  }
  return (
    <div className="page">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-4">
          <WorkspaceLogo w={w} className="h-12" />
          <div>
            {!w.has_logo && <h1 className="text-2xl font-semibold">{w.name}</h1>}
            <p className="muted text-sm">{w.tagline}</p>
            <div className="mt-1 flex gap-2"><Badge status={w.kind === 'own' ? 'completed' : 'draft'} label={w.kind === 'own' ? 'My company' : 'Workplace'} />
              {w.folder_path && <Badge status={w.folder_online ? 'completed' : 'paused'} label={w.folder_online ? w.folder_path : `${w.folder_path} — drive not connected`} />}</div>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to={`/projects/new?workspace=${w.id}`}><Btn variant="gold">+ New video</Btn></Link>
          <Btn onClick={chat}>Ask Claude</Btn>
          <Btn variant="ghost" onClick={() => setEditing(!editing)}>Edit company</Btn>
          <Btn variant="danger" onClick={async () => { if (confirm(`Delete the company “${w.name}”? Its clients and projects are kept (moved to Unassigned).`)) { await api.del(`/workspaces/${w.id}`); nav('/companies') } }}>Delete</Btn>
        </div>
      </div>
      <ErrorNote error={err} />
      {editing && <Card className="mb-4" title="Edit company"><WorkspaceForm initial={w} onDone={() => { setEditing(false); load() }} /></Card>}
      {!!w.services?.length && <div className="mb-4 flex flex-wrap gap-2">{w.services.map((s: string) => <span key={s} className="rounded-full border border-gold/30 bg-gold/10 px-3 py-1 text-xs text-gold">{s}</span>)}</div>}
      <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
        <Card title={`Clients (${w.brands.length})`}>
          <div className="grid gap-2 md:grid-cols-2">
            {w.brands.map((b: any) => (
              <div key={b.id} className="flex items-center justify-between rounded-xl border border-white/5 bg-white/[.02] p-3">
                <div className="min-w-0">
                  <Link to={`/brands?open=${b.id}`} className="font-medium hover:text-gold">{b.name}</Link>
                  <div className={`truncate text-[11px] ${b.folder_online ? 'muted' : 'text-amber-400'}`}>{b.folder_path ? (b.folder_online ? b.folder_path : `${b.folder_path} (drive not connected)`) : 'No folder linked'}</div>
                </div>
                <div className="flex shrink-0 items-center gap-1 text-xs">
                  <select className="!w-28 !py-1 text-xs" value={w.id} aria-label="Move to company"
                    onChange={async (e) => { await api.patch(`/brands/${b.id}/workspace`, { workspace_id: Number(e.target.value) }); load() }}>
                    {all.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
                  <button className="px-1.5 text-red-300" title="Delete client" onClick={async () => { if (confirm(`Delete client “${b.name}”? Projects and media files are kept.`)) { await api.del(`/brands/${b.id}`); load() } }}>✕</button>
                </div>
              </div>))}
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <input className="!w-48" placeholder="New client name" value={newClient.name} onChange={(e) => setNewClient({ ...newClient, name: e.target.value })} />
            <input className="!w-64" placeholder="Folder (optional), e.g. F:\\Wyzrex\\Clients\\X" value={newClient.folder_path} onChange={(e) => setNewClient({ ...newClient, folder_path: e.target.value })} />
            <Btn disabled={!newClient.name.trim()} onClick={addClient}>Add client</Btn>
          </div>
        </Card>
        <Card title="Recent projects">
          {w.projects.map((p: any) => <Link key={p.id} to={`/projects/${p.id}`} className="flex justify-between border-t border-white/5 py-2 text-sm first:border-0 hover:text-gold"><span className="truncate">{p.name}</span><Badge status={p.status} /></Link>)}
          {!w.projects.length && <p className="muted text-sm">No projects yet.</p>}
        </Card>
      </div>
    </div>
  )
}
