import type { ButtonHTMLAttributes, ReactNode } from 'react'
import { STATUS_COLORS, fmtStatus } from './api'

export function Card({ children, className = '', title, actions }: { children: ReactNode; className?: string; title?: ReactNode; actions?: ReactNode }) {
  return (
    <section className={`card p-4 ${className}`}>
      {(title || actions) && (
        <div className="mb-3 flex items-center justify-between gap-2">
          <h3 className="text-sm font-semibold tracking-wide">{title}</h3>
          <div className="flex gap-2">{actions}</div>
        </div>
      )}
      {children}
    </section>
  )
}

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'ghost' | 'gold' | 'danger'; busy?: boolean }
export function Btn({ variant = 'primary', busy, className = '', children, disabled, ...rest }: BtnProps) {
  const styles = {
    primary: 'bg-gold hover:bg-[#FFCB2E] text-black font-medium',
    ghost: 'bg-white/[.04] hover:bg-white/[.08] border border-white/10',
    gold: 'bg-gradient-to-b from-[#FFD54A] to-[#F5B700] hover:brightness-110 text-black font-semibold shadow-[0_6px_20px_-8px_#F5B700]',
    danger: 'bg-red-600/80 hover:bg-red-600 text-white',
  }[variant]
  return (
    <button className={`rounded-xl px-3.5 py-1.5 text-sm transition active:scale-[.98] disabled:opacity-40 ${styles} ${className}`}
      disabled={disabled || busy} {...rest}>
      {busy ? '…' : children}
    </button>
  )
}

export function Badge({ status, label }: { status: string; label?: string }) {
  const c = STATUS_COLORS[status] || '#737373'
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-medium capitalize"
      style={{ background: c + '22', color: c, border: `1px solid ${c}55` }}>
      <span className="h-1.5 w-1.5 rounded-full" style={{ background: c }} />
      {label ?? fmtStatus(status)}
    </span>
  )
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="muted mt-1 text-sm">{subtitle}</p>}
      </div>
      <div className="flex gap-2">{actions}</div>
    </div>
  )
}

export function Stat({ label, value, sub, color = '#F5B700' }: { label: string; value: ReactNode; sub?: ReactNode; color?: string }) {
  return (
    <div className="card p-4">
      <div className="muted text-xs uppercase tracking-wider">{label}</div>
      <div className="mt-1 text-2xl font-semibold" style={{ color }}>{value}</div>
      {sub && <div className="muted mt-1 text-xs">{sub}</div>}
    </div>
  )
}

export function Meter({ value, max, color = '#3B82F6' }: { value: number; max: number; color?: string }) {
  const pct = max ? Math.min(100, (value / max) * 100) : 0
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-white/10">
      <div className="h-full rounded-full transition-all" style={{ width: `${pct}%`, background: color }} />
    </div>
  )
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null
  return <div className="mb-3 rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-sm text-red-300">{error}</div>
}

export function NotBuilt({ name, note }: { name: string; note: string }) {
  return (
    <div>
      <PageHeader title={name} />
      <Card>
        <Badge status="draft" label="Not implemented yet" />
        <p className="muted mt-3 text-sm">{note}</p>
      </Card>
    </div>
  )
}

export const fmtDate = (s?: string | null) => (s ? new Date(s.endsWith('Z') || s.includes('+') ? s : s + 'Z').toLocaleString() : '—')
