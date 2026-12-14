import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'
import LiveDot from './LiveDot'
import { ToneBadge } from './badges'
import { pnlInr, price, tone } from '../format'

export interface TradeCardProps {
  side?: 'LONG' | 'SHORT'
  symbol: string
  /** small grey text after the symbol, e.g. the company name */
  name?: string
  quantity: number | string
  entry?: number | null
  /** latest price for an open position, or the exit price for a closed one */
  now?: number | null
  /** the price is streaming live */
  live?: boolean
  pnl?: number | null
  stop?: string | number | null
  target?: string | number | null
  leverage?: string | number | null
  /** chips next to the symbol: status, Autopilot / By hand, paper … */
  tags?: ReactNode
  /** third-line note for a closed trade, e.g. "Stop-loss · 14 Dec 10:30" */
  note?: string
  /** the button on the third line (Sell / Close / Exit) */
  action?: ReactNode
  className?: string
}

/** One position of any system in 3 lines: (1) side · symbol · tags · P&L  (2) quantity @ entry → price  (3) stop · target · leverage · action. */
export default function TradeCard({ side, symbol, name, quantity, entry, now, live, pnl, stop, target, leverage, tags, note, action, className }: TradeCardProps) {
  const lev = leverage && String(leverage) !== '1' ? `${leverage}x` : ''
  const has = (v: unknown) => v != null && v !== '' && v !== 0
  const third = [note, !note && has(stop) ? `Stop ${price(stop)}` : '', !note && has(target) ? `Target ${price(target)}` : '', lev].filter(Boolean).join(' · ')
  return (
    <div className={cn('space-y-1 rounded-lg border p-3 text-sm', className)}>
      <div className="flex items-center justify-between gap-2">
        <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
          {side && <ToneBadge tone={side === 'LONG' ? 'success' : 'danger'}>{side}</ToneBadge>}
          <b className="truncate">{symbol}</b>
          {name && <span className="hidden truncate text-xs text-muted-foreground sm:inline">{name}</span>}
          {tags}
        </span>
        <b className={cn('shrink-0 tabular-nums', tone(pnl ?? 0))}>{pnlInr(pnl)}</b>
      </div>
      <div className="truncate tabular-nums text-muted-foreground">
        {Number(quantity)}{entry != null ? <> @ {price(entry)}</> : null}{now != null ? <> → {price(now)}{live && <LiveDot />}</> : null}
      </div>
      <div className="flex min-h-7 items-center justify-between gap-2 text-xs text-muted-foreground">
        <span className="min-w-0 truncate tabular-nums">{third || ' '}</span>
        {action}
      </div>
    </div>
  )
}
