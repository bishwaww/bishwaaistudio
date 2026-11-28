import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { api, type Agent } from './api'

export type LiveEvent = { kind: string; data: any; ts: string }
type Handover = { from: string; to: string; project_id: number; at: number }

type Ctx = {
  agents: Agent[]; refreshAgents: () => void; feed: LiveEvent[]; handovers: Handover[]
  connected: boolean; projectTick: number; health: any
}
const LiveCtx = createContext<Ctx>(null as unknown as Ctx)
export const useLive = () => useContext(LiveCtx)

export function LiveProvider({ children }: { children: ReactNode }) {
  const [agents, setAgents] = useState<Agent[]>([])
  const [feed, setFeed] = useState<LiveEvent[]>([])
  const [handovers, setHandovers] = useState<Handover[]>([])
  const [connected, setConnected] = useState(false)
  const [projectTick, setProjectTick] = useState(0)
  const [health, setHealth] = useState<any>(null)
  const timer = useRef<number | undefined>(undefined)

  const refreshAgents = useCallback(() => { api.get<Agent[]>('/agents').then(setAgents).catch(() => {}) }, [])

  useEffect(() => {
    refreshAgents()
    api.get('/health').then(setHealth).catch(() => setHealth(null))
    const es = new EventSource('/api/events')
    es.onopen = () => setConnected(true)
    es.onerror = () => setConnected(false)
    es.onmessage = (m) => {
      const ev: LiveEvent = JSON.parse(m.data)
      if (ev.kind === 'agent') {
        setAgents((prev) => prev.map((a) => (a.code === ev.data.code ? { ...a, ...ev.data } : a)))
      } else if (ev.kind === 'agents_changed') {
        refreshAgents()
      } else if (ev.kind === 'handover') {
        setHandovers((h) => [...h.slice(-5), { ...ev.data, at: Date.now() }])
      }
      if (ev.kind === 'project' || ev.kind === 'agent' || ev.kind === 'log') {
        window.clearTimeout(timer.current)
        timer.current = window.setTimeout(() => setProjectTick((t) => t + 1), 400)
      }
      if (ev.kind !== 'agent') setFeed((f) => [ev, ...f].slice(0, 80))
    }
    const hb = window.setInterval(() => api.get('/health').then(setHealth).catch(() => setHealth(null)), 30000)
    return () => { es.close(); window.clearInterval(hb) }
  }, [refreshAgents])

  return (
    <LiveCtx.Provider value={{ agents, refreshAgents, feed, handovers, connected, projectTick, health }}>
      {children}
    </LiveCtx.Provider>
  )
}
