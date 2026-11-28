import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api'
import { Btn, ErrorNote } from '../ui'

type Conv = { id: number; title: string; pinned: boolean; total_cost_usd: number; updated_at: string; model: string; workspace_id: number | null }
type Msg = { id: number | string; role: 'user' | 'assistant'; text: string; thinking?: string; attachments?: number[]; cost_usd?: number; model?: string; stop_reason?: string; status?: string }
type Att = { id: number; filename: string; mime: string }

function CodeBlock({ children }: { children?: ReactNode }) {
  const ref = useRef<HTMLPreElement>(null)
  const [copied, setCopied] = useState(false)
  return (
    <div className="group relative">
      <button onClick={() => { navigator.clipboard.writeText(ref.current?.innerText ?? ''); setCopied(true); setTimeout(() => setCopied(false), 1200) }}
        className="absolute right-2 top-2 rounded-md bg-white/10 px-2 py-0.5 text-[11px] opacity-0 transition group-hover:opacity-100">{copied ? 'Copied' : 'Copy'}</button>
      <pre ref={ref}>{children}</pre>
    </div>
  )
}

function Markdown({ text }: { text: string }) {
  return <div className="md"><ReactMarkdown remarkPlugins={[remarkGfm]} components={{ pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
    a: ({ href, children }) => <a href={href} target="_blank" rel="noreferrer">{children}</a> }}>{text}</ReactMarkdown></div>
}

const EFFORTS = [['low', 'Quick'], ['medium', 'Balanced'], ['high', 'Deep (default)'], ['xhigh', 'Extra deep'], ['max', 'Maximum']]

