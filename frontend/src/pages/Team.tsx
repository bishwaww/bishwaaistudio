import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, type Agent } from '../api'
import { useLive } from '../store'
import { Badge, Btn, Card, ErrorNote, PageHeader } from '../ui'

const BLANK = {
  name: '', avatar: 'bot', title: '', department: 'Creative', description: '', system_prompt: '', model: 'local',
  responsibilities: [] as string[], temperature: 0.3, context_size: 4096, tools: [] as string[], handover_to: '', max_retries: 2, team: 'Core Team',
}
const TOOLS = ['brand_memory', 'plan', 'delegate', 'media_library', 'ffprobe']

export function AgentForm({ initial, onSaved }: { initial?: Agent; onSaved: (a: Agent) => void }) {
  const { agents } = useLive()
  const [f, setF] = useState<any>(initial ? { ...initial } : { ...BLANK })
  const [err, setErr] = useState<string | null>(null)
  const set = (k: string, v: unknown) => setF((o: any) => ({ ...o, [k]: v }))
  const save = async () => {
    setErr(null)
    const body = Object.fromEntries(Object.keys(BLANK).map((k) => [k, f[k]]))
    body.temperature = Number(body.temperature); body.context_size = Number(body.context_size); body.max_retries = Number(body.max_retries)
    try { onSaved(initial ? await api.put(`/agents/${initial.code}`, body) : await api.post('/agents', body)) } catch (e: any) { setErr(e.message) }
  }
  return (
    <div className="grid gap-3">
      <ErrorNote error={err} />
      <div className="grid grid-cols-2 gap-3">
        <label className="field">Employee name *<input value={f.name} onChange={(e) => set('name', e.target.value)} /></label>
        <label className="field">Job title *<input value={f.title} onChange={(e) => set('title', e.target.value)} /></label>
        <label className="field">Department<input value={f.department} onChange={(e) => set('department', e.target.value)} /></label>
        <label className="field">Team<input value={f.team} onChange={(e) => set('team', e.target.value)} /></label>
        <label className="field">AI model<select value={f.model} onChange={(e) => set('model', e.target.value)}>
          <option value="local">Studio brain (Claude when set up, else local Qwen)</option></select></label>
        <label className="field">Hands over to<select value={f.handover_to} onChange={(e) => set('handover_to', e.target.value)}>
          <option value="">—</option>{agents.map((a) => <option key={a.code} value={a.code}>{a.name} – {a.title}</option>)}</select></label>
        <label className="field">Temperature<input type="number" step="0.1" min={0} max={1.5} value={f.temperature} onChange={(e) => set('temperature', e.target.value)} /></label>
        <label className="field">Context size<select value={f.context_size} onChange={(e) => set('context_size', e.target.value)}>
          <option value={2048}>2048</option><option value={4096}>4096</option><option value={8192}>8192 (needs benchmark)</option></select></label>
        <label className="field">Max retries<input type="number" min={0} max={5} value={f.max_retries} onChange={(e) => set('max_retries', e.target.value)} /></label>
      </div>
      <label className="field">Role description<input value={f.description} onChange={(e) => set('description', e.target.value)} /></label>
      <label className="field">System prompt<textarea rows={4} value={f.system_prompt} onChange={(e) => set('system_prompt', e.target.value)} placeholder="You are a … Return JSON only." /></label>
      <label className="field">Responsibilities (one per line)<textarea rows={3} value={(f.responsibilities || []).join('\n')} onChange={(e) => set('responsibilities', e.target.value.split('\n').filter(Boolean))} /></label>
      <div className="field">Allowed tools (allow-listed; agents cannot run shell commands)
        <div className="flex flex-wrap gap-3">{TOOLS.map((t) => (
          <label key={t} className="flex items-center gap-1 text-sm text-snow"><input type="checkbox" checked={f.tools?.includes(t)} onChange={(e) => set('tools', e.target.checked ? [...(f.tools || []), t] : f.tools.filter((x: string) => x !== t))} />{t}</label>))}</div>
      </div>
      <p className="muted text-xs">Hiring never loads another model: every employee uses the studio brain (Claude, or the single shared local Qwen through its queue).</p>
      <Btn variant="gold" onClick={save} disabled={!f.name || !f.title}>{initial ? 'Save changes' : 'Hire employee'}</Btn>
    </div>
  )
}

