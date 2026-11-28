import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, BUSY, STATUS_COLORS, fmtStatus, type Agent } from '../api'
import { useLive } from '../store'
import { Badge, Btn, Card } from '../ui'

// Isometric projection helpers
const TW = 140, TH = 70, OX = 660, OY = 175
const iso = (x: number, y: number) => ({ X: OX + (x - y) * TW / 2, Y: OY + (x + y) * TH / 2 })
const pts = (arr: [number, number][]) => arr.map(([x, y]) => { const p = iso(x, y); return `${p.X},${p.Y}` }).join(' ')

const DEPT_COLORS: Record<string, string> = {
  Management: '#D4AF37', Strategy: '#38bdf8', Creative: '#8B5CF6', Production: '#F5B700', Audio: '#14b8a6',
  'Post-Production': '#f59e0b', Marketing: '#ec4899',
}
const SKIN = ['#f1c27d', '#c68642', '#8d5524', '#e0ac69', '#ffdbac', '#a0522d']
const HAIR = ['#1f2937', '#3b2f2f', '#0d0d0d', '#6b4423', '#141414', '#4b5563']

// Desk slots on a 6x6 floor; centre reserved for the meeting table.
const SLOTS: [number, number][] = [
  [0.9, 0.9], [2.3, 0.9], [3.7, 0.9], [5.1, 0.9],
  [0.9, 2.4], [5.1, 2.4], [0.9, 3.9], [5.1, 3.9],
  [0.9, 5.4], [2.3, 5.4], [3.7, 5.4], [5.1, 5.4],
  [2.3, 6.6], [3.7, 6.6], [0.9, 6.6], [5.1, 6.6], [2.3, 7.8], [3.7, 7.8], [0.9, 7.8], [5.1, 7.8],
]

