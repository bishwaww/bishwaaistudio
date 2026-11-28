import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Project } from '../api'
import { useLive } from '../store'
import { Badge, Btn, Card, ErrorNote, Meter, PageHeader, Stat, fmtDate } from '../ui'
import { ClaudeSettingsCard } from './Extras'
import { WorkspaceLogo, type Workspace } from './Companies'

function useHardware(ms = 3000) {
  const [h, setH] = useState<any>(null)
  useEffect(() => {
    let alive = true
    const tick = () => { if (!document.hidden) api.get('/hardware').then((x) => alive && setH(x)).catch(() => {}) }
    tick(); const t = setInterval(tick, ms)
    return () => { alive = false; clearInterval(t) }
  }, [ms])
  return h
}

export function Dashboard() {
  const h = useHardware(5000)
  const { agents, feed, health } = useLive()
  const [projects, setProjects] = useState<Project[]>([])
  const { projectTick } = useLive()
  useEffect(() => { api.get('/projects').then(setProjects) }, [projectTick])
  const busy = agents.filter((a) => !['idle', 'offline', 'completed'].includes(a.status))
  const [ws, setWs] = useState<Workspace[]>([])
  useEffect(() => { api.get<Workspace[]>('/workspaces').then(setWs).catch(() => {}) }, [])
  const hour = new Date().getHours()
  const greet = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
  const ACTIONS: [string, string, string][] = [['/claude', 'Chat with Claude', 'Scripts, proposals, code, ideas'],
    ['/projects/new', 'New video', 'Ad, reel or explainer'], ['/office', 'AI Office', 'Watch your team work'], ['/browser', 'Browser', 'Research & social']]
  return (
    <div className="page">
      <div className="mb-6">
        <h1 className="text-3xl font-semibold tracking-tight">{greet}, <span className="gold-text">Bishwa</span></h1>
        <p className="muted mt-1 text-sm">Brain: {health?.brain ?? '…'}{health && !health.claude_active && health.claude_reason ? ` — ${health.claude_reason}` : ''}</p>
      </div>
      {health && !health.claude_active && !health.model_installed && <ErrorNote error={`No AI brain available: set up Claude in Settings, or start Ollama (${health.ollama ? 'model missing' : 'not running'}).`} />}
      <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {ACTIONS.map(([to, t, s]) => (
          <Link key={to} to={to} className="card group p-4">
            <div className="font-medium group-hover:text-gold">{t}</div><div className="muted mt-0.5 text-xs">{s}</div>
          </Link>))}
      </div>
      <div className="mb-5 grid gap-3 md:grid-cols-3">
        {ws.map((w) => (
          <Link key={w.id} to={`/company/${w.id}`} className="card flex items-center justify-between p-4">
            <span className="flex items-center gap-2"><WorkspaceLogo w={w} className="h-7" />{!w.has_logo && <span className="font-semibold">{w.name}</span>}</span>
            <span className="muted text-xs">{w.brand_count} clients · {w.project_count} projects{w.kind === 'work' ? ' · work' : ''}</span>
          </Link>))}
      </div>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Projects" value={projects.length} sub={`${projects.filter((p) => p.status === 'in_production').length} in production`} />
        <Stat label="Awaiting approval" value={projects.filter((p) => p.status === 'awaiting_approval').length} color="#F5B700" />
        <Stat label="Active employees" value={`${busy.length}/${agents.length}`} sub="working now" color="#FFCB2E" />
        <Stat label="Local model" value={h?.ollama?.loaded?.[0]?.name || (h?.ollama?.reachable ? 'idle (unloaded)' : 'offline')} sub={h?.last_tokens_per_second ? `${h.last_tokens_per_second} tok/s last call` : ''} color="#22C55E" />
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card title="Recent projects" className="lg:col-span-2">
          {projects.slice(0, 8).map((p) => (
            <Link to={`/projects/${p.id}`} key={p.id} className="flex items-center justify-between border-t border-white/5 py-2 text-sm first:border-0">
              <span>{p.name} <span className="muted text-xs">· {p.duration}s {p.aspect_ratio}</span></span><Badge status={p.status} />
            </Link>))}
          {!projects.length && <p className="muted text-sm">No projects yet.</p>}
        </Card>
        <Card title="Machine">
          {h ? <div className="space-y-3 text-xs">
            <div>RAM {h.ram_used_gb}/{h.ram_total_gb} GB<Meter value={h.ram_used_gb} max={h.ram_total_gb} color={h.ram_percent > 85 ? '#ef4444' : '#F5B700'} /></div>
            <div>VRAM {h.gpu.used_mb}/{h.gpu.total_mb} MB<Meter value={h.gpu.used_mb} max={h.gpu.total_mb} color="#FFCB2E" /></div>
            <div>CPU {h.cpu_percent}%<Meter value={h.cpu_percent} max={100} color="#22C55E" /></div>
            <div className="muted">GPU {h.gpu.temperature_c}°C · profile {h.profile} · disk free {h.disk_free_gb} GB</div>
          </div> : <p className="muted text-sm">Loading…</p>}
        </Card>
        <Card title="Live activity" className="lg:col-span-3">
          <div className="max-h-56 space-y-1 overflow-y-auto text-xs">
            {feed.filter((e) => e.kind === 'log' || e.kind === 'handover').map((e, i) => (
              <div key={i}><span className="muted">{new Date(e.ts).toLocaleTimeString()}</span> {e.kind === 'handover' ? `🤝 ${e.data.from} → ${e.data.to} (project ${e.data.project_id})` : e.data.message}</div>))}
            {!feed.length && <p className="muted">Waiting for events…</p>}
          </div>
        </Card>
      </div>
    </div>
  )
}

