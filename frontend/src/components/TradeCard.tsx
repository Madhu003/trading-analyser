import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'
import LiveDot from './LiveDot'
import { ToneBadge } from './badges'
import { istShort, pnlInr, price, tone } from '../format'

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
  /** when it was opened (IST is applied here) */
  opened?: string | null
  /** makes the whole card tappable (opens the details) */
  onOpen?: () => void
  className?: string
}

/** One position of any system in 3 lines: (1) side · symbol · tags · P&L  (2) quantity @ entry → price  (3) stop · target · leverage · action. */
export default function TradeCard({ side, symbol, name, quantity, entry, now, live, pnl, stop, target, leverage, tags, note, action, opened, onOpen, className }: TradeCardProps) {
  const lev = leverage && String(leverage) !== '1' ? `${leverage}x` : ''
  const has = (v: unknown) => v != null && v !== '' && v !== 0
  const third = [note, !note && has(stop) ? `Stop ${price(stop)}` : '', !note && has(target) ? `Target ${price(target)}` : '', lev].filter(Boolean).join(' · ')
  return (
    <div className={cn('space-y-1 rounded-lg border p-3 text-sm', onOpen && 'cursor-pointer transition-colors hover:bg-muted/40 focus-visible:outline-2 focus-visible:outline-ring', className)}
      {...(onOpen ? { role: 'button', tabIndex: 0, 'aria-label': `${symbol} details`, onClick: onOpen,
        onKeyDown: (e: React.KeyboardEvent) => { if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); onOpen() } } } : {})}>
      <div className="flex items-center justify-between gap-2">
        <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
          {side && <ToneBadge tone={side === 'LONG' ? 'success' : 'danger'}>{side}</ToneBadge>}
          <b className="truncate">{symbol}</b>
          {name && <span className="hidden truncate text-xs text-muted-foreground sm:inline">{name}</span>}
          {tags}
        </span>
        <b className={cn('shrink-0 tabular-nums', tone(pnl ?? 0))}>{pnlInr(pnl)}</b>
      </div>
      <div className="flex items-center justify-between gap-2 text-muted-foreground">
        <span className="min-w-0 truncate tabular-nums">
          {Number(quantity)}{entry != null ? <> @ {price(entry)}</> : null}{now != null ? <> → {price(now)}{live && <LiveDot />}</> : null}
        </span>
        {opened && <span className="shrink-0 text-xs tabular-nums">{istShort(opened)}</span>}
      </div>
      <div className="flex min-h-7 items-center justify-between gap-2 text-xs text-muted-foreground">
        <span className="min-w-0 truncate tabular-nums">{third || ' '}</span>
        {action && <span onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>{action}</span>}
      </div>
    </div>
  )
}
