import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Asset, type Brand } from '../api'
import { useLive } from '../store'
import { Badge, Btn, Card, ErrorNote, PageHeader, fmtDate } from '../ui'

const BRAND_FIELDS: [string, string, boolean?][] = [
  ['company_details', 'Company details', true], ['product_info', 'Product information', true], ['product_prices', 'Product prices'],
  ['contact_numbers', 'Contact numbers'], ['website', 'Website'], ['target_audience', 'Target audience', true],
  ['brand_voice', 'Brand voice', true], ['guidelines', 'Advertising guidelines', true], ['approved_claims', 'Approved claims', true],
  ['prohibited_content', 'Prohibited content', true], ['character_references', 'Character references', true], ['typography', 'Typography'],
]

export function Brands() {
  const [list, setList] = useState<Brand[]>([])
  const [sel, setSel] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [doc, setDoc] = useState({ title: '', content: '' })
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<any[]>([])
  const load = () => api.get<Brand[]>('/brands').then(setList)
  const open = (id: number) => api.get(`/brands/${id}`).then(setSel)
  useEffect(() => { load(); const o = new URLSearchParams(location.search).get('open'); if (o) open(Number(o)) }, [])
  const save = async () => {
    setErr(null)
    try {
      const body = Object.fromEntries(Object.entries(sel).filter(([k]) => !['id', 'created_at', 'docs', 'assets', 'projects', 'doc_count', 'asset_count'].includes(k)))
      if (sel.id) await api.put(`/brands/${sel.id}`, body); else { const b = await api.post('/brands', body); await open(b.id) }
      load()
    } catch (e: any) { setErr(e.message) }
  }
  const set = (k: string, v: unknown) => setSel((o: any) => ({ ...o, [k]: v }))
  return (
    <div>
      <PageHeader title="Brand Memory" subtitle="Persistent brand profiles. Example brands are intentionally empty — no invented prices, logos or contacts."
        actions={<Btn variant="gold" onClick={() => setSel({ name: '', colors: [], social_links: [], preferred_language: 'si', docs: [], assets: [], projects: [] })}>+ New brand</Btn>} />
      <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
        <div className="card p-2">{list.map((b) => (
          <button key={b.id} onClick={() => open(b.id)} className={`block w-full rounded-md px-3 py-2 text-left text-sm hover:bg-white/5 ${sel?.id === b.id ? 'bg-white/10' : ''}`}>
            {b.name}<div className="muted text-[11px]">{b.doc_count} docs · {b.asset_count} assets</div></button>))}</div>
        {sel && (
          <div className="space-y-4">
            <Card title={sel.id ? sel.name : 'New brand'} actions={<Btn onClick={save}>Save</Btn>}>
              <ErrorNote error={err} />
              <div className="grid gap-3 md:grid-cols-2">
                <label className="field">Brand name<input value={sel.name} onChange={(e) => set('name', e.target.value)} /></label>
                <label className="field">Preferred language<select value={sel.preferred_language} onChange={(e) => set('preferred_language', e.target.value)}><option value="si">Sinhala</option><option value="en">English</option></select></label>
                <label className="field">Brand colours (hex, comma-separated — used as video palette)<input value={(sel.colors || []).join(', ')} onChange={(e) => set('colors', e.target.value.split(',').map((s) => s.trim()).filter(Boolean))} placeholder="#0B1120, #3B82F6, #D4AF37" /></label>
                <label className="field">Social links (comma-separated)<input value={(sel.social_links || []).join(', ')} onChange={(e) => set('social_links', e.target.value.split(',').map((s) => s.trim()).filter(Boolean))} /></label>
                {BRAND_FIELDS.map(([k, l, big]) => (
                  <label key={k} className="field">{l}{big ? <textarea rows={2} value={sel[k] || ''} onChange={(e) => set(k, e.target.value)} /> : <input value={sel[k] || ''} onChange={(e) => set(k, e.target.value)} />}</label>))}
              </div>
            </Card>
            {sel.id && (
              <>
                <Card title="Logos & product images">
                  <div className="flex flex-wrap gap-3">
                    {sel.assets.map((a: Asset) => (
                      <div key={a.id} className="w-24 text-center text-[11px]">
                        {a.width ? <img src={`/api/media/${a.id}/file`} className="h-20 w-24 rounded bg-white/5 object-contain" alt="" /> : <div className="h-20 rounded bg-white/5" />}
                        <span className="rounded bg-white/5 px-1">{a.kind}</span></div>))}
                  </div>
                  <div className="mt-3 grid grid-cols-2 gap-3 text-xs">
                    {['logo', 'product'].map((k) => <label key={k} className="field">Upload {k}<input type="file" accept="image/*" onChange={async (e) => { const f = e.target.files?.[0]; if (f) { await api.upload(f, k, { brand_id: sel.id }); open(sel.id) } }} /></label>)}
                  </div>
                </Card>
                <Card title="Knowledge documents (SQLite FTS5)">
                  <div className="flex gap-2"><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search brand knowledge…" />
                    <Btn variant="ghost" onClick={async () => setHits(await api.get(`/brands/${sel.id}/search?q=${encodeURIComponent(q)}`))}>Search</Btn></div>
                  {hits.map((h) => <p key={h.doc_id} className="mt-1 text-xs"><b>{h.title}</b>: {h.snippet}</p>)}
                  <ul className="mt-3 space-y-2 text-sm">{sel.docs.map((d: any) => (
                    <li key={d.id} className="rounded bg-white/5 p-2"><div className="flex justify-between"><b>{d.title}</b>
                      <button className="text-xs text-red-300" onClick={async () => { await api.del(`/brands/${sel.id}/docs/${d.id}`); open(sel.id) }}>Delete</button></div>
                      <p className="muted text-xs">{d.content.slice(0, 240)}</p></li>))}</ul>
                  <div className="mt-3 grid gap-2">
                    <input value={doc.title} onChange={(e) => setDoc({ ...doc, title: e.target.value })} placeholder="Document title" />
                    <textarea rows={3} value={doc.content} onChange={(e) => setDoc({ ...doc, content: e.target.value })} placeholder="Product facts, approved scripts, guidelines…" />
                    <Btn variant="ghost" disabled={!doc.title || !doc.content} onClick={async () => { await api.post(`/brands/${sel.id}/docs`, doc); setDoc({ title: '', content: '' }); open(sel.id) }}>Add document</Btn>
                  </div>
                </Card>
                <Card title="Historical projects">{sel.projects.map((p: any) => <Link key={p.id} to={`/projects/${p.id}`} className="mr-3 text-sm text-electric">{p.name}</Link>)}{!sel.projects.length && <span className="muted text-sm">None yet</span>}</Card>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  )
}

export function Media() {
  const [list, setList] = useState<Asset[]>([])
  const [kind, setKind] = useState('')
  const [up, setUp] = useState('product')
  const [err, setErr] = useState<string | null>(null)
  const load = () => api.get<Asset[]>(`/media${kind ? `?kind=${kind}` : ''}`).then(setList)
  useEffect(() => { load() }, [kind])
  return (
    <div>
      <PageHeader title="Media Library" subtitle="Uploads are validated (type, content, size) and stored under storage/uploads with random names. Cleanup never removes originals." />
      <ErrorNote error={err} />
      <Card className="mb-4">
        <div className="flex flex-wrap items-end gap-3">
          <label className="field w-48">Filter<select value={kind} onChange={(e) => setKind(e.target.value)}><option value="">All</option>{['product', 'image', 'logo', 'voiceover', 'music', 'reference', 'video', 'font'].map((k) => <option key={k}>{k}</option>)}</select></label>
          <label className="field w-48">Upload as<select value={up} onChange={(e) => setUp(e.target.value)}>{['product', 'image', 'logo', 'voiceover', 'music', 'reference', 'video', 'font'].map((k) => <option key={k}>{k}</option>)}</select></label>
          <label className="field w-72">File<input type="file" onChange={async (e) => { const f = e.target.files?.[0]; if (!f) return; setErr(null); try { await api.upload(f, up); load() } catch (x: any) { setErr(x.message) } }} /></label>
        </div>
      </Card>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
        {list.map((a) => (
          <div key={a.id} className="card p-2 text-xs">
            {a.mime.startsWith('image') ? <img src={`/api/media/${a.id}/file`} className="h-28 w-full rounded bg-white/5 object-contain" alt="" />
              : a.mime.startsWith('audio') ? <audio controls className="w-full" src={`/api/media/${a.id}/file`} />
                : <div className="flex h-28 items-center justify-center rounded bg-white/5">{a.kind}</div>}
            <div className="mt-1 truncate" title={a.filename}>{a.filename}</div>
            <div className="muted">{a.kind} · {(a.size_bytes / 1e6).toFixed(2)} MB{a.width ? ` · ${a.width}×${a.height}` : ''}{a.duration ? ` · ${a.duration.toFixed(1)}s` : ''}</div>
            <button className="mt-1 text-red-300" onClick={async () => { if (!confirm('Permanently delete this file from disk?')) return; try { await api.del(`/media/${a.id}`); load() } catch (x: any) { setErr(x.message) } }}>Delete</button>
          </div>
        ))}
      </div>
    </div>
  )
}

export function Approvals() {
  const [list, setList] = useState<any[]>([])
  const { projectTick } = useLive()
  const load = () => api.get('/approvals').then(setList)
  useEffect(() => { load() }, [projectTick])
  return (
    <div>
      <PageHeader title="Approval Center" subtitle="Nothing is exported or published externally without your approval." />
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {list.map((a) => (
          <Card key={a.id} title={<Link to={`/projects/${a.project_id}`}>{a.project_name}</Link>} actions={<Badge status={a.status} />}>
            {a.output_path && <video controls className="max-h-72 w-full rounded bg-black" src={`/api/projects/${a.project_id}/video`} />}
            <p className="muted mt-2 text-xs">{a.kind.replace('_', ' ')} · {fmtDate(a.created_at)}</p>
            {a.status === 'pending' && <div className="mt-2 flex gap-2">
              <Btn variant="gold" onClick={async () => { await api.post(`/approvals/${a.id}/approve`); load() }}>Approve</Btn>
              <Btn variant="ghost" onClick={async () => { await api.post(`/approvals/${a.id}/reject`); load() }}>Request changes</Btn></div>}
          </Card>
        ))}
        {!list.length && <Card><p className="muted text-sm">No approvals yet.</p></Card>}
      </div>
    </div>
  )
}

export function Calendar() {
  const [list, setList] = useState<any[]>([])
  const [brands, setBrands] = useState<Brand[]>([])
  const [f, setF] = useState({ title: '', brand_id: '', run_at: '', recurrence: 'none', duration: 15, language: 'si', instructions: '' })
  const [err, setErr] = useState<string | null>(null)
  const load = () => api.get('/schedule').then(setList)
  useEffect(() => { load(); api.get<Brand[]>('/brands').then(setBrands) }, [])
  const add = async () => {
    setErr(null)
    try {
      await api.post('/schedule', { title: f.title, brand_id: f.brand_id ? Number(f.brand_id) : null, run_at: new Date(f.run_at).toISOString(), recurrence: f.recurrence,
        project_template: { duration: Number(f.duration), language: f.language, instructions: f.instructions, brand_id: f.brand_id ? Number(f.brand_id) : null } })
      load()
    } catch (e: any) { setErr(e.message) }
  }
  const byDay: Record<string, any[]> = {}
  list.forEach((s) => { const d = new Date(s.run_at).toLocaleDateString('en-GB', { timeZone: 'Asia/Colombo', weekday: 'short', day: 'numeric', month: 'short' }); (byDay[d] ||= []).push(s) })
  return (
    <div>
      <PageHeader title="Content Calendar" subtitle="Times shown in Asia/Colombo. Scheduled production only runs while this laptop and app are on; missed jobs are flagged on restart and never auto-run late." />
      <ErrorNote error={err} />
      <div className="grid gap-4 lg:grid-cols-[360px_1fr]">
        <Card title="Schedule a production">
          <div className="grid gap-3">
            <label className="field">Title<input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></label>
            <label className="field">Brand<select value={f.brand_id} onChange={(e) => setF({ ...f, brand_id: e.target.value })}><option value="">—</option>{brands.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></label>
            <label className="field">Run at<input type="datetime-local" value={f.run_at} onChange={(e) => setF({ ...f, run_at: e.target.value })} /></label>
            <label className="field">Recurrence<select value={f.recurrence} onChange={(e) => setF({ ...f, recurrence: e.target.value })}>{['none', 'daily', 'weekly', 'monthly'].map((r) => <option key={r}>{r}</option>)}</select></label>
            <div className="grid grid-cols-2 gap-2">
              <label className="field">Seconds<select value={f.duration} onChange={(e) => setF({ ...f, duration: Number(e.target.value) })}>{[5, 10, 15, 30, 60].map((d) => <option key={d}>{d}</option>)}</select></label>
              <label className="field">Language<select value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })}><option value="si">Sinhala</option><option value="en">English</option></select></label>
            </div>
            <label className="field">Instructions<textarea rows={3} value={f.instructions} onChange={(e) => setF({ ...f, instructions: e.target.value })} /></label>
            <Btn variant="gold" onClick={add} disabled={!f.title || !f.run_at}>Schedule</Btn>
            <p className="muted text-[11px]">Publishing to Facebook/Instagram/YouTube/TikTok is separate and not connected.</p>
          </div>
        </Card>
        <div className="space-y-3">
          {Object.entries(byDay).map(([d, items]) => (
            <Card key={d} title={d}>
              {items.map((s) => (
                <div key={s.id} className="flex items-center justify-between border-t border-white/5 py-2 text-sm first:border-0">
                  <div>{new Date(s.run_at).toLocaleTimeString('en-GB', { timeZone: 'Asia/Colombo', hour: '2-digit', minute: '2-digit' })} · {s.title} <span className="muted text-xs">({s.recurrence})</span>
                    {s.project_id && <Link className="ml-2 text-xs text-electric" to={`/projects/${s.project_id}`}>project #{s.project_id}</Link>}</div>
                  <div className="flex items-center gap-2"><Badge status={s.status === 'scheduled' ? 'queued' : s.status === 'missed' ? 'failed' : s.status === 'done' ? 'completed' : 'cancelled'} label={s.status} />
                    {['scheduled', 'missed'].includes(s.status) && <button className="text-xs text-electric" onClick={async () => { await api.post(`/schedule/${s.id}/run`); load() }}>Run now</button>}
                    {s.status === 'scheduled' && <button className="text-xs" onClick={async () => { await api.del(`/schedule/${s.id}`); load() }}>Cancel</button>}</div>
                </div>))}
            </Card>
          ))}
          {!list.length && <Card><p className="muted text-sm">Nothing scheduled.</p></Card>}
        </div>
      </div>
    </div>
  )
}

export function Logs() {
  const [list, setList] = useState<any[]>([])
  const [kind, setKind] = useState('')
  const { feed } = useLive()
  useEffect(() => { api.get(`/logs?limit=300${kind ? `&kind=${kind}` : ''}`).then(setList) }, [kind, feed.length])
  return (
    <div>
      <PageHeader title="Activity Logs" subtitle="Persisted audit log of every task, render, upload, setting change and error." actions={
        <select value={kind} onChange={(e) => setKind(e.target.value)} className="w-40">{['', 'task', 'workflow', 'render', 'error', 'resource', 'recovery', 'media', 'agent', 'settings', 'approval', 'schedule'].map((k) => <option key={k} value={k}>{k || 'all'}</option>)}</select>} />
      <div className="card divide-y divide-white/5 text-sm">
        {list.map((l) => (
          <div key={l.id} className="flex gap-3 px-4 py-2">
            <span className="muted w-40 shrink-0 text-xs">{fmtDate(l.created_at)}</span>
            <span className={`w-20 shrink-0 text-xs ${l.kind === 'error' ? 'text-red-300' : 'text-electric'}`}>{l.kind}</span>
            <span className="muted w-28 shrink-0 text-xs">{l.agent}{l.project_id ? ` #${l.project_id}` : ''}</span>
            <span className="text-xs">{l.message}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