export default function ClaudeChat() {
  const { id } = useParams()
  const nav = useNavigate()
  const cid = id ? Number(id) : null
  const [convs, setConvs] = useState<Conv[]>([])
  const [q, setQ] = useState('')
  const [msgs, setMsgs] = useState<Msg[]>([])
  const [title, setTitle] = useState('')
  const [text, setText] = useState('')
  const [atts, setAtts] = useState<Att[]>([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [cfg, setCfg] = useState<any>(null)
  const [model, setModel] = useState('')
  const [effort, setEffort] = useState('')
  const [web, setWeb] = useState(false)
  const abort = useRef<AbortController | null>(null)
  const end = useRef<HTMLDivElement>(null)
  const box = useRef<HTMLTextAreaElement>(null)

  const loadConvs = () => api.get<Conv[]>(`/claude/conversations${q ? `?q=${encodeURIComponent(q)}` : ''}`).then(setConvs)
  useEffect(() => { loadConvs() }, [q])
  useEffect(() => { api.get('/claude/settings').then((s) => { setCfg(s); setModel(s.chat_model); setEffort(s.chat_effort); setWeb(s.web_search) }) }, [])
  useEffect(() => {
    setErr(null)
    if (!cid) { setMsgs([]); setTitle(''); return }
    api.get(`/claude/conversations/${cid}`).then((c) => { setMsgs(c.messages); setTitle(c.title) }).catch((e) => setErr(e.message))
  }, [cid])
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [msgs])

  const totalCost = useMemo(() => msgs.reduce((s, m) => s + (m.cost_usd || 0), 0), [msgs])

  const send = async () => {
    const body = text.trim()
    if (!body || busy) return
    setErr(null); setBusy(true)
    let convId = cid
    try {
      if (!convId) { const c = await api.post('/claude/conversations', {}); convId = c.id; nav(`/claude/${c.id}`, { replace: true }) }
      const userMsg: Msg = { id: `u${Date.now()}`, role: 'user', text: body, attachments: atts.map((a) => a.id) }
      const reply: Msg = { id: `a${Date.now()}`, role: 'assistant', text: '', thinking: '', status: 'Thinking…' }
      setMsgs((m) => [...m, userMsg, reply]); setText(''); const sent = atts; setAtts([])
      const ctrl = new AbortController(); abort.current = ctrl
      const r = await fetch(`/api/claude/conversations/${convId}/messages`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: ctrl.signal,
        body: JSON.stringify({ text: body, attachments: sent.map((a) => a.id), model, effort, web_search: web }),
      })
      if (!r.ok || !r.body) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText)
      const reader = r.body.getReader(); const dec = new TextDecoder(); let buf = ''
      const patch = (f: (m: Msg) => Msg) => setMsgs((ms) => ms.map((m) => (m.id === reply.id ? f(m) : m)))
      for (;;) {
        const { value, done } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        let i
        while ((i = buf.indexOf('\n\n')) >= 0) {
          const line = buf.slice(0, i).replace(/^data: /, ''); buf = buf.slice(i + 2)
          if (!line.trim()) continue
          const ev = JSON.parse(line)
          if (ev.type === 'text') patch((m) => ({ ...m, text: m.text + ev.text, status: undefined }))
          else if (ev.type === 'thinking') patch((m) => ({ ...m, thinking: (m.thinking || '') + ev.text }))
          else if (ev.type === 'status') patch((m) => ({ ...m, status: ev.message }))
          else if (ev.type === 'error') { patch((m) => ({ ...m, status: undefined })); setErr(ev.message) }
          else if (ev.type === 'done') patch((m) => ({ ...m, id: ev.message_id, cost_usd: ev.cost_usd, model: ev.model, stop_reason: ev.stop_reason, status: undefined }))
        }
      }
    } catch (e: any) {
      if (e.name !== 'AbortError') setErr(e.message)
    }
    abort.current = null; setBusy(false); loadConvs(); box.current?.focus()
  }

  const attach = async (files: FileList | null) => {
    if (!files) return
    for (const f of Array.from(files)) {
      try { const a = await api.upload(f, 'attachment'); setAtts((x) => [...x, { id: a.id, filename: a.filename, mime: a.mime }]) }
      catch (e: any) { setErr(`${f.name}: ${e.message}`) }
    }
  }

  const rename = async () => {
    if (!cid) return
    const t = prompt('Rename chat', title)
    if (t) { await api.patch(`/claude/conversations/${cid}`, { title: t }); setTitle(t); loadConvs() }
  }

  const noKey = cfg && !cfg.key.set
  return (
    <div className="page flex h-full gap-3">
      {/* conversation list */}
      <aside className="card hidden w-64 shrink-0 flex-col p-2 md:flex">
        <Btn variant="gold" className="mb-2 w-full" onClick={() => nav('/claude')}>+ New chat</Btn>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search chats" className="mb-2 !py-1.5 text-xs" />
        <div className="flex-1 space-y-0.5 overflow-y-auto">
          {convs.map((c) => (
            <div key={c.id} className={`group flex items-center rounded-lg ${cid === c.id ? 'bg-gold/15 text-gold' : 'hover:bg-white/5'}`}>
              <Link to={`/claude/${c.id}`} className="flex-1 truncate px-2.5 py-1.5 text-sm">{c.pinned ? '📌 ' : ''}{c.title}</Link>
              <button title={c.pinned ? 'Unpin' : 'Pin'} className="hidden px-1 text-xs group-hover:block" onClick={async () => { await api.patch(`/claude/conversations/${c.id}`, { pinned: !c.pinned }); loadConvs() }}>📌</button>
              <button title="Delete" className="hidden px-1.5 text-xs text-red-300 group-hover:block" onClick={async () => { if (confirm(`Delete “${c.title}”?`)) { await api.del(`/claude/conversations/${c.id}`); if (cid === c.id) nav('/claude'); loadConvs() } }}>✕</button>
            </div>))}
          {!convs.length && <p className="muted px-2 py-4 text-xs">No chats yet.</p>}
        </div>
      </aside>

      {/* thread */}
      <section className="card flex min-w-0 flex-1 flex-col">
        <header className="flex items-center justify-between gap-2 border-b border-white/5 px-4 py-2.5">
          <button onClick={rename} className="truncate text-left font-medium" title="Rename">{cid ? title : 'New chat with Claude'}</button>
          <div className="flex items-center gap-2 text-xs">
            <select value={model} onChange={(e) => setModel(e.target.value)} className="!w-auto !py-1 text-xs" aria-label="Model">
              {cfg?.models.map((m: any) => <option key={m.id} value={m.id}>{m.label.split(' —')[0]}</option>)}</select>
            <select value={effort} onChange={(e) => setEffort(e.target.value)} className="!w-auto !py-1 text-xs" aria-label="Thinking depth">
              {EFFORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
            <label className="flex items-center gap-1" title="Let Claude search the web (about $0.01 per search)"><input type="checkbox" checked={web} onChange={(e) => setWeb(e.target.checked)} />Web</label>
            {totalCost > 0 && <span className="muted">${totalCost.toFixed(3)}</span>}
          </div>
        </header>

        <div className="flex-1 overflow-y-auto px-4 py-5">
          <div className="mx-auto max-w-3xl space-y-6">
            {noKey && (
              <div className="rounded-xl border border-gold/40 bg-gold/10 p-4 text-sm">
                Add your Claude API key in <Link to="/settings" className="text-gold underline">Settings → Claude</Link> to start chatting. It is stored encrypted on this PC.
              </div>)}
            {!msgs.length && !noKey && (
              <div className="pt-16 text-center">
                <div className="gold-text text-3xl font-semibold">What shall we create today?</div>
                <p className="muted mt-2 text-sm">Scripts, Sinhala ad copy, client proposals, web code, 3D explainer ideas — attach images or PDFs too.</p>
                <div className="mx-auto mt-6 grid max-w-xl gap-2 sm:grid-cols-2">
                  {['Write a 30-second Sinhala Facebook ad script for a Wyzrex client', 'Plan a Zack D Films–style 3D explainer: “How stitches heal”',
                    'Draft a Sigiri Labs website proposal for a restaurant', 'Give me 10 content ideas for my YouTube channel this month'].map((s) => (
                    <button key={s} onClick={() => { setText(s); box.current?.focus() }} className="card p-3 text-left text-xs hover:border-gold/60">{s}</button>))}
                </div>
              </div>)}
            {msgs.map((m) => m.role === 'user' ? (
              <div key={m.id} className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-br-md bg-[#1F1A0B] px-4 py-2.5 text-sm ring-1 ring-gold/25">
                  {!!m.attachments?.length && <div className="mb-1 text-[11px] text-gold">📎 {m.attachments.length} attachment(s)</div>}
                  <div className="whitespace-pre-wrap">{m.text}</div>
                </div>
              </div>
            ) : (
              <div key={m.id} className="flex gap-3">
                <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-gold text-xs font-bold text-black">C</div>
                <div className="min-w-0 flex-1 text-[14.5px]">
                  {m.thinking && <details className="mb-2 text-xs"><summary className="muted cursor-pointer select-none">Thought process</summary>
                    <div className="muted mt-1 whitespace-pre-wrap border-l border-white/10 pl-3">{m.thinking}</div></details>}
                  {m.status && <div className="text-xs text-gold"><span className="animate-pulse">●</span> {m.status}</div>}
                  <Markdown text={m.text} />
                  {(m.cost_usd !== undefined && m.cost_usd > 0) && <div className="muted mt-1 text-[11px]">{m.model} · ${m.cost_usd.toFixed(4)}{m.stop_reason === 'max_tokens' ? ' · cut off (length limit)' : ''}</div>}
                </div>
              </div>))}
            <div ref={end} />
          </div>
        </div>

        <div className="border-t border-white/5 p-3">
          <div className="mx-auto max-w-3xl">
            <ErrorNote error={err} />
            {!!atts.length && <div className="mb-2 flex flex-wrap gap-1.5">{atts.map((a) => (
              <span key={a.id} className="flex items-center gap-1 rounded-lg bg-white/5 px-2 py-1 text-xs">📎 {a.filename}
                <button onClick={() => setAtts((x) => x.filter((y) => y.id !== a.id))} aria-label="Remove">✕</button></span>))}</div>}
            <div className="flex items-end gap-2 rounded-2xl border border-white/10 bg-[#0E0E0E] p-2 focus-within:border-gold/60">
              <label className="cursor-pointer rounded-lg px-2 py-1.5 text-lg hover:bg-white/5" title="Attach images, PDF or text files">＋
                <input type="file" multiple className="hidden" accept="image/png,image/jpeg,image/webp,.pdf,.txt,.md,.csv,.json,.srt" onChange={(e) => attach(e.target.files)} /></label>
              <textarea ref={box} rows={1} value={text} onChange={(e) => setText(e.target.value)} disabled={!!noKey}
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }}
                placeholder="Message Claude…  (Shift+Enter for a new line)" className="max-h-48 min-h-[40px] flex-1 resize-none !border-0 !bg-transparent !shadow-none" />
              {busy ? <Btn variant="ghost" onClick={() => abort.current?.abort()}>■ Stop</Btn>
                : <Btn variant="gold" onClick={send} disabled={!text.trim() || !!noKey}>Send</Btn>}
            </div>
            <p className="muted mt-1.5 text-center text-[10px]">Claude can make mistakes. Check important facts, prices and Sinhala wording before sending to clients.</p>
          </div>
        </div>
      </section>
    </div>
  )
}
