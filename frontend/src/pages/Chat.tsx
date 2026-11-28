import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Brand } from '../api'
import { Btn, ErrorNote, PageHeader } from '../ui'

const EXAMPLES = [
  'Create a 30-second Sinhala tea advertisement for a Ceylon tea brand',
  'Create a 15-second English recruitment advertisement for a university',
  'Regenerate scene number three',
]

export default function Chat() {
  const [msgs, setMsgs] = useState<any[]>([])
  const [text, setText] = useState('')
  const [brands, setBrands] = useState<Brand[]>([])
  const [brand, setBrand] = useState('')
  const [projectId, setProjectId] = useState('')
  const [projects, setProjects] = useState<any[]>([])
  const [files, setFiles] = useState<File[]>([])
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => {
    api.get('/chat').then(setMsgs); api.get<Brand[]>('/brands').then(setBrands); api.get('/projects').then(setProjects)
  }, [])
  useEffect(() => end.current?.scrollIntoView({ behavior: 'smooth' }), [msgs])
  const send = async () => {
    if (!text.trim()) return
    setBusy(true); setErr(null)
    const mine = { id: Date.now(), role: 'user', content: text }
    setMsgs((m) => [...m, mine]); setText('')
    try {
      const ids: number[] = []
      for (const f of files) ids.push((await api.upload(f, f.type.startsWith('audio') ? 'voiceover' : f.type.startsWith('video') ? 'reference' : 'product')).id)
      const r = await api.post('/chat', { message: mine.content, brand_id: brand ? Number(brand) : null, project_id: projectId ? Number(projectId) : null, asset_ids: ids })
      setMsgs((m) => [...m, r]); setFiles([])
      if (r.action?.project_id) api.get('/projects').then(setProjects)
    } catch (e: any) { setErr(e.message) }
    setBusy(false)
  }
  return (
    <div className="flex h-full max-w-4xl flex-col">
      <PageHeader title="AI Chat" subtitle="Talk to Aria, the AI Director. Requests become real projects and tasks (only the last few messages are sent to Qwen)." />
      <div className="mb-3 grid grid-cols-2 gap-3">
        <label className="field">Brand<select value={brand} onChange={(e) => setBrand(e.target.value)}><option value="">— none —</option>{brands.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></label>
        <label className="field">Current project<select value={projectId} onChange={(e) => setProjectId(e.target.value)}><option value="">— none —</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
      </div>
      <div className="card flex-1 space-y-3 overflow-y-auto p-4">
        {!msgs.length && <div className="muted text-sm">Try: {EXAMPLES.map((e) => <button key={e} className="m-1 rounded-full bg-white/5 px-3 py-1 text-xs" onClick={() => setText(e)}>{e}</button>)}</div>}
        {msgs.map((m) => (
          <div key={m.id} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
            <div className={`max-w-[80%] rounded-2xl px-4 py-2 text-sm ${m.role === 'user' ? 'bg-gold text-black' : 'bg-white/5'}`}>
              {m.content}
              {m.action?.project_id && <div className="mt-1 text-xs"><Link className="text-gold underline" to={`/projects/${m.action.project_id}`}>Open project #{m.action.project_id} ({m.action.action.replace('_', ' ')})</Link></div>}
              {m.action?.error && <div className="mt-1 text-xs text-red-300">{m.action.error}</div>}
            </div>
          </div>
        ))}
        {busy && <div className="muted text-sm">Aria is thinking (waiting for the shared local model)…</div>}
        <div ref={end} />
      </div>
      <ErrorNote error={err} />
      <div className="mt-3 flex gap-2">
        <label className="card flex cursor-pointer items-center px-3 text-xs" title="Attach images, audio or video">📎 {files.length || ''}
          <input type="file" multiple className="hidden" accept="image/*,audio/*,video/mp4" onChange={(e) => setFiles(Array.from(e.target.files || []))} /></label>
        <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }} placeholder="Create a 30-second Sinhala tea advertisement…" />
        <Btn onClick={send} busy={busy}>Send</Btn>
      </div>
    </div>
  )
}
