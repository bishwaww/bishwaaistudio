import { lazy, Suspense, useEffect, useState } from 'react'
import { BrowserRouter, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api } from './api'
import { LiveProvider, useLive } from './store'
import Office from './pages/Office'
import { Dashboard, Hardware, Models, Settings, Usage } from './pages/System'
import { NewProject, ProjectDetail, ProjectList } from './pages/Projects'
import Chat from './pages/Chat'
import ClaudeChat from './pages/ClaudeChat'
import { Companies, Company, WorkspaceLogo, type Workspace } from './pages/Companies'
import { Browser, Updates } from './pages/Extras'
import { Employees, Hire } from './pages/Team'
import { Approvals, Brands, Calendar, Logs, Media } from './pages/Agency'
const Workflow = lazy(() => import('./pages/Workflow'))

type Item = [to: string, label: string, icon: string]
const GROUPS: { title?: string; items: Item[] }[] = [
  { items: [['/', 'Home', '⌂'], ['/claude', 'Claude', '✦']] },
  { title: 'Create', items: [['/projects/new', 'New video', '＋'], ['/projects', 'Projects', '▤'], ['/director', 'Ask the Director', '✎']] },
  { title: 'AI Office', items: [['/office', 'Office', '◫'], ['/employees', 'Team', '☺'], ['/workflow', 'Workflows', '⇄']] },
  { title: 'Library', items: [['/media', 'Media', '▦'], ['/brands', 'Brand memory', '✧']] },
  { title: 'Tools', items: [['/browser', 'Browser', '◍'], ['/calendar', 'Calendar', '▣'], ['/approvals', 'Approvals', '✓']] },
  { title: 'System', items: [['/models', 'Local AI', '◉'], ['/hardware', 'Hardware', '▥'], ['/usage', 'Usage & cost', '$'], ['/logs', 'Activity', '≡'], ['/updates', 'Updates', '↻'], ['/settings', 'Settings', '⚙']] },
]

function NavItem({ to, label, icon, onClick }: { to: string; label: string; icon: string; onClick: () => void }) {
  return (
    <NavLink to={to} end={to === '/' || to === '/projects'} onClick={onClick}
      className={({ isActive }) => `flex items-center gap-2.5 rounded-xl px-3 py-1.5 text-[13px] transition ${isActive ? 'bg-gold/15 font-medium text-gold' : 'text-neutral-300 hover:bg-white/5 hover:text-white'}`}>
      <span className="w-4 text-center text-[13px] opacity-80">{icon}</span>{label}
    </NavLink>
  )
}

