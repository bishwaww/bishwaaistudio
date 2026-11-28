import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { api, type Asset, type Brand, type Project, type Scene } from '../api'
import { useLive } from '../store'
import { Badge, Btn, Card, ErrorNote, PageHeader, fmtDate } from '../ui'

export function ProjectList({ title = 'Projects', storyboards = false }: { title?: string; storyboards?: boolean }) {
  const [items, setItems] = useState<Project[]>([])
  const { projectTick } = useLive()
  useEffect(() => { api.get<Project[]>('/projects').then(setItems).catch(() => {}) }, [projectTick])
  return (
    <div>
      <PageHeader title={title} subtitle={storyboards ? 'Open a project to edit its scenes.' : 'Every video project, persisted in SQLite.'}
        actions={<Link to="/projects/new"><Btn variant="gold">+ New project</Btn></Link>} />
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {items.map((p) => (
          <Link key={p.id} to={`/projects/${p.id}`} className="card block p-4 hover:border-electric/60">
            <div className="flex items-start justify-between gap-2">
              <div className="font-semibold">{p.name}</div><Badge status={p.status} />
            </div>
            <div className="muted mt-1 text-xs">{p.brand || 'No brand'} · {p.duration}s · {p.aspect_ratio} · {p.language === 'si' ? 'Sinhala' : 'English'}</div>
            <div className="mt-3 h-1.5 overflow-hidden rounded bg-white/10">
              <div className="h-full bg-electric" style={{ width: `${p.steps_total ? (100 * (p.steps_done || 0)) / p.steps_total : 0}%` }} />
            </div>
            <div className="muted mt-1 text-[11px]">{p.steps_done}/{p.steps_total} steps · {fmtDate(p.created_at)}</div>
          </Link>
        ))}
        {!items.length && <Card><p className="muted text-sm">No projects yet. Create one, or ask the AI Director in Chat.</p></Card>}
      </div>
    </div>
  )
}

const DEFAULT = {
  name: '', brand_id: '' as string | number, objective: 'Brand awareness', product: '', instructions: '', target_audience: '',
  duration: 15, aspect_ratio: '9:16', resolution: 1080, fps: 30, language: 'si', visual_style: 'Modern premium motion graphics',
  voice_type: 'none', music: 'ambient', captions: true, logo: true, call_to_action: '', provider: 'local',
  hardware_profile: 'balanced', budget_usd: 0, automation: 'auto',
}

