import { useState } from 'react'
import { useLiveQuotes } from '@/lib/live'
import LiveBadge from '../components/LiveBadge'
import { TradeRowCard, TradeSections, type TradeRow } from '../components/TradeList'
import { LuLoaderCircle, LuLogOut } from 'react-icons/lu'
import type { OptionPosition } from '@/types/api'
import type { OptionOrderRequest } from '../api/queries'
import type { Tone } from '../components/badges'
import { Button } from '@/components/ui/button'
import { useOptionPositions } from '../api/queries'
import OptionOrderDialog from '../components/OptionOrderDialog'
import Stat from '../components/Stat'
import { UpstoxError } from '../components/UpstoxConnect'
import { dateTime, inr, istToday, pnlInr, price, tone } from '../format'

export const STATUS_TONE: Record<string, Tone> = { PENDING: 'warning', OPEN: 'success', EXITING: 'warning', CLOSED: 'muted', CANCELLED: 'muted', FAILED: 'danger' }
export const STATUS_LABEL: Record<string, string> = { PENDING: 'buy pending', OPEN: 'holding', EXITING: 'selling', CLOSED: 'closed', CANCELLED: 'cancelled', FAILED: 'failed' }
const ACTIVE = ['PENDING', 'OPEN', 'EXITING']

export const isActive = (p: OptionPosition): boolean => ACTIVE.includes(p.status)
export const netPnl = (p: OptionPosition): number | null => (p.pnl == null ? null : p.pnl - (p.charges || 0))

/** "NIFTY 25700 CE" for options, "TCS · shares" for stocks. */
export function positionKind(p: OptionPosition): string {
  return p.segment === 'equity' ? 'Shares · intraday' : `Option ${p.option_type || ''}${p.expiry ? ` · exp ${p.expiry}` : ''}`
}

/** One EMA position (shares or option) as a generic trade row. */
export function positionRow(p: OptionPosition, onExit?: (id: number) => void): TradeRow {
  const open = isActive(p)
  return {
    id: p.id, symbol: p.trading_symbol, side: 'LONG', quantity: p.qty,
    entry: p.entry_price ?? p.limit_price, now: open ? p.ltp : p.exit_price, live: open && !!p.live,
    pnl: open ? p.unrealised_pnl : netPnl(p),
    kind: p.segment === 'equity' ? 'Shares' : `Option ${p.option_type || ''}`.trim(),
    source: p.plan_id ? 'auto' : 'manual',
    tags: [STATUS_LABEL[p.status] || p.status.toLowerCase(), p.plan_id ? 'Autopilot' : 'By hand', ...(p.mode === 'paper' ? ['paper'] : [])],
    note: [positionKind(p), p.note, !open && p.charges ? `charges ≈ ${inr(p.charges)}` : ''].filter(Boolean).join(' · '),
    opened: p.opened_at || p.created_at, closedAt: p.closed_at,
    details: [
      ['Status', STATUS_LABEL[p.status] || p.status], ['Bought by', p.plan_id ? `Autopilot (plan #${p.plan_id})` : 'By hand'],
      ['Mode', p.mode === 'paper' ? 'Paper (virtual money)' : p.mode ? 'Real money' : null],
      ['Instrument', positionKind(p)], ['Underlying', p.underlying], ['Strike', p.strike], ['Expiry', p.expiry],
      ['Lots', p.lots && p.lot_size ? `${p.lots} × ${p.lot_size}` : null], ['Product', p.product],
      ['Signal', p.signal ? `${p.signal}${p.signal_time ? ` at ${dateTime(p.signal_time)}` : ''}` : null],
      ['Limit price', p.limit_price != null ? price(p.limit_price) : null], ['Placed', p.created_at ? dateTime(p.created_at) : null],
      ['Gross P&L', p.pnl != null ? pnlInr(p.pnl) : null], ['Charges', p.charges ? inr(p.charges) : null],
      ['Exit requested', p.exit_wanted],
    ],
    action: onExit && p.status === 'OPEN' ? <Button size="sm" variant="outline" onClick={() => onExit(p.id)}><LuLogOut /> Exit</Button> : undefined,
  }
}

/** One EMA position as a card: what, who bought it, status, P&L, and Exit while held. */
export function PositionCard({ p, onExit }: { p: OptionPosition; onExit?: (id: number) => void }) {
  return <TradeRowCard p={positionRow(p, onExit)} />
}

export default function EmaPositionsPage() {
  const q = useOptionPositions()
  const [order, setOrder] = useState<OptionOrderRequest | null>(null)
  // live Upstox option / share price for open positions: LTP and open P&L move with every tick
  const live = useLiveQuotes((q.data?.positions || []).filter(isActive).map((p) => ({ key: p.instrument_key })))
  const rows = (q.data?.positions || []).map((p) => {
    const lq = isActive(p) ? live({ key: p.instrument_key }) : undefined
    return lq ? { ...p, live: true, ltp: lq.ltp, unrealised_pnl: p.entry_price ? Math.round((lq.ltp - p.entry_price) * p.qty * 100) / 100 : p.unrealised_pnl } : p
  })
  const open = rows.filter(isActive)
  const today = istToday()
  const closedToday = rows.filter((p) => p.status === 'CLOSED' && String(p.closed_at || '').startsWith(today))
  const exit = (id: number) => setOrder({ exitId: id })

  if (q.error) return <UpstoxError error={q.error} />
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Stat label="Open positions" value={String(open.length)} note={`${open.filter((p) => p.plan_id).length} from the autopilot`} />
        <Stat label="Open P&L" value={pnlInr(open.reduce((a, p) => a + (p.unrealised_pnl || 0), 0))}
          valueClass={tone(open.reduce((a, p) => a + (p.unrealised_pnl || 0), 0))} note="at the live price" />
        <Stat label="Closed today" value={pnlInr(closedToday.reduce((a, p) => a + (netPnl(p) || 0), 0))}
          valueClass={tone(closedToday.reduce((a, p) => a + (netPnl(p) || 0), 0))} note={`${closedToday.length} trades, after estimated charges`} />
        <Stat label="Money in positions" value={inr(open.reduce((a, p) => a + (p.invested || 0), 0))} />
      </div>
      {q.isLoading && <div className="flex justify-center p-6 text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>}
      {!q.isLoading && (
        <TradeSections open={open.map((p) => positionRow(p, exit))} closed={rows.filter((p) => !isActive(p)).map((p) => positionRow(p))}
          openText="Shares and options from the 9/21 EMA system — bought by hand on Today, or by the Autopilot. Exiting always asks for confirmation."
          closedText="Sold, cancelled and failed trades, newest first, after estimated charges." empty="Nothing open." actions={open.length ? <LiveBadge>LIVE PRICES</LiveBadge> : undefined} />
      )}
      {order && <OptionOrderDialog request={order} onClose={() => setOrder(null)} />}
    </div>
  )
}
