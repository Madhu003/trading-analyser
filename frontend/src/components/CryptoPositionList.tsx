import { useMemo } from 'react'
import type { CryptoPosition } from '../types/api'
import { NoMatch, distinctFacet, useCardFilter, type Facet } from './CardFilter'
import CryptoPosCard from './CryptoPosCard'
import { istShort, pnlInr, tone } from '../format'
import { cn } from '@/lib/utils'

/** Open or closed crypto positions as 3-line cards, with search + filters. */
export default function PositionList({ rows, closed }: { rows: CryptoPosition[]; closed?: boolean }) {
  const facets = useMemo<Facet<CryptoPosition>[]>(() => [
    { key: 'side', label: 'Side', get: (p) => p.order_type, options: [{ value: 'LONG', label: 'LONG' }, { value: 'SHORT', label: 'SHORT' }] },
    { key: 'pnl', label: 'P&L', get: (p) => { const v = closed ? p.pnl : Number(p.unrealized_pnl); return v == null || Number.isNaN(v) ? null : v > 0 ? 'profit' : v < 0 ? 'loss' : 'flat' },
      options: [{ value: 'profit', label: 'In profit' }, { value: 'loss', label: 'In loss' }] },
    distinctFacet('coin', 'Coin', rows, (p) => p.symbol, 12, (v) => v.replace(/USDT$/, '')),
  ], [rows, closed])
  const { shown, bar } = useCardFilter(rows, facets, (p) => `${p.symbol} ${p.order_type} ${p.reason || ''}`, 'Search coin or side')
  const vals = shown.map((p) => (closed ? p.pnl : Number(p.unrealized_pnl))).filter((v): v is number => v != null && !Number.isNaN(v))
  const total = vals.reduce((a, b) => a + b, 0)
  const wins = vals.filter((v) => v > 0).length
  if (!rows.length) return <p className="text-sm text-muted-foreground">{closed ? 'No closed trades yet.' : 'No open positions.'}</p>
  return (
    <div className="space-y-2">
      {bar}
      {!shown.length && <NoMatch />}
      {!!vals.length && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-muted/50 px-3 py-2 text-sm">
          <span className="text-muted-foreground">{closed ? 'Total P&L' : 'Open P&L'} · {shown.length} {closed ? 'trades' : 'positions'}{closed && ` · ${wins} won, ${vals.length - wins} lost`}</span>
          <b className={cn('tabular-nums', tone(total))}>{pnlInr(total)}</b>
        </div>
      )}
      {shown.map((p, i) => (
        <CryptoPosCard key={`${p.position_id || p.id || p.symbol}-${i}`} side={p.order_type} symbol={p.symbol} quantity={p.quantity}
          entry={Number(p.entry_price)} now={closed ? Number(p.exit_price) : undefined}
          pnl={closed ? p.pnl : p.unrealized_pnl ? Number(p.unrealized_pnl) : null}
          stop={closed ? undefined : p.stoploss?.price} leverage={p.leverage}
          note={closed ? [p.reason, p.closed_at ? istShort(p.closed_at) : ''].filter(Boolean).join(' · ') : undefined} />
      ))}
    </div>
  )
}