export function Hardware() {
  const h = useHardware(2000)
  if (!h) return <p className="muted">Loading…</p>
  const g = h.gpu
  return (
    <div>
      <PageHeader title="Hardware Monitor" subtitle={`psutil + ${g.source === 'nvml' ? 'NVIDIA Management Library' : g.source}. Updates every 2 s while visible.`} />
      {!h.accepting_heavy_jobs && <ErrorNote error={`Heavy jobs paused: ${h.pressure_reason}`} />}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="CPU" value={`${h.cpu_percent}%`} sub={`${h.cpu_count} threads`} />
        <Stat label="RAM used" value={`${h.ram_used_gb} GB`} sub={`${h.ram_available_gb} GB available of ${h.ram_total_gb}`} color={h.ram_percent > 85 ? '#ef4444' : '#F5B700'} />
        <Stat label="VRAM used" value={`${g.used_mb} MB`} sub={`${g.free_mb} MB free of ${g.total_mb}`} color="#8B5CF6" />
        <Stat label="GPU" value={`${g.temperature_c ?? '?'}°C`} sub={`${g.util_percent}% util · driver ${g.driver}`} color={g.temperature_c > 85 ? '#ef4444' : '#22C55E'} />
      </div>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card title={g.name}>
          <div className="space-y-3 text-sm">
            <div>RAM {h.ram_percent}%<Meter value={h.ram_percent} max={100} color={h.ram_percent > 85 ? '#ef4444' : '#F5B700'} /></div>
            <div>VRAM {Math.round(100 * g.used_mb / g.total_mb)}%<Meter value={g.used_mb} max={g.total_mb} color="#8B5CF6" /></div>
            <div>GPU utilisation {g.util_percent}%<Meter value={g.util_percent} max={100} color="#f59e0b" /></div>
            <div>Disk free {h.disk_free_gb} / {h.disk_total_gb} GB<Meter value={h.disk_total_gb - h.disk_free_gb} max={h.disk_total_gb} color="#22C55E" /></div>
            <p className="muted text-xs">NVENC hardware encoding: {h.nvenc ? 'working (tested)' : 'unavailable – CPU libx264 fallback'}</p>
          </div>
        </Card>
        <Card title="Resource manager">
          <dl className="grid grid-cols-2 gap-2 text-sm">
            <dt className="muted">Profile</dt><dd className="capitalize">{h.profile}</dd>
            <dt className="muted">Active model</dt><dd>{h.active_model}</dd>
            <dt className="muted">Ollama</dt><dd>{h.ollama.reachable ? `running v${h.ollama.version}` : 'not reachable'}</dd>
            <dt className="muted">Loaded</dt><dd>{h.ollama.loaded.map((m: any) => `${m.name} (${m.size_vram_gb} GB VRAM / ${m.size_gb} GB)`).join(', ') || 'none'}</dd>
            <dt className="muted">Active slots</dt><dd>{Object.entries(h.active).map(([k, v]) => `${k}: ${v}`).join(', ') || 'none'}</dd>
            <dt className="muted">Waiting</dt><dd>LLM {h.waiting.llm} · GPU {h.waiting.gpu} · render {h.waiting.render}</dd>
            <dt className="muted">Tasks</dt><dd>{Object.entries(h.tasks).map(([k, v]) => `${k} ${v}`).join(' · ') || '—'}</dd>
            <dt className="muted">Last inference</dt><dd>{h.last_tokens_per_second ? `${h.last_tokens_per_second} tokens/s` : '—'}</dd>
            <dt className="muted">Last render</dt><dd>{h.last_render ? `${h.last_render.width}×${h.last_render.height} ${h.last_render.encoder} in ${h.last_render.seconds_taken}s` : '—'}</dd>
          </dl>
        </Card>
      </div>
    </div>
  )
}