export function NewProject() {
  const nav = useNavigate()
  const [f, setF] = useState({ ...DEFAULT })
  const [brands, setBrands] = useState<Brand[]>([])
  const [files, setFiles] = useState<Record<string, File[]>>({})
  const [custom, setCustom] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [wss, setWss] = useState<any[]>([])
  const [params] = useSearchParams()
  const onlyWs = params.get('workspace') ? Number(params.get('workspace')) : null
  useEffect(() => { api.get<Brand[]>('/brands').then(setBrands); api.get('/workspaces').then(setWss) }, [])
  const set = (k: string, v: unknown) => setF((o) => ({ ...o, [k]: v }))
  const brandOptions = [...wss.filter((w) => !onlyWs || w.id === onlyWs).map((w) => ({ label: `${w.name}${w.kind === 'work' ? ' (work)' : ''}`, items: brands.filter((b) => b.workspace_id === w.id) })),
    ...(onlyWs ? [] : [{ label: 'Unassigned', items: brands.filter((b) => !b.workspace_id) }])].filter((g) => g.items.length)
  const submit = async () => {
    setErr(null); setBusy(true)
    try {
      const ids: number[] = []
      for (const [kind, list] of Object.entries(files)) for (const file of list) ids.push((await api.upload(file, kind)).id)
      const body = { ...f, brand_id: f.brand_id === '' ? null : Number(f.brand_id), asset_ids: ids, duration: Number(f.duration),
        resolution: Number(f.resolution), fps: Number(f.fps), budget_usd: Number(f.budget_usd) }
      const p = await api.post<Project>('/projects', body)
      nav(`/projects/${p.id}`)
    } catch (e: any) { setErr(e.message) }
    setBusy(false)
  }
  const fileInput = (kind: string, label: string, accept: string, multiple = false) => (
    <label className="field">{label}
      <input type="file" accept={accept} multiple={multiple} onChange={(e) => setFiles((o) => ({ ...o, [kind]: Array.from(e.target.files || []) }))} />
    </label>
  )
  return (
    <div className="max-w-5xl">
      <PageHeader title="New video project" subtitle="Mode A – Free Local Video: Qwen writes, FFmpeg renders real MP4 motion-graphics locally." />
      <ErrorNote error={err} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Brief">
          <div className="grid gap-3">
            <label className="field">Project name *<input value={f.name} onChange={(e) => set('name', e.target.value)} placeholder="Dimbula Tea – Facebook ad" /></label>
            <label className="field">Brand<select value={f.brand_id} onChange={(e) => set('brand_id', e.target.value)}>
              <option value="">— none —</option>{brandOptions.map((g) => <optgroup key={g.label} label={g.label}>{g.items.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</optgroup>)}</select></label>
            <label className="field">Campaign objective<input value={f.objective} onChange={(e) => set('objective', e.target.value)} /></label>
            <label className="field">Product or service<input value={f.product} onChange={(e) => set('product', e.target.value)} /></label>
            <label className="field">Instructions<textarea rows={4} value={f.instructions} onChange={(e) => set('instructions', e.target.value)}
              placeholder="Create a 30-second Sinhala Facebook advertisement using the uploaded product image and logo." /></label>
            <label className="field">Target audience<input value={f.target_audience} onChange={(e) => set('target_audience', e.target.value)} /></label>
            <label className="field">Visual style<input value={f.visual_style} onChange={(e) => set('visual_style', e.target.value)} /></label>
            <label className="field">Call to action<input value={f.call_to_action} onChange={(e) => set('call_to_action', e.target.value)} placeholder="Leave empty to let the Script Writer propose one" /></label>
          </div>
        </Card>
        <div className="grid gap-4">
          <Card title="Format">
            <div className="grid grid-cols-2 gap-3">
              <label className="field">Duration
                <select value={custom ? 'custom' : f.duration} onChange={(e) => { if (e.target.value === 'custom') setCustom(true); else { setCustom(false); set('duration', Number(e.target.value)) } }}>
                  {[5, 10, 15, 30, 60, 90].map((d) => <option key={d} value={d}>{d} seconds</option>)}<option value="custom">Custom…</option></select></label>
              {custom && <label className="field">Custom seconds<input type="number" min={3} max={180} value={f.duration} onChange={(e) => set('duration', e.target.value)} /></label>}
              <label className="field">Aspect ratio<select value={f.aspect_ratio} onChange={(e) => set('aspect_ratio', e.target.value)}>
                <option value="9:16">9:16 – Reels / TikTok / Shorts</option><option value="1:1">1:1 – Facebook / Instagram</option>
                <option value="4:5">4:5 – Social ads</option><option value="16:9">16:9 – YouTube</option></select></label>
              <label className="field">Resolution<select value={f.resolution} onChange={(e) => set('resolution', e.target.value)}>
                <option value={720}>720p</option><option value={1080}>1080p</option><option value={1440}>1440p (advanced)</option></select></label>
              <label className="field">Frame rate<select value={f.fps} onChange={(e) => set('fps', e.target.value)}>
                <option value={24}>24 fps</option><option value={30}>30 fps</option></select></label>
              <label className="field">Language<select value={f.language} onChange={(e) => set('language', e.target.value)}>
                <option value="si">Sinhala</option><option value="en">English</option></select></label>
              <label className="field">Voice<select value={f.voice_type} onChange={(e) => set('voice_type', e.target.value)}>
                <option value="none">No voice-over</option><option value="upload">Uploaded voice-over</option>
                <option value="windows-female">Windows voice – female (English only)</option><option value="windows-male">Windows voice – male (English only)</option></select></label>
              <label className="field">Music<select value={f.music} onChange={(e) => set('music', e.target.value)}>
                <option value="ambient">Original ambient pad (generated)</option><option value="upload">Uploaded licensed track</option><option value="none">None</option></select></label>
              <label className="field">Generation provider<select value={f.provider} onChange={(e) => set('provider', e.target.value)}>
                <option value="local">Local FFmpeg motion engine</option><option value="kling" disabled>Kling – Not Configured</option>
                <option value="runway" disabled>Runway – Not Configured</option><option value="veo" disabled>Google Veo – Not Configured</option></select></label>
              <label className="field">Hardware profile (machine-wide)<select value={f.hardware_profile} onChange={(e) => set('hardware_profile', e.target.value)}>
                <option value="balanced">Balanced (default)</option><option value="eco">Eco</option><option value="performance">Performance</option></select></label>
              <label className="field">Max budget (USD)<input type="number" value={f.budget_usd} disabled title="Paid APIs are disabled" onChange={(e) => set('budget_usd', e.target.value)} /></label>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.captions} onChange={(e) => set('captions', e.target.checked)} />Captions</label>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.logo} onChange={(e) => set('logo', e.target.checked)} />Logo overlay</label>
            </div>
          </Card>
          <Card title="Assets">
            <div className="grid gap-3">
              {fileInput('product', 'Product images', 'image/png,image/jpeg,image/webp', true)}
              {fileInput('logo', 'Logo (PNG with transparency recommended)', 'image/png,image/jpeg,image/webp')}
              {fileInput('voiceover', 'Voice-over audio (MP3/WAV/M4A)', 'audio/*')}
              {fileInput('music', 'Background music (licensed)', 'audio/*')}
              {fileInput('reference', 'Reference images/videos', 'image/*,video/mp4,video/webm,video/quicktime', true)}
            </div>
          </Card>
          <Btn variant="gold" className="py-2.5" onClick={submit} busy={busy} disabled={!f.name.trim()}>Create & start production</Btn>
        </div>
      </div>
    </div>
  )
}