function Desk({ a, i, selected, onClick, anim }: { a: Agent; i: number; selected: boolean; onClick: () => void; anim: boolean }) {
  const [gx, gy] = SLOTS[i % SLOTS.length]
  const p = iso(gx, gy)
  const busy = BUSY.has(a.status)
  const waiting = ['queued', 'waiting_gpu', 'waiting_ram'].includes(a.status)
  const col = STATUS_COLORS[a.status] || '#64748b'
  const dept = DEPT_COLORS[a.department] || '#8B5CF6'
  const offline = a.lifecycle !== 'active'
  const bubble = busy ? (a.current_task || fmtStatus(a.status))
    : waiting ? (a.status === 'waiting_gpu' ? 'Waiting for GPU…' : a.status === 'waiting_ram' ? 'Waiting for RAM…' : a.engine === 'llm' ? 'Queued for the AI brain' : 'Queued in pipeline')
    : a.status === 'waiting_approval' ? 'Awaiting your approval' : a.status === 'failed' ? 'Task failed' : ''
  const text = bubble.length > 30 ? bubble.slice(0, 29) + '…' : bubble
  return (
    <g onClick={onClick} style={{ cursor: 'pointer', opacity: offline ? 0.45 : 1 }} role="button" aria-label={`${a.name}, ${a.title}, ${a.status}`}>
      {/* floor highlight */}
      <polygon points={pts([[gx - .55, gy - .45], [gx + .55, gy - .45], [gx + .55, gy + .55], [gx - .55, gy + .55]])}
        fill={selected ? '#F5B70033' : '#ffffff06'} stroke={selected ? '#F5B700' : '#ffffff10'} />
      {/* chair */}
      <ellipse cx={p.X} cy={p.Y + 22} rx={14} ry={7} fill="#080808" />
      {/* person */}
      <g className={busy && anim ? 'agent-busy' : ''}>
        <rect x={p.X - 11} y={p.Y - 8} width={22} height={26} rx={9} fill={dept} />
        <circle cx={p.X} cy={p.Y - 16} r={9} fill={SKIN[i % SKIN.length]} />
        <path d={`M${p.X - 9},${p.Y - 17} q9,-14 18,0 q-4,-6 -9,-6 q-5,0 -9,6z`} fill={HAIR[(i * 7) % HAIR.length]} />
      </g>
      {/* desk */}
      <polygon points={pts([[gx - .45, gy - .35], [gx + .45, gy - .35], [gx + .45, gy + .05], [gx - .45, gy + .05]])}
        transform="translate(0,-6)" fill="#2a2a2a" stroke="#3a3a3a" />
      <polygon points={pts([[gx - .45, gy + .05], [gx + .45, gy + .05]]) + ' ' + (() => { const a1 = iso(gx + .45, gy + .05); const a2 = iso(gx - .45, gy + .05); return `${a1.X},${a1.Y + 8} ${a2.X},${a2.Y + 8}` })()}
        transform="translate(0,-6)" fill="#1c1c1c" />
      {/* monitor */}
      {(() => { const m = iso(gx, gy - .2); return (
        <g>
          <rect x={m.X - 17} y={m.Y - 38} width={34} height={22} rx={3} fill="#141414" stroke="#3a3a3a" />
          <rect x={m.X - 14} y={m.Y - 35} width={28} height={16} rx={2} fill={busy ? col : waiting ? '#a78bfa55' : '#1c1c1c'}
            className={busy && anim ? 'screen-busy' : ''} opacity={busy ? .85 : 1} />
          <rect x={m.X - 2} y={m.Y - 16} width={4} height={6} fill="#3a3a3a" />
        </g>) })()}
      {/* status dot */}
      <circle cx={p.X + 16} cy={p.Y - 24} r={5} fill={col} stroke="#0A0A0A" strokeWidth={2} />
      {/* nameplate */}
      <rect x={p.X - 46} y={p.Y + 30} width={92} height={30} rx={6} fill="#0A0A0Aee" stroke={selected ? '#F5B700' : '#ffffff1a'} />
      <text x={p.X} y={p.Y + 43} textAnchor="middle" fontSize={11} fontWeight={600} fill="#F8FAFC">{a.name}</text>
      <text x={p.X} y={p.Y + 55} textAnchor="middle" fontSize={8.5} fill="#94a3b8">{a.title.length > 22 ? a.title.slice(0, 21) + '…' : a.title}</text>
      {/* speech bubble */}
      {text && (
        <g>
          <rect x={p.X - 78} y={p.Y - 78} width={156} height={22} rx={11} fill="#F8FAFC" stroke={col} strokeWidth={1.5} />
          <path d={`M${p.X - 5},${p.Y - 56} l5,7 l5,-7z`} fill="#F8FAFC" />
          <text x={p.X} y={p.Y - 63} textAnchor="middle" fontSize={9.5} fill="#0A0A0A">{text}</text>
        </g>
      )}
      {busy && a.progress > 0 && a.progress < 1 && (
        <g>
          <rect x={p.X - 20} y={p.Y + 62} width={40} height={3} rx={1.5} fill="#ffffff22" />
          <rect x={p.X - 20} y={p.Y + 62} width={40 * a.progress} height={3} rx={1.5} fill={col} />
        </g>
      )}
    </g>
  )
}

function Plant({ x, y }: { x: number; y: number }) {
  const p = iso(x, y)
  return (
    <g>
      <path d={`M${p.X - 10},${p.Y} l3,14 h14 l3,-14z`} fill="#78350f" />
      <circle cx={p.X - 6} cy={p.Y - 8} r={9} fill="#15803d" /><circle cx={p.X + 6} cy={p.Y - 10} r={9} fill="#16a34a" />
      <circle cx={p.X} cy={p.Y - 20} r={9} fill="#22c55e" />
    </g>
  )
}