export function Models() {
  const [m, setM] = useState<any>(null)
  const [out, setOut] = useState<any>(null)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const load = () => api.get('/models').then(setM).catch((e) => setErr(e.message))
  useEffect(() => { load() }, [])
  const run = async (k: string, fn: () => Promise<any>) => { setBusy(k); setErr(null); try { setOut(await fn()) } catch (e: any) { setErr(e.message) } setBusy(''); load() }
  if (!m) return <ErrorNote error={err} />
  return (
    <div>
      <PageHeader title="Local Model Manager" subtitle="Ollama on 127.0.0.1:11434 — one model loaded at a time, one request at a time."
        actions={<><Btn busy={busy === 't'} onClick={() => run('t', () => api.post('/models/test'))}>Test inference</Btn><Btn variant="ghost" busy={busy === 'u'} onClick={() => run('u', () => api.post('/models/unload'))}>Unload model</Btn></>} />
      <ErrorNote error={err} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Installed models">
          {!m.reachable && <p className="text-sm text-red-300">Ollama is not reachable: {m.error}</p>}
          {m.models.map((x: any) => <div key={x.name} className="flex justify-between border-t border-white/5 py-2 text-sm first:border-0"><span>{x.name}</span><span className="muted text-xs">{x.size_gb} GB · {x.details?.quantization_level} · {x.details?.parameter_size}</span></div>)}
          <p className="muted mt-3 text-xs">Configured primary: {m.configured.primary} · fallback: {m.configured.fallback} · active profile model: {m.configured.active}. Larger models (9B+) are never downloaded automatically.</p>
        </Card>
        <Card title="Loaded now (ollama ps)">
          {m.loaded.map((x: any) => <div key={x.name} className="text-sm">{x.name} — {x.size_vram_gb} GB in VRAM of {x.size_gb} GB · ctx {x.context_length ?? '?'} · expires {fmtDate(x.expires_at)}</div>)}
          {!m.loaded.length && <p className="muted text-sm">No model in memory (unloaded to free VRAM).</p>}
        </Card>
        <Card title="Measured performance (from real calls)" className="lg:col-span-2">
          <table className="w-full text-sm"><thead className="muted text-left text-xs"><tr><th>Model</th><th>Calls</th><th>Avg tokens/s</th><th>Avg seconds</th><th>Valid JSON</th></tr></thead>
            <tbody>{m.stats.map((s: any) => <tr key={s.model}><td>{s.model}</td><td>{s.calls}</td><td>{s.avg_tps}</td><td>{s.avg_seconds}</td><td>{s.json_valid}/{s.calls}</td></tr>)}</tbody></table>
        </Card>
      </div>
      {out && <pre className="card mt-4 overflow-auto p-3 text-xs">{JSON.stringify(out, null, 2)}</pre>}
    </div>
  )
}