export function Hire() {
  const nav = useNavigate()
  return (
    <div className="max-w-3xl">
      <PageHeader title="Hire an AI employee" subtitle="Create a new role on the shared local model." />
      <Card><AgentForm onSaved={(a) => nav(`/employees?edit=${a.code}`)} /></Card>
    </div>
  )
}

export function Employees() {
  const { agents, refreshAgents } = useLive()
  const [params, setParams] = useSearchParams()
  const [all, setAll] = useState<Agent[]>([])
  const [showArchived, setShowArchived] = useState(false)
  const [detail, setDetail] = useState<any>(null)
  const editing = params.get('edit')
  useEffect(() => { api.get<Agent[]>(`/agents?include_archived=${showArchived}`).then(setAll) }, [showArchived, agents])
  useEffect(() => { if (editing) api.get(`/agents/${editing}`).then(setDetail); else setDetail(null) }, [editing])
  const life = async (a: Agent, action: string) => {
    try { await api.post(`/agents/${a.code}/lifecycle/${action}`) } catch (e: any) { alert(e.message) }
    refreshAgents()
  }
  return (
    <div>
      <PageHeader title="AI Employees" subtitle={`${agents.length} active employees · one shared AI brain`}
        actions={<><label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />Show archived</label>
          <Btn variant="gold" onClick={() => location.assign('/hire')}>+ Hire</Btn></>} />
      <div className="grid gap-4 xl:grid-cols-[1fr_440px]">
        <div className="card overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="muted text-left text-xs"><tr><th className="p-3">Employee</th><th>Engine</th><th>Status</th><th>Done / failed</th><th>Lifecycle</th><th></th></tr></thead>
            <tbody>
              {all.map((a) => (
                <tr key={a.code} className="border-t border-white/5">
                  <td className="p-3"><div className="font-medium">{a.name}</div><div className="muted text-xs">{a.title}</div></td>
                  <td className="text-xs">{a.engine === 'llm' ? (a.model === 'local' ? 'Qwen (shared)' : a.model) : a.model}</td>
                  <td><Badge status={a.status} /></td>
                  <td className="text-xs">{a.completed_jobs} / {a.failed_jobs}</td>
                  <td className="text-xs capitalize">{a.lifecycle}</td>
                  <td className="whitespace-nowrap p-2 text-xs">
                    <button className="mr-2 text-electric" onClick={() => setParams({ edit: a.code })}>Manage</button>
                    <button className="mr-2 text-electric" onClick={async () => { await api.post(`/agents/${a.code}/duplicate`); refreshAgents() }}>Duplicate</button>
                    {a.lifecycle === 'active' && <button className="mr-2" onClick={() => life(a, 'pause')}>Pause</button>}
                    {a.lifecycle === 'paused' && <button className="mr-2" onClick={() => life(a, 'activate')}>Activate</button>}
                    {a.lifecycle !== 'archived' && !a.builtin && <button className="mr-2 text-red-300" onClick={() => life(a, 'archive')}>Archive</button>}
                    {a.lifecycle === 'archived' && <button onClick={() => life(a, 'restore')}>Restore</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {detail && (
          <Card title={`Manage ${detail.name}`} actions={<button className="muted" onClick={() => setParams({})}>✕</button>}>
            {detail.engine === 'llm' ? <AgentForm key={detail.code} initial={detail} onSaved={() => { refreshAgents(); setParams({}) }} />
              : <p className="muted text-sm">{detail.name} runs the <b>{detail.engine}</b> media engine ({detail.model}); it has no prompt to edit.</p>}
            <h4 className="mt-4 mb-1 text-xs font-semibold">Recent tasks</h4>
            <ul className="space-y-1 text-xs">{detail.recent_tasks.map((t: any) => <li key={t.id} className="flex justify-between"><span>#{t.id} project {t.project_id} · {t.step}</span><Badge status={t.status} /></li>)}</ul>
          </Card>
        )}
      </div>
    </div>
  )
}