function Shell() {
  const { connected, health } = useLive()
  const [open, setOpen] = useState(false)
  const [ws, setWs] = useState<Workspace[]>([])
  const loc = useLocation()
  const navigate = useNavigate()
  useEffect(() => window.bishwa?.onGoto((r) => navigate(r)), [navigate])
  const fullBleed = loc.pathname.startsWith('/browser') || loc.pathname.startsWith('/claude')
  useEffect(() => { document.documentElement.classList.toggle('light', localStorage.getItem('theme') === 'light') }, [])
  useEffect(() => { api.get<Workspace[]>('/workspaces').then(setWs).catch(() => {}) }, [loc.pathname === '/companies'])
  const close = () => setOpen(false)
  return (
    <div className="flex h-full">
      <aside className={`sidebar fixed inset-y-0 left-0 z-30 flex w-60 shrink-0 flex-col border-r border-white/[.06] bg-[#0d0d0d] transition md:static md:translate-x-0 ${open ? 'translate-x-0' : '-translate-x-full'}`}>
        <div className="px-4 pb-3 pt-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#FFD54A] to-[#D99A00] text-lg font-black text-black shadow-[0_6px_20px_-6px_#F5B700]">B</div>
            <div><div className="text-[15px] font-semibold leading-tight tracking-tight">Bishwa <span className="gold-text">AI Studio</span></div>
              <div className="muted text-[10px]">Your autonomous creative agency</div></div>
          </div>
        </div>
        <nav className="flex-1 space-y-3 overflow-y-auto px-2 pb-3">
          {GROUPS.slice(0, 1).map((g, i) => <div key={i} className="space-y-0.5">{g.items.map(([to, l, ic]) => <NavItem key={to} to={to} label={l} icon={ic} onClick={close} />)}</div>)}
          <div>
            <NavLink to="/companies" onClick={close} className="muted mb-1 block px-3 text-[10px] font-semibold uppercase tracking-widest hover:text-gold">Companies</NavLink>
            <div className="space-y-0.5">
              {ws.map((w) => (
                <NavLink key={w.id} to={`/company/${w.id}`} onClick={close}
                  className={({ isActive }) => `flex h-9 items-center gap-2 rounded-xl px-3 transition ${isActive ? 'bg-gold/15' : 'hover:bg-white/5'}`}>
                  {w.has_logo ? <WorkspaceLogo w={w} className="h-4" /> : <><WorkspaceLogo w={w} className="h-5" /><span className="text-[13px] text-neutral-300">{w.name}</span></>}
                  {w.kind === 'work' && <span className="ml-auto rounded bg-white/10 px-1.5 text-[9px] uppercase text-neutral-400">work</span>}
                </NavLink>))}
            </div>
          </div>
          {GROUPS.slice(1).map((g) => (
            <div key={g.title}>
              <div className="muted mb-1 px-3 text-[10px] font-semibold uppercase tracking-widest">{g.title}</div>
              <div className="space-y-0.5">{g.items.map(([to, l, ic]) => <NavItem key={to} to={to} label={l} icon={ic} onClick={close} />)}</div>
            </div>))}
        </nav>
        <div className="border-t border-white/[.06] px-4 py-3 text-[11px]">
          <div className="flex items-center gap-1.5"><span className={`h-1.5 w-1.5 rounded-full ${connected ? 'bg-ok' : 'bg-red-500'}`} /><span className="muted">Studio {connected ? 'online' : 'offline'}</span></div>
          <div className="mt-0.5 flex items-center gap-1.5"><span className={`h-1.5 w-1.5 rounded-full ${health?.claude_active ? 'bg-gold' : health?.model_installed ? 'bg-ok' : 'bg-red-500'}`} />
            <span className="muted truncate" title={health?.claude_reason}>{health?.brain ?? 'checking…'}</span></div>
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-20 bg-black/60 md:hidden" onClick={close} />}
      <main className={`min-w-0 flex-1 ${fullBleed ? 'overflow-hidden p-3' : 'overflow-y-auto p-4 md:p-7'}`}>
        <button className="mb-3 rounded-lg bg-white/5 px-3 py-1 text-sm md:hidden" onClick={() => setOpen(!open)}>☰ Menu</button>
        <Suspense fallback={<p className="muted">Loading…</p>}>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/claude" element={<ClaudeChat />} />
            <Route path="/claude/:id" element={<ClaudeChat />} />
            <Route path="/companies" element={<Companies />} />
            <Route path="/company/:id" element={<Company />} />
            <Route path="/office" element={<Office />} />
            <Route path="/director" element={<Chat />} />
            <Route path="/chat" element={<Chat />} />
            <Route path="/projects" element={<ProjectList />} />
            <Route path="/projects/new" element={<NewProject />} />
            <Route path="/projects/:id" element={<ProjectDetail />} />
            <Route path="/workflow" element={<Workflow />} />
            <Route path="/employees" element={<Employees />} />
            <Route path="/hire" element={<Hire />} />
            <Route path="/brands" element={<Brands />} />
            <Route path="/media" element={<Media />} />
            <Route path="/browser" element={<Browser />} />
            <Route path="/calendar" element={<Calendar />} />
            <Route path="/approvals" element={<Approvals />} />
            <Route path="/logs" element={<Logs />} />
            <Route path="/usage" element={<Usage />} />
            <Route path="/models" element={<Models />} />
            <Route path="/hardware" element={<Hardware />} />
            <Route path="/updates" element={<Updates />} />
            <Route path="/settings" element={<Settings />} />
          </Routes>
        </Suspense>
      </main>
    </div>
  )
}

export default function App() {
  return <BrowserRouter><LiveProvider><Shell /></LiveProvider></BrowserRouter>
}