function SceneCard({ s, p, assets, meta, onChange }: { s: Scene; p: Project; assets: Asset[]; meta: any; onChange: (p: Project) => void }) {
  const [d, setD] = useState(s)
  const [busy, setBusy] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => setD(s), [s])
  const act = async (k: string, fn: () => Promise<any>) => {
    setBusy(k); setErr(null)
    try { const r = await fn(); if (r && r.scenes) onChange(r) } catch (e: any) { setErr(e.message) }
    setBusy(null)
  }
  const save = () => act('save', async () => { await api.put(`/projects/${p.id}/scenes/${s.id}`, {
    duration: Number(d.duration), headline: d.headline, voiceover: d.voiceover, description: d.description, camera: d.camera,
    transition: d.transition, ...(d.asset_id ? { asset_id: d.asset_id } : { clear_asset: true }) }); return api.get(`/projects/${p.id}`) })
  const move = (dir: number) => act('move', () => {
    const ids = p.scenes.map((x) => x.id); const i = ids.indexOf(s.id); const j = i + dir
    if (j < 0 || j >= ids.length) return Promise.resolve(null)
    ;[ids[i], ids[j]] = [ids[j], ids[i]]
    return api.post(`/projects/${p.id}/scenes/reorder`, { scene_ids: ids })
  })
  const imgs = assets.filter((a) => ['image', 'product', 'reference'].includes(a.kind) && a.width)
  const ro = s.locked
  return (
    <div className="card p-3">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2"><span className="rounded bg-electric/20 px-2 py-0.5 text-xs font-bold text-electric">Scene {s.order + 1}</span><Badge status={s.locked ? 'approved' : 'draft'} label={s.locked ? 'Locked' : s.status} /></div>
        <div className="flex gap-1 text-xs">
          <button className="rounded bg-white/5 px-2" onClick={() => move(-1)} title="Move up">↑</button>
          <button className="rounded bg-white/5 px-2" onClick={() => move(1)} title="Move down">↓</button>
        </div>
      </div>
      <div className="mt-2 flex gap-3">
        <div className="h-28 w-20 shrink-0 overflow-hidden rounded bg-gradient-to-br from-navy via-electric/40 to-violet/40">
          {d.asset_id && <img src={`/api/media/${d.asset_id}/file`} className="h-full w-full object-cover" alt="" />}
        </div>
        <div className="grid flex-1 gap-2">
          <input disabled={ro} value={d.headline} onChange={(e) => setD({ ...d, headline: e.target.value })} placeholder="On-screen headline" />
          <textarea disabled={ro} rows={2} value={d.voiceover} onChange={(e) => setD({ ...d, voiceover: e.target.value })} placeholder="Voice-over / caption" />
        </div>
      </div>
      <textarea disabled={ro} rows={2} className="mt-2 text-xs" value={d.description} onChange={(e) => setD({ ...d, description: e.target.value })} placeholder="Scene description" />
      <div className="mt-2 grid grid-cols-2 gap-2 text-xs md:grid-cols-4">
        <label className="field">Seconds<input disabled={ro} type="number" step="0.5" min={0.5} value={d.duration} onChange={(e) => setD({ ...d, duration: Number(e.target.value) })} /></label>
        <label className="field">Camera<select disabled={ro} value={d.camera} onChange={(e) => setD({ ...d, camera: e.target.value })}>{meta?.cameras?.map((c: string) => <option key={c}>{c}</option>)}</select></label>
        <label className="field">Transition<select disabled={ro} value={d.transition} onChange={(e) => setD({ ...d, transition: e.target.value })}>{meta?.transitions?.map((c: string) => <option key={c}>{c}</option>)}</select></label>
        <label className="field">Media<select disabled={ro} value={d.asset_id ?? ''} onChange={(e) => setD({ ...d, asset_id: e.target.value ? Number(e.target.value) : null })}>
          <option value="">Generated background</option>{imgs.map((a) => <option key={a.id} value={a.id}>{a.filename}</option>)}</select></label>
      </div>
      {(s.image_prompt || s.video_prompt) && (
        <details className="mt-2 text-xs"><summary className="muted cursor-pointer">Prompts (for image/video providers)</summary>
          <p className="mt-1"><b>Image:</b> {s.image_prompt}</p><p className="mt-1"><b>Video:</b> {s.video_prompt}</p></details>
      )}
      <ErrorNote error={err} />
      <div className="mt-2 flex flex-wrap gap-1.5">
        <Btn disabled={ro} busy={busy === 'save'} onClick={save}>Save</Btn>
        <Btn variant="ghost" disabled={ro} busy={busy === 'regen'} onClick={() => act('regen', () => api.post(`/projects/${p.id}/scenes/${s.id}/regenerate`, {}))}>Regenerate (Qwen)</Btn>
        <Btn variant="ghost" busy={busy === 'dup'} onClick={() => act('dup', () => api.post(`/projects/${p.id}/scenes/${s.id}/duplicate`))}>Duplicate</Btn>
        <Btn variant="ghost" busy={busy === 'lock'} onClick={() => act('lock', async () => { await api.put(`/projects/${p.id}/scenes/${s.id}`, { locked: !s.locked }); return api.get(`/projects/${p.id}`) })}>{s.locked ? 'Unlock' : 'Lock'}</Btn>
        <Btn variant="danger" disabled={ro} busy={busy === 'del'} onClick={() => confirm('Delete this scene?') && act('del', () => api.del(`/projects/${p.id}/scenes/${s.id}`))}>Delete</Btn>
      </div>
    </div>
  )
}