export function Usage() {
  const [c, setC] = useState<any>(null)
  useEffect(() => { api.get('/costs').then(setC) }, [])
  if (!c) return null
  return (
    <div>
      <PageHeader title="API Usage & Costs" subtitle={c.allow_paid_apis ? 'Paid APIs enabled within configured budgets.' : 'Paid APIs are DISABLED (ALLOW_PAID_APIS=false). All production runs locally.'} />
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Today" value={`$${c.daily_usd.toFixed(2)}`} sub={`LKR ${c.daily_lkr}`} />
        <Stat label="Last 30 days" value={`$${c.monthly_usd.toFixed(2)}`} sub={`LKR ${c.monthly_lkr}`} />
        <Stat label="Local LLM calls" value={c.local_llm.calls} sub={`${c.local_llm.prompt_tokens} in / ${c.local_llm.output_tokens} out tokens`} color="#22C55E" />
        <Stat label="Budgets" value={`$${c.budgets.daily}/day`} sub={`$${c.budgets.monthly}/month · 1 USD = ${c.usd_to_lkr} LKR`} color="#F5B700" />
      </div>
      <Card className="mt-4" title="By category">
        {['llm', 'image', 'video', 'tts'].map((k) => { const r = c.by_category.find((x: any) => x.category === k); return <div key={k} className="flex justify-between py-1 text-sm"><span className="uppercase">{k}</span><span>{r ? `${r.calls} calls · $${r.usd.toFixed(2)}` : 'no usage'}</span></div> })}
        <p className="muted mt-2 text-xs">{c.local_llm.note}</p>
      </Card>
    </div>
  )
}

export function Settings() {
  const [s, setS] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [theme, setTheme] = useState(localStorage.getItem('theme') || 'dark')
  useEffect(() => { api.get('/settings').then(setS) }, [])
  useEffect(() => { document.documentElement.classList.toggle('light', theme === 'light'); localStorage.setItem('theme', theme) }, [theme])
  const put = async (b: any) => { setErr(null); try { setS(await api.put('/settings', b)) } catch (e: any) { setErr(e.message) } }
  if (!s) return null
  return (
    <div className="max-w-4xl">
      <PageHeader title="Settings" />
      <ErrorNote error={err} />
      <div className="mb-4"><ClaudeSettingsCard /></div>
      <div className="grid gap-4 md:grid-cols-2">
        <Card title="Local AI profile (Qwen)">
          {Object.entries(s.profiles).map(([k, v]: any) => (
            <label key={k} className="mb-2 flex cursor-pointer items-start gap-2 rounded-lg bg-white/5 p-2 text-sm">
              <input type="radio" checked={s.hardware_profile === k} onChange={() => put({ hardware_profile: k })} />
              <span><b className="capitalize">{k}</b>{k === 'balanced' && ' (default)'}<br /><span className="muted text-xs">ctx {v.num_ctx} · preview {v.preview_height}p · export {v.export_height}p · {v.fps} fps · {v.model === 'fallback' ? s.ollama_fallback_model : s.ollama_model}</span></span>
            </label>))}
        </Card>
        <Card title="Providers">
          {Object.entries(s.providers).map(([cat, ps]: any) => (
            <div key={cat} className="mb-2"><div className="muted text-xs uppercase">{cat}</div>
              {Object.entries(ps).map(([n, st]: any) => <div key={n} className="flex justify-between text-sm"><span>{n}</span><Badge status={String(st).startsWith('ready') ? 'completed' : 'draft'} label={String(st)} /></div>)}</div>))}
        </Card>
        <Card title="Appearance & locale">
          <label className="field">Theme<select value={theme} onChange={(e) => setTheme(e.target.value)}><option value="dark">Dark</option><option value="light">Light</option></select></label>
          <p className="muted mt-3 text-xs">Timezone: {s.timezone} · Storage: {s.storage_dir}</p>
          <p className="muted mt-1 text-xs">Installed TTS voices: {s.tts_voices.map((v: any) => `${v.name} (${v.culture})`).join(', ') || 'none'}. No Sinhala TTS voice is installed; upload Sinhala voice-overs.</p>
        </Card>
      </div>
    </div>
  )
}

export { useHardware }