export default function Office() {
  const { agents, handovers, connected, refreshAgents, health } = useLive()
  const [sel, setSel] = useState<string | null>(null)
  const [mode, setMode] = useState<'full' | 'reduced' | 'static'>(() => (localStorage.getItem('officeAnim') as any) || 'full')
  const [hidden, setHidden] = useState(document.hidden)
  const [testOut, setTestOut] = useState<string>('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { localStorage.setItem('officeAnim', mode) }, [mode])
  useEffect(() => {
    const f = () => setHidden(document.hidden)
    document.addEventListener('visibilitychange', f)
    return () => document.removeEventListener('visibilitychange', f)
  }, [])
  const active = useMemo(() => agents.filter((a) => a.lifecycle !== 'archived'), [agents])
  const index = useMemo(() => Object.fromEntries(active.map((a, i) => [a.code, i])), [active])
  const recent = handovers.filter((h) => Date.now() - h.at < 6000)
  const [, force] = useState(0)
  useEffect(() => { if (!recent.length) return; const t = setTimeout(() => force((n) => n + 1), 6100); return () => clearTimeout(t) }, [recent.length])
  const agent = active.find((a) => a.code === sel)
  const anim = mode !== 'static'
  const busyCount = active.filter((a) => BUSY.has(a.status)).length
  const queued = active.filter((a) => ['queued', 'waiting_gpu', 'waiting_ram'].includes(a.status)).length

  const runTest = async () => {
    if (!agent) return
    setBusy(true); setTestOut('')
    try { setTestOut(JSON.stringify(await api.post(`/agents/${agent.code}/test`, { prompt: 'Introduce yourself and your job in one sentence.' }), null, 1)) }
    catch (e: any) { setTestOut('Error: ' + e.message) }
    setBusy(false)
  }
  const toggle = async () => {
    if (!agent) return
    await api.post(`/agents/${agent.code}/lifecycle/${agent.lifecycle === 'active' ? 'pause' : 'activate'}`)
    refreshAgents()
  }

  const H = iso(6.3, 8.6).Y + 90
  return (
    <div className="flex h-full flex-col gap-3 lg:flex-row">
      <div className="card relative min-h-[420px] flex-1 overflow-hidden pt-8">
        <div className="absolute left-4 top-3 z-10 flex flex-wrap items-center gap-2 text-xs">
          <Badge status={connected ? 'completed' : 'failed'} label={connected ? 'Live: backend events' : 'Disconnected'} />
          <span className="muted">{busyCount} working · {queued} queued · brain: {health?.brain ?? '…'}</span>
        </div>
        <div className="absolute right-3 top-3 z-10 flex gap-1 text-xs">
          {(['full', 'reduced', 'static'] as const).map((m) => (
            <button key={m} onClick={() => setMode(m)} className={`rounded-md px-2 py-1 capitalize ${mode === m ? 'bg-gold text-black' : 'bg-white/5'}`}>{m}</button>
          ))}
        </div>
        <svg viewBox={`20 0 1120 ${H}`} className={`h-full w-full ${mode === 'full' ? 'office-anim' : mode === 'reduced' ? 'office-anim' : ''} ${hidden || mode === 'reduced' ? 'office-paused' : ''}`}
          preserveAspectRatio="xMidYMid meet">
          <defs>
            <linearGradient id="wall" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#141414" /><stop offset="1" stopColor="#0d0d0d" /></linearGradient>
            <linearGradient id="win" x1="0" x2="1" y1="0" y2="1"><stop offset="0" stopColor="#3a2f0b" /><stop offset="1" stopColor="#1a1608" /></linearGradient>
          </defs>
          {/* back walls */}
          <polygon points={`${iso(-.3, -.3).X},${iso(-.3, -.3).Y} ${iso(6.3, -.3).X},${iso(6.3, -.3).Y} ${iso(6.3, -.3).X},${iso(6.3, -.3).Y - 150} ${iso(-.3, -.3).X},${iso(-.3, -.3).Y - 150}`} fill="url(#wall)" />
          <polygon points={`${iso(-.3, -.3).X},${iso(-.3, -.3).Y} ${iso(-.3, 8.6).X},${iso(-.3, 8.6).Y} ${iso(-.3, 8.6).X},${iso(-.3, 8.6).Y - 150} ${iso(-.3, -.3).X},${iso(-.3, -.3).Y - 150}`} fill="#0f0f0f" />
          {/* windows on left wall */}
          {[1.5, 3.5, 5.5, 7.5].map((y) => { const a = iso(-.3, y - .6), b = iso(-.3, y + .6); return (
            <polygon key={y} points={`${a.X},${a.Y - 120} ${b.X},${b.Y - 120} ${b.X},${b.Y - 40} ${a.X},${a.Y - 40}`} fill="url(#win)" stroke="#2a2a2a" />) })}
          {/* branding on back wall */}
          {(() => { const c = iso(3, -.3); return (
            <g>
              <text x={c.X} y={c.Y - 92} textAnchor="middle" fontSize={30} fontWeight={700} fill="#D4AF37" letterSpacing={6}
                transform={`skewY(26.57) translate(0 ${-Math.tan(26.57 * Math.PI / 180) * c.X})`}>BISHWA AI STUDIO</text>
              <text x={c.X} y={c.Y - 68} textAnchor="middle" fontSize={12} fill="#94a3b8" letterSpacing={3}
                transform={`skewY(26.57) translate(0 ${-Math.tan(26.57 * Math.PI / 180) * c.X})`}>YOUR AUTONOMOUS CREATIVE AGENCY</text>
            </g>) })()}
          {/* floor */}
          <polygon points={pts([[-.3, -.3], [6.3, -.3], [6.3, 8.6], [-.3, 8.6]])} fill="#121212" stroke="#1c1c1c" />
          {Array.from({ length: 7 }, (_, k) => <polyline key={'gx' + k} points={pts([[k, -.3], [k, 8.6]])} stroke="#ffffff08" fill="none" />)}
          {Array.from({ length: 10 }, (_, k) => <polyline key={'gy' + k} points={pts([[-.3, k], [6.3, k]])} stroke="#ffffff08" fill="none" />)}
          {/* meeting table */}
          <ellipse cx={iso(3, 3.15).X} cy={iso(3, 3.15).Y} rx={120} ry={52} fill="#1c1c1c" stroke="#3a3a3a" />
          <ellipse cx={iso(3, 3.15).X} cy={iso(3, 3.15).Y - 6} rx={120} ry={52} fill="#1f1f1f" stroke="#D4AF3766" />
          <text x={iso(3, 3.15).X} y={iso(3, 3.15).Y - 2} textAnchor="middle" fontSize={11} fill="#94a3b8">Meeting Table</text>
          <Plant x={6} y={-.1} /><Plant x={-.1} y={8.3} /><Plant x={6.1} y={8.3} /><Plant x={3} y={4.6} />
          {/* handovers */}
          {recent.map((h, k) => {
            if (!(h.from in index) || !(h.to in index)) return null
            const [ax, ay] = SLOTS[index[h.from] % SLOTS.length], [bx, by] = SLOTS[index[h.to] % SLOTS.length]
            const A = iso(ax, ay), B = iso(bx, by)
            const d = `M${A.X},${A.Y - 10} Q${(A.X + B.X) / 2},${Math.min(A.Y, B.Y) - 90} ${B.X},${B.Y - 10}`
            return (
              <g key={k + h.from + h.at}>
                <path d={d} fill="none" stroke="#D4AF37" strokeWidth={2} strokeDasharray="6 6" className="handover-line" />
                {anim && <rect width={14} height={10} rx={2} fill="#D4AF37" x={-7} y={-5}>
                  <animateMotion dur="1.6s" repeatCount="indefinite" path={d} />
                </rect>}
              </g>
            )
          })}
          {/* desks sorted back-to-front for correct overlap */}
          {active.map((a, i) => ({ a, i })).sort((p, q) => (SLOTS[p.i % SLOTS.length][0] + SLOTS[p.i % SLOTS.length][1]) - (SLOTS[q.i % SLOTS.length][0] + SLOTS[q.i % SLOTS.length][1]))
            .map(({ a, i }) => <Desk key={a.code} a={a} i={i} anim={anim} selected={sel === a.code} onClick={() => { setSel(a.code); setTestOut('') }} />)}
        </svg>
      </div>

      <aside className="card w-full shrink-0 overflow-y-auto p-4 lg:w-80">
        {!agent ? (
          <div className="text-sm">
            <h3 className="mb-2 font-semibold">AI Office</h3>
            <p className="muted">Click an employee to open their management panel. Status, speech bubbles and gold handover lines come
              from real backend events. Writing employees share one brain ({health?.brain ?? 'local Qwen'}). On local Qwen only one thinks at a time —
              the rest show <b>Queued</b> or <b>Waiting for GPU</b>.</p>
            <div className="mt-4 space-y-1">
              {active.map((a) => (
                <button key={a.code} onClick={() => setSel(a.code)} className="flex w-full items-center justify-between rounded-md px-2 py-1 text-left hover:bg-white/5">
                  <span>{a.name} <span className="muted text-xs">· {a.title}</span></span>
                  <span className="h-2 w-2 rounded-full" style={{ background: STATUS_COLORS[a.status] }} />
                </button>
              ))}
            </div>
            <Link to="/hire" className="mt-4 inline-block text-sm text-electric">+ Hire an AI employee</Link>
          </div>
        ) : (
          <div className="space-y-3 text-sm">
            <div className="flex items-start justify-between">
              <div>
                <div className="text-lg font-semibold">{agent.name}</div>
                <div className="muted">{agent.title} · {agent.department}</div>
              </div>
              <button className="muted" onClick={() => setSel(null)} aria-label="Close">✕</button>
            </div>
            <Badge status={agent.status} />
            <dl className="grid grid-cols-2 gap-2 text-xs">
              <dt className="muted">Model / engine</dt><dd>{agent.engine === 'llm' ? (health?.brain ?? 'Local Qwen') : agent.model.replace('engine:', '') + ' engine'}</dd>
              <dt className="muted">Current task</dt><dd>{agent.current_task || '—'}</dd>
              <dt className="muted">Progress</dt><dd>{Math.round(agent.progress * 100)}%</dd>
              <dt className="muted">Completed jobs</dt><dd>{agent.completed_jobs}</dd>
              <dt className="muted">Failed jobs</dt><dd>{agent.failed_jobs}</dd>
              <dt className="muted">Hands over to</dt><dd>{agents.find((x) => x.code === agent.handover_to)?.name || '—'}</dd>
              <dt className="muted">Lifecycle</dt><dd className="capitalize">{agent.lifecycle}</dd>
            </dl>
            <div><div className="muted mb-1 text-xs">Tools</div><div className="flex flex-wrap gap-1">{agent.tools.map((t) => <span key={t} className="rounded bg-white/5 px-1.5 py-0.5 text-[11px]">{t}</span>)}</div></div>
            <div><div className="muted mb-1 text-xs">Responsibilities</div><ul className="list-disc pl-4 text-xs">{agent.responsibilities.map((r) => <li key={r}>{r}</li>)}</ul></div>
            <div className="flex flex-wrap gap-2">
              <Btn onClick={runTest} busy={busy} disabled={agent.engine !== 'llm'} title={agent.engine !== 'llm' ? 'Media engine – tested through projects' : ''}>Test agent</Btn>
              <Btn variant="ghost" onClick={toggle}>{agent.lifecycle === 'active' ? 'Pause' : 'Activate'}</Btn>
              <Link to={`/employees?edit=${agent.code}`}><Btn variant="ghost">Edit</Btn></Link>
            </div>
            {testOut && <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded bg-black/30 p-2 text-[11px]">{testOut}</pre>}
          </div>
        )}
      </aside>
    </div>
  )
}

export function OfficeMini() {
  return <Card title="AI Office">Open the office to watch your team.</Card>
}
