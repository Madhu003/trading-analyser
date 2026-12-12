import { useState } from 'react'
import { useLiveQuotes } from '@/lib/live'
import LiveDot from '../components/LiveDot'
import { LuBot, LuHand, LuLoaderCircle, LuLogOut } from 'react-icons/lu'
import type { OptionPosition } from '@/types/api'
import type { OptionOrderRequest } from '../api/queries'
import type { Tone } from '../components/badges'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import { useOptionPositions } from '../api/queries'
import OptionOrderDialog from '../components/OptionOrderDialog'
import Section from '../components/Section'
import Stat from '../components/Stat'
import Tabs from '../components/Tabs'
import { UpstoxError } from '../components/UpstoxConnect'
import { ToneBadge } from '../components/badges'
import { dateTime, inr, num, tone } from '../format'

export const STATUS_TONE: Record<string, Tone> = { PENDING: 'warning', OPEN: 'success', EXITING: 'warning', CLOSED: 'muted', CANCELLED: 'muted', FAILED: 'danger' }
export const STATUS_LABEL: Record<string, string> = { PENDING: 'buy pending', OPEN: 'holding', EXITING: 'selling', CLOSED: 'closed', CANCELLED: 'cancelled', FAILED: 'failed' }
const ACTIVE = ['PENDING', 'OPEN', 'EXITING']

export const isActive = (p: OptionPosition): boolean => ACTIVE.includes(p.status)
export const netPnl = (p: OptionPosition): number | null => (p.pnl == null ? null : p.pnl - (p.charges || 0))

/** "NIFTY 25700 CE" for options, "TCS · shares" for stocks. */
export function positionKind(p: OptionPosition): string {
  return p.segment === 'equity' ? 'Shares · intraday' : `Option ${p.option_type || ''}${p.expiry ? ` · exp ${p.expiry}` : ''}`
}

/** One EMA position as a card: what, who bought it, status, P&L, and Exit while held. */
export function PositionCard({ p, onExit }: { p: OptionPosition; onExit?: (id: number) => void }) {
  const open = isActive(p)
  const pnl = open ? p.unrealised_pnl : netPnl(p)
  return (
    <div className={cn('flex flex-col gap-3 rounded-xl border p-3 sm:flex-row sm:items-center', p.exit_wanted && open && 'border-warning/50')}>
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold">{p.trading_symbol}</span>
          <ToneBadge tone={STATUS_TONE[p.status]}>{STATUS_LABEL[p.status] || p.status.toLowerCase()}</ToneBadge>
          <span className="flex items-center gap-1 text-xs text-muted-foreground">
            {p.plan_id ? <><LuBot className="size-3.5" /> Autopilot</> : <><LuHand className="size-3.5" /> By hand</>}
          </span>
          {p.mode === 'paper' && <ToneBadge tone="warning">paper</ToneBadge>}
        </div>
        <div className="text-xs text-muted-foreground">
          {positionKind(p)} · {p.qty} qty · bought {num(p.entry_price ?? p.limit_price)}
          {open && p.ltp ? <> · now {num(p.ltp)}{p.live && <LiveDot />}</> : ''}{!open && p.exit_price ? ` · sold ${num(p.exit_price)}` : ''} · {dateTime(p.created_at)}
        </div>
        {p.note && <div className="text-xs text-muted-foreground">{p.note}{!open && p.charges ? ` · charges ≈ ${inr(p.charges)}` : ''}</div>}
      </div>
      {pnl != null && <span className={cn('text-lg font-semibold tabular-nums', tone(pnl))}>{inr(pnl)}</span>}
      {onExit && p.status === 'OPEN' && <Button variant="outline" onClick={() => onExit(p.id)}><LuLogOut /> Exit</Button>}
    </div>
  )
}

type Filter = 'open' | 'closed' | 'all'

export default function EmaPositionsPage() {
  const q = useOptionPositions()
  const [filter, setFilter] = useState<Filter>('open')
  const [order, setOrder] = useState<OptionOrderRequest | null>(null)
  // live Upstox option / share price for open positions: LTP and open P&L move with every tick
  const live = useLiveQuotes((q.data?.positions || []).filter(isActive).map((p) => ({ key: p.instrument_key })))
  const rows = (q.data?.positions || []).map((p) => {
    const lq = isActive(p) ? live({ key: p.instrument_key }) : undefined
    return lq ? { ...p, live: true, ltp: lq.ltp, unrealised_pnl: p.entry_price ? Math.round((lq.ltp - p.entry_price) * p.qty * 100) / 100 : p.unrealised_pnl } : p
  })
  const open = rows.filter(isActive)
  const today = new Date().toISOString().slice(0, 10)
  const closedToday = rows.filter((p) => p.status === 'CLOSED' && String(p.closed_at || '').startsWith(today))
  const shown = filter === 'open' ? open : filter === 'closed' ? rows.filter((p) => !isActive(p)) : rows

  if (q.error) return <UpstoxError error={q.error} />
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <Stat label="Open positions" value={String(open.length)} note={`${open.filter((p) => p.plan_id).length} from the autopilot`} />
        <Stat label="Open P&L" value={inr(open.reduce((a, p) => a + (p.unrealised_pnl || 0), 0))}
          valueClass={tone(open.reduce((a, p) => a + (p.unrealised_pnl || 0), 0))} note="at the live price" />
        <Stat label="Closed today" value={inr(closedToday.reduce((a, p) => a + (netPnl(p) || 0), 0))}
          valueClass={tone(closedToday.reduce((a, p) => a + (netPnl(p) || 0), 0))} note={`${closedToday.length} trades, after estimated charges`} />
        <Stat label="Money in positions" value={inr(open.reduce((a, p) => a + (p.invested || 0), 0))} />
      </div>

      <Section title="EMA positions" description="Shares and options from the 9/21 EMA system — bought by hand on Today, or by the Autopilot. Exiting always asks for confirmation.">
        <div className="space-y-3">
          <Tabs value={filter} onChange={setFilter} items={[
            { id: 'open', label: 'Open', count: open.length }, { id: 'closed', label: 'Closed' }, { id: 'all', label: 'All' }]} />
          {q.isLoading && <div className="flex justify-center p-6 text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>}
          {!q.isLoading && shown.length === 0 && <p className="py-6 text-center text-sm text-muted-foreground">Nothing here yet.</p>}
          {shown.map((p) => <PositionCard key={p.id} p={p} onExit={(id) => setOrder({ exitId: id })} />)}
        </div>
      </Section>
      {order && <OptionOrderDialog request={order} onClose={() => setOrder(null)} />}
    </div>
  )
}
