import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { Badge, Btn, Card, ErrorNote, PageHeader } from '../ui'

declare global {
  interface Window {
    bishwa?: {
      isDesktop: true
      restart: () => void
      openPath: (p: string) => void
      onGoto: (cb: (route: string) => void) => () => void
      browser: {
        create: (url?: string) => Promise<number>
        close: (id: number) => Promise<void>
        activate: (id: number) => Promise<void>
        navigate: (id: number, input: string) => Promise<void>
        back: (id: number) => void; forward: (id: number) => void; reload: (id: number) => void; stop: (id: number) => void
        setBounds: (r: { x: number; y: number; width: number; height: number } | null) => void
        zoom: (id: number, delta: number) => void
        list: () => Promise<BrowserTab[]>
        onUpdate: (cb: (tabs: BrowserTab[]) => void) => () => void
        downloads: () => Promise<any[]>
      }
    }
  }
}
export type BrowserTab = { id: number; title: string; url: string; loading: boolean; canGoBack: boolean; canGoForward: boolean; active: boolean; favicon?: string }

// ------------------------------------------------------------------ Claude settings card
export function ClaudeSettingsCard() {
  const [s, setS] = useState<any>(null)
  const [key, setKey] = useState('')
  const [msg, setMsg] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const load = () => api.get('/claude/settings').then(setS)
  useEffect(() => { load() }, [])
  if (!s) return null
  const put = async (b: any) => { setErr(null); try { await api.put('/claude/settings', b); load() } catch (e: any) { setErr(e.message) } }
  const saveKey = async (value: string) => {
    setBusy(true); setErr(null); setMsg(null)
    try { const r = await api.post('/claude/key', { key: value }); setMsg(value ? r.test.message : 'Key removed'); setKey(''); load() } catch (e: any) { setErr(e.message) }
    setBusy(false)
  }
  return (
    <Card title={<span className="flex items-center gap-2"><span className="flex h-6 w-6 items-center justify-center rounded-full bg-gold text-[11px] font-bold text-black">C</span>Claude — best-quality brain</span>}
      actions={<Badge status={s.key.set ? 'completed' : 'draft'} label={s.key.set ? `Key ${s.key.hint}` : 'Not set'} />}>
      <ErrorNote error={err} />
      {msg && <p className="mb-2 text-sm text-green-300">{msg}</p>}
      <div className="grid gap-3">
        <label className="field">Anthropic API key (from console.anthropic.com — a Claude subscription does not include API credit)
          <div className="flex gap-2"><input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={s.key.set ? 'Saved (encrypted on this PC)' : 'sk-ant-…'} />
            <Btn variant="gold" busy={busy} disabled={!key.trim()} onClick={() => saveKey(key.trim())}>Save & test</Btn>
            {s.key.set && <Btn variant="ghost" onClick={() => confirm('Remove the saved Claude key?') && saveKey('')}>Remove</Btn>}</div></label>
        <div className="grid gap-3 md:grid-cols-2">
          <label className="field">Who does the AI work?<select value={s.mode} onChange={(e) => put({ mode: e.target.value })}>
            <option value="claude">Claude for everything (best quality; local Qwen as backup)</option>
            <option value="hybrid">Claude for creative + quality checks, Qwen for the rest</option>
            <option value="local">Local Qwen only (free, offline)</option></select></label>
          <label className="field">Model for video production<select value={s.model} onChange={(e) => put({ model: e.target.value })}>
            {s.models.map((m: any) => <option key={m.id} value={m.id}>{m.label}</option>)}</select></label>
          <label className="field">Model for chat<select value={s.chat_model} onChange={(e) => put({ chat_model: e.target.value })}>
            {s.models.map((m: any) => <option key={m.id} value={m.id}>{m.label}</option>)}</select></label>
          <label className="field">Thinking depth<select value={s.effort} onChange={(e) => put({ effort: e.target.value, chat_effort: e.target.value })}>
            {['low', 'medium', 'high', 'xhigh', 'max'].map((x) => <option key={x}>{x}</option>)}</select></label>
          <label className="field">Monthly spending limit (USD)
            <input type="number" min={0} step={5} defaultValue={s.monthly_budget_usd} onBlur={(e) => put({ monthly_budget_usd: Number(e.target.value) })} /></label>
          <div className="field">Spent in the last 30 days
            <div className="text-lg font-semibold text-gold">${s.month_spend_usd.toFixed(2)} <span className="muted text-xs font-normal">≈ LKR {(s.month_spend_usd * s.usd_to_lkr).toFixed(0)}</span></div></div>
        </div>
        <div className="flex flex-wrap gap-4 text-sm">
          <label className="flex items-center gap-2"><input type="checkbox" checked={s.show_thinking} onChange={(e) => put({ show_thinking: e.target.checked })} />Show Claude's thought process in chat</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={s.web_search} onChange={(e) => put({ web_search: e.target.checked })} />Web search on by default (≈$0.01 per search)</label>
        </div>
        <p className="muted text-xs">Prices per million tokens (input/output): {Object.entries(s.pricing).map(([m, p]: any) => `${m.replace('claude-', '')} $${p[0]}/$${p[1]}`).join(' · ')}. When the limit is reached, work continues on local Qwen.</p>
      </div>
    </Card>
  )
}

