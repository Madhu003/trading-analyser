import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'
import { ToneBadge } from './badges'
import { inr, num, tone } from '../format'

export interface PosCardProps {
  side: 'LONG' | 'SHORT'
  symbol: string
  quantity: number | string
  entry: number
  /** latest price for an open position, or the exit price for a closed one */
  now?: number | null
  pnl?: number | null
  stop?: string | number | null
  leverage?: string | number | null
  /** third-line note for a closed trade, e.g. "Stop-loss" */
  note?: string
  /** the button on the third line (Sell / Close) */
  action?: ReactNode
}

/** One crypto position in 3 lines: (1) side · coin · P&L  (2) quantity @ entry → price  (3) stop-loss · leverage · action. */
export default function CryptoPosCard({ side, symbol, quantity, entry, now, pnl, stop, leverage, note, action }: PosCardProps) {
  const lev = leverage && String(leverage) !== '1' ? `${leverage}x` : ''
  const third = [note || (stop != null && stop !== '' ? `Stop ${stop}` : ''), lev].filter(Boolean).join(' · ')
  return (
    <div className="space-y-1 rounded-lg border p-3 text-sm">
      <div className="flex items-center justify-between gap-2">
        <span className="flex min-w-0 items-center gap-2">
          <ToneBadge tone={side === 'LONG' ? 'success' : 'danger'}>{side}</ToneBadge>
          <b className="truncate">{symbol}</b>
        </span>
        <b className={cn('shrink-0 tabular-nums', tone(pnl ?? 0))}>{pnl != null ? inr(pnl) : '—'}</b>
      </div>
      <div className="truncate tabular-nums text-muted-foreground">
        {Number(quantity)} @ {num(entry)}{now != null ? <> → {num(now)}</> : null}
      </div>
      <div className="flex min-h-7 items-center justify-between gap-2 text-xs text-muted-foreground">
        <span className="min-w-0 truncate tabular-nums">{third || ' '}</span>
        {action}
      </div>
    </div>
  )
}
