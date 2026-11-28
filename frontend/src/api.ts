export type Agent = {
  id: number; code: string; name: string; avatar: string; title: string; department: string; description: string
  system_prompt: string; model: string; engine: string; responsibilities: string[]; tools: string[]
  temperature: number; context_size: number; handover_to: string; max_retries: number; team: string; desk: number
  status: string; lifecycle: string; current_task: string; progress: number; completed_jobs: number
  failed_jobs: number; builtin: boolean
}
export type Scene = {
  id: number; project_id: number; order: number; duration: number; description: string; headline: string
  voiceover: string; image_prompt: string; video_prompt: string; camera: string; transition: string
  asset_id: number | null; provider: string; status: string; locked: boolean
}
export type Task = {
  id: number; project_id: number; step: string; sender_agent: string; receiver_agent: string; status: string
  retry_count: number; error: string; error_code: string; created_at: string; started_at: string | null
  completed_at: string | null; output_data: Record<string, unknown>; depends_on: number[]
}
export type Asset = {
  id: number; kind: string; filename: string; mime: string; size_bytes: number; width: number | null
  height: number | null; duration: number | null; project_id: number | null; brand_id: number | null
  created_at: string
}
export type Project = {
  id: number; name: string; brand_id: number | null; brand: string | null; objective: string; product: string
  instructions: string; target_audience: string; duration: number; aspect_ratio: string; resolution: number
  fps: number; language: string; visual_style: string; voice_type: string; music: string; captions: boolean
  logo: boolean; call_to_action: string; provider: string; status: string; error: string; output_path: string
  concept: Record<string, any>; script: Record<string, any>; research: Record<string, any>
  social: Record<string, any>; qc_report: Record<string, any>; created_at: string
  scenes: Scene[]; tasks: Task[]; assets: Asset[]; renders: any[]; approval: any; has_preview: boolean
  steps_done?: number; steps_total?: number
}
export type Brand = Record<string, any> & { id: number; name: string }

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, headers: {} }
  if (body instanceof FormData) init.body = body
  else if (body !== undefined) {
    init.body = JSON.stringify(body)
    ;(init.headers as Record<string, string>)['Content-Type'] = 'application/json'
  }
  const r = await fetch('/api' + url, init)
  if (!r.ok) {
    let msg = r.statusText
    try {
      const j = await r.json()
      msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail)
    } catch { /* ignore */ }
    throw new Error(msg)
  }
  return r.json()
}

export const api = {
  get: <T = any>(u: string) => req<T>('GET', u),
  post: <T = any>(u: string, b?: unknown) => req<T>('POST', u, b ?? {}),
  put: <T = any>(u: string, b: unknown) => req<T>('PUT', u, b),
  patch: <T = any>(u: string, b: unknown) => req<T>('PATCH', u, b),
  del: <T = any>(u: string) => req<T>('DELETE', u),
  upload: (file: File, kind: string, extra: Record<string, string | number | undefined> = {}) => {
    const fd = new FormData()
    fd.append('file', file)
    fd.append('kind', kind)
    Object.entries(extra).forEach(([k, v]) => v !== undefined && v !== '' && fd.append(k, String(v)))
    return req<Asset>('POST', '/media', fd)
  },
}

export const STATUS_COLORS: Record<string, string> = {
  idle: '#64748b', queued: '#a78bfa', thinking: '#3B82F6', researching: '#38bdf8', planning: '#3B82F6',
  writing: '#60a5fa', generating: '#8B5CF6', rendering: '#f59e0b', reviewing: '#14b8a6',
  waiting_approval: '#D4AF37', waiting_gpu: '#f97316', waiting_ram: '#ef4444', completed: '#22C55E',
  failed: '#ef4444', offline: '#334155', running: '#3B82F6', cancelled: '#64748b', in_production: '#3B82F6',
  awaiting_approval: '#D4AF37', approved: '#22C55E', draft: '#64748b', ready: '#22C55E', paused: '#f59e0b',
  changes_requested: '#f97316', pending: '#D4AF37', rejected: '#ef4444',
}
export const BUSY = new Set(['thinking', 'researching', 'planning', 'writing', 'generating', 'rendering', 'reviewing'])
export const fmtStatus = (s: string) => s.replace(/_/g, ' ')