// ------------------------------------------------------------------ Updates
export function Updates() {
  const [st, setSt] = useState<any>(null)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [out, setOut] = useState<any>(null)
  const [message, setMessage] = useState('')
  const load = (fetch = false) => api.get(`/updates/status?fetch=${fetch}`).then(setSt).catch((e) => setErr(e.message))
  useEffect(() => { load() }, [])
  const run = async (k: string, fn: () => Promise<any>) => { setBusy(k); setErr(null); setOut(null); try { setOut(await fn()) } catch (e: any) { setErr(e.message) } setBusy(''); load() }
  return (
    <div className="page max-w-3xl">
      <PageHeader title="Updates" subtitle="Your app's code lives on GitHub: bishwaww/bishwaaistudio" />
      <ErrorNote error={err} />
      {st && !st.repo && <Card><p className="text-sm">This folder is not connected to GitHub yet.</p></Card>}
      {st?.repo && (
        <div className="grid gap-4">
          <Card title="This copy" actions={<Btn variant="ghost" busy={busy === 'check'} onClick={() => run('check', () => load(true))}>Check for updates</Btn>}>
            <dl className="grid grid-cols-[140px_1fr] gap-y-1 text-sm">
              <dt className="muted">Branch</dt><dd>{st.branch}</dd>
              <dt className="muted">Current version</dt><dd>{st.commit}</dd>
              <dt className="muted">On GitHub</dt><dd>{st.behind == null ? 'unknown — click Check' : st.behind ? <span className="text-gold">{st.behind} new update(s) available</span> : 'Up to date'}{st.ahead ? ` · ${st.ahead} change(s) not published yet` : ''}</dd>
              <dt className="muted">Unsaved changes</dt><dd>{st.changed_files} file(s)</dd>
            </dl>
            {!!st.behind && <Btn variant="gold" className="mt-3" busy={busy === 'pull'} onClick={() => run('pull', () => api.post('/updates/pull'))}>Get update</Btn>}
          </Card>
          <Card title="Publish my changes to GitHub">
            <p className="muted mb-2 text-xs">Saves every changed file as one version and uploads it, so your other PCs (and backups) can get it.</p>
            {!!st.changes?.length && <pre className="mb-2 max-h-32 overflow-auto rounded-lg bg-black/40 p-2 text-[11px]">{st.changes.join('\n')}</pre>}
            <div className="flex gap-2"><input value={message} onChange={(e) => setMessage(e.target.value)} placeholder="What changed? e.g. New Sinhala ad template" />
              <Btn variant="gold" busy={busy === 'pub'} disabled={!st.changed_files && !st.ahead} onClick={() => run('pub', () => api.post('/updates/publish', { message }))}>Publish</Btn></div>
          </Card>
          {out && (
            <Card title="Result">
              <pre className="whitespace-pre-wrap text-xs">{JSON.stringify(out, null, 2)}</pre>
              {out.restart_required && (window.bishwa ? <Btn variant="gold" className="mt-2" onClick={() => window.bishwa!.restart()}>Restart Bishwa AI Studio</Btn>
                : <p className="mt-2 text-sm text-gold">Restart the app (stop.ps1 then start.ps1) to use the update.</p>)}
            </Card>)}
        </div>)}
    </div>
  )
}

// ------------------------------------------------------------------ Browser
const QUICK = [['Google', 'https://www.google.com'], ['YouTube', 'https://www.youtube.com'], ['Facebook', 'https://www.facebook.com'],
  ['Instagram', 'https://www.instagram.com'], ['Canva', 'https://www.canva.com'], ['Claude', 'https://claude.ai'], ['GitHub', 'https://github.com/bishwaww'],
  ['Google Fonts', 'https://fonts.google.com/?subset=sinhala'], ['Meta Ads', 'https://adsmanager.facebook.com']]