export function ProjectDetail() {
  const { id } = useParams()
  const [p, setP] = useState<Project | null>(null)
  const [meta, setMeta] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [v, setV] = useState(0)
  const { projectTick } = useLive()
  const load = () => api.get<Project>(`/projects/${id}`).then(setP).catch((e) => setErr(e.message))
  useEffect(() => { load() }, [id, projectTick])
  useEffect(() => { api.get('/meta').then(setMeta) }, [])
  if (!p) return <ErrorNote error={err} />
  const act = async (k: string, fn: () => Promise<any>) => {
    setBusy(k); setErr(null)
    try { const r = await fn(); if (r?.scenes) setP(r); setV((x) => x + 1); await load() } catch (e: any) { setErr(e.message) }
    setBusy(null)
  }
  const running = p.tasks.some((t) => ['queued', 'running'].includes(t.status))
  const upload = async (kind: string, file?: File) => { if (file) await act('up', () => api.upload(file, kind, { project_id: p.id })) }
  return (
    <div>
      <PageHeader title={p.name} subtitle={`${p.brand || 'No brand'} · ${p.duration}s · ${p.aspect_ratio} · ${p.resolution}p ${p.fps}fps · ${p.language === 'si' ? 'Sinhala' : 'English'} · Local FFmpeg motion video`}
        actions={<>
          <Badge status={p.status} />
          {!running && <Btn variant="ghost" busy={busy === 'start'} onClick={() => act('start', () => api.post(`/projects/${p.id}/start`))}>{p.tasks.length ? 'Re-run full workflow' : 'Start workflow'}</Btn>}
          {running && <Btn variant="ghost" onClick={() => act('cancel', () => api.post(`/projects/${p.id}/cancel`))}>Cancel</Btn>}
          {running && p.status !== 'paused' && <Btn variant="ghost" onClick={() => act('pause', () => api.post(`/projects/${p.id}/pause`))}>Pause</Btn>}
          {p.status === 'paused' && <Btn variant="ghost" onClick={() => act('resume', () => api.post(`/projects/${p.id}/resume`))}>Resume</Btn>}
        </>} />
      <ErrorNote error={err || (p.error ? `Last error: ${p.error}` : null)} />
      <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
        <div className="space-y-4">
          <Card title={`Storyboard (${p.scenes.length} scenes)`} actions={<>
            <Btn variant="ghost" disabled={running || !p.scenes.length} busy={busy === 'preview'} onClick={() => act('preview', () => api.post(`/projects/${p.id}/preview`))}>Preview (low-res)</Btn>
            <Btn variant="gold" disabled={running || !p.scenes.length} busy={busy === 'render'} onClick={() => act('render', () => api.post(`/projects/${p.id}/render`))}>Render final</Btn></>}>
            {!p.scenes.length && <p className="muted text-sm">Scenes appear here once the Storyboard Artist finishes.</p>}
            <div className="grid gap-3 lg:grid-cols-2">
              {p.scenes.map((s) => <SceneCard key={s.id} s={s} p={p} assets={p.assets} meta={meta} onChange={setP} />)}
            </div>
          </Card>
          {p.script?.lines && (
            <Card title="Script & concept">
              {p.concept?.big_idea && <p className="text-sm"><b>Concept:</b> {p.concept.title} — {p.concept.big_idea}</p>}
              <p className="mt-2 text-sm"><b>Hook:</b> {p.script.hook}</p>
              <ol className="mt-1 list-decimal pl-5 text-sm">{p.script.lines.map((l: string, i: number) => <li key={i}>{l}</li>)}</ol>
              <p className="mt-1 text-sm"><b>CTA:</b> {p.call_to_action}</p>
              {p.research?.summary && <p className="muted mt-2 text-xs"><b>Research (from provided info only, no live web):</b> {p.research.summary}</p>}
            </Card>
          )}
          {p.social?.facebook && (
            <Card title="Social media (prepared, not published)">
              <p className="text-sm"><b>Facebook:</b> {p.social.facebook}</p>
              <p className="mt-1 text-sm"><b>Instagram:</b> {p.social.instagram}</p>
              <p className="mt-1 text-sm"><b>YouTube title:</b> {p.social.youtube_title}</p>
              <p className="mt-1 text-sm text-electric">{(p.social.hashtags || []).join(' ')}</p>
            </Card>
          )}
        </div>
        <div className="space-y-4">
          <Card title="Video">
            {p.output_path ? (
              <>
                <video key={'f' + v + p.output_path} controls className="max-h-[520px] w-full rounded bg-black" src={`/api/projects/${p.id}/video?v=${v}`} />
                <div className="mt-2 flex gap-2">
                  <a href={`/api/projects/${p.id}/video?download=true`}><Btn>Download MP4</Btn></a>
                </div>
                {p.renders[0]?.probe && <p className="muted mt-2 text-xs">{p.renders[0].probe.width}×{p.renders[0].probe.height} · {p.renders[0].probe.fps} fps · {p.renders[0].probe.duration?.toFixed(2)}s · {p.renders[0].encoder} · rendered in {p.renders[0].seconds_taken}s · audio: {p.renders[0].probe.has_audio ? p.renders[0].probe.audio_codec : 'none'}</p>}
              </>
            ) : p.has_preview ? (
              <video key={'p' + v} controls className="w-full rounded bg-black" src={`/api/projects/${p.id}/video?preview=true&v=${v}`} />
            ) : <p className="muted text-sm">No video yet.</p>}
            {p.has_preview && p.output_path && <details className="mt-2 text-xs"><summary className="muted cursor-pointer">Low-res preview</summary>
              <video key={'p2' + v} controls className="mt-1 w-full rounded bg-black" src={`/api/projects/${p.id}/video?preview=true&v=${v}`} /></details>}
            <p className="muted mt-2 text-[11px]">Locally rendered motion graphics (FFmpeg) – not generative cinematic AI video.</p>
          </Card>
          {p.approval && (
            <Card title="Approval">
              <Badge status={p.approval.status} />
              {p.approval.status === 'pending' && <div className="mt-2 flex gap-2">
                <Btn variant="gold" onClick={() => act('ap', () => api.post(`/approvals/${p.approval.id}/approve`))}>Approve</Btn>
                <Btn variant="ghost" onClick={() => act('rj', () => api.post(`/approvals/${p.approval.id}/reject`))}>Request changes</Btn></div>}
              {p.qc_report?.text_review && <p className="muted mt-2 text-xs">QC score {p.qc_report.text_review.score}/10 · {p.qc_report.text_review.verdict}{p.qc_report.text_review.problems?.length ? ' · ' + p.qc_report.text_review.problems.join('; ') : ''}</p>}
            </Card>
          )}
          <Card title="Workflow">
            <ol className="space-y-1.5 text-xs">
              {p.tasks.map((t) => (
                <li key={t.id} className="flex items-center justify-between gap-2">
                  <span className="capitalize">{t.step.replace(/_/g, ' ')}{t.retry_count ? <span className="muted"> (retry {t.retry_count})</span> : null}</span>
                  <span className="flex items-center gap-1"><Badge status={t.status} />
                    {t.status === 'failed' && <button className="text-electric" onClick={() => act('retry', () => api.post(`/tasks/${t.id}/retry`))}>Retry</button>}</span>
                </li>
              ))}
            </ol>
            {p.tasks.filter((t) => t.error && t.status === 'failed').map((t) => <p key={t.id} className="mt-2 text-[11px] text-red-300">[{t.error_code}] {t.error.slice(0, 300)}</p>)}
          </Card>
          <Card title="Project assets">
            <ul className="space-y-1 text-xs">{p.assets.map((a) => <li key={a.id}><span className="rounded bg-white/5 px-1">{a.kind}</span> {a.filename}</li>)}</ul>
            <div className="mt-3 grid gap-2 text-xs">
              {[['product', 'Add product image', 'image/*'], ['logo', 'Add logo', 'image/*'], ['voiceover', 'Add voice-over', 'audio/*'], ['music', 'Add music', 'audio/*']].map(([k, l, acc]) => (
                <label key={k} className="field">{l}<input type="file" accept={acc} onChange={(e) => upload(k, e.target.files?.[0])} /></label>))}
            </div>
            <p className="muted mt-2 text-[11px]">New assets are used on the next render (images: re-run workflow or pick them per scene).</p>
          </Card>
          <Btn variant="danger" disabled={running} onClick={async () => { if (confirm('Delete this project? Original uploads are kept in the Media Library.')) { await api.del(`/projects/${p.id}`); history.back() } }}>Delete project</Btn>
        </div>
      </div>
    </div>
  )
}