export function Browser() {
  const b = window.bishwa?.browser
  const [tabs, setTabs] = useState<BrowserTab[]>([])
  const [addr, setAddr] = useState('')
  const view = useRef<HTMLDivElement>(null)
  const active = tabs.find((t) => t.active)

  useEffect(() => {
    if (!b) return
    const off = b.onUpdate(setTabs)
    b.list().then(async (t) => { if (!t.length) await b.create(); else setTabs(t) })
    return () => { off(); b.setBounds(null) }
  }, [])
  useEffect(() => { if (active) setAddr(active.url.startsWith('about:') ? '' : active.url) }, [active?.id, active?.url])
  useEffect(() => {
    if (!b || !view.current) return
    const send = () => { const r = view.current!.getBoundingClientRect(); b.setBounds({ x: Math.round(r.x), y: Math.round(r.y), width: Math.round(r.width), height: Math.round(r.height) }) }
    send()
    const ro = new ResizeObserver(send); ro.observe(view.current); window.addEventListener('resize', send)
    return () => { ro.disconnect(); window.removeEventListener('resize', send) }
  }, [b])

  if (!b) return (
    <div className="page"><PageHeader title="Browser" />
      <Card><p className="text-sm">The built-in browser works in the <b>Bishwa AI Studio desktop app</b>. You are viewing the studio in a normal web browser right now.</p></Card></div>)

  return (
    <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-white/10 bg-[#0d0d0d]">
      <div className="flex items-end gap-1 bg-[#0a0a0a] px-2 pt-2">
        {tabs.map((t) => (
          <div key={t.id} onClick={() => b.activate(t.id)}
            className={`group flex max-w-[220px] min-w-[120px] cursor-pointer items-center gap-2 rounded-t-xl px-3 py-1.5 text-xs ${t.active ? 'bg-[#1a1a1a] text-snow' : 'text-neutral-400 hover:bg-white/5'}`}>
            {t.favicon ? <img src={t.favicon} className="h-3.5 w-3.5" alt="" /> : <span className={`h-2 w-2 rounded-full ${t.loading ? 'animate-pulse bg-gold' : 'bg-neutral-600'}`} />}
            <span className="flex-1 truncate">{t.title || 'New tab'}</span>
            <button onClick={(e) => { e.stopPropagation(); b.close(t.id) }} className="opacity-50 hover:opacity-100" aria-label="Close tab">✕</button>
          </div>))}
        <button onClick={() => b.create()} className="mb-1 rounded-lg px-2 py-0.5 text-lg text-neutral-400 hover:bg-white/5" aria-label="New tab">＋</button>
      </div>
      <div className="flex items-center gap-1.5 bg-[#1a1a1a] px-2 py-1.5">
        <button disabled={!active?.canGoBack} onClick={() => active && b.back(active.id)} className="rounded-lg px-2 py-1 disabled:opacity-30 hover:bg-white/5" aria-label="Back">←</button>
        <button disabled={!active?.canGoForward} onClick={() => active && b.forward(active.id)} className="rounded-lg px-2 py-1 disabled:opacity-30 hover:bg-white/5" aria-label="Forward">→</button>
        <button onClick={() => active && (active.loading ? b.stop(active.id) : b.reload(active.id))} className="rounded-lg px-2 py-1 hover:bg-white/5" aria-label="Reload">{active?.loading ? '✕' : '⟳'}</button>
        <form className="flex-1" onSubmit={(e) => { e.preventDefault(); if (active) b.navigate(active.id, addr) }}>
          <input value={addr} onChange={(e) => setAddr(e.target.value)} onFocus={(e) => e.target.select()} placeholder="Search Google or type a web address"
            className="!rounded-full !border-white/10 !bg-[#0e0e0e] !py-1.5 text-sm" />
        </form>
        <button onClick={() => active && b.zoom(active.id, -0.1)} className="rounded-lg px-2 py-1 hover:bg-white/5" aria-label="Zoom out">−</button>
        <button onClick={() => active && b.zoom(active.id, 0.1)} className="rounded-lg px-2 py-1 hover:bg-white/5" aria-label="Zoom in">＋</button>
      </div>
      <div className="flex gap-1 overflow-x-auto bg-[#1a1a1a] px-2 pb-1.5 text-[11px]">
        {QUICK.map(([n, u]) => <button key={n} onClick={() => active && b.navigate(active.id, u)} className="shrink-0 rounded-full px-2.5 py-0.5 text-neutral-300 hover:bg-white/10">{n}</button>)}
      </div>
      <div ref={view} className="relative flex-1 bg-white/[.02]">
        {!tabs.length && <p className="muted p-6 text-sm">Opening…</p>}
      </div>
    </div>
  )
}
