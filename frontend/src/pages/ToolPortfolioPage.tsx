import { useState } from 'react'
import { useLiveQuotes } from '@/lib/live'
import LiveBadge from '../components/LiveBadge'
import { TradeSections, type TradeRow } from '../components/TradeList'
import { useQueryClient } from '@tanstack/react-query'
import { LuRefreshCw } from 'react-icons/lu'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { useToolPositions } from '../api/queries'
import OrderDialog from '../components/OrderDialog'
import { UpstoxError } from '../components/UpstoxConnect'
import Stat from '../components/Stat'
import { dateTime, inr, pnlInr, price, tone } from '../format'

import type { ToolPosition } from '@/types/api'
import type { OrderRequest } from '../components/OrderDialog'


export default function ToolPortfolioPage() {
  const qc = useQueryClient()
  const q = useToolPositions()
  const [order, setOrder] = useState<OrderRequest | null>(null)
  const paper = q.data?.mode === 'paper'
  const raw = q.data?.positions || []
  // live Upstox price for shares still held: LTP and open P&L move with every tick
  const live = useLiveQuotes(raw.filter((p) => ['OPEN', 'EXITING'].includes(p.status)).map((p) => ({ key: p.instrument_key, symbol: p.symbol })))
  const rows = raw.map((p) => {
    const lq = ['OPEN', 'EXITING'].includes(p.status) ? live({ key: p.instrument_key, symbol: p.symbol }) : undefined
    const entry = p.fill_price ?? p.plan_price
    return lq ? { ...p, live: true, ltp: lq.ltp, unrealized_pnl: entry ? Math.round((lq.ltp - entry) * p.qty * 100) / 100 : p.unrealized_pnl } : p
  })
  const active = rows.filter((p) => ['PENDING', 'OPEN', 'EXITING'].includes(p.status))
  const closed = rows.filter((p) => ['CLOSED', 'CANCELLED'].includes(p.status))
  const holding = rows.filter((p) => ['OPEN', 'EXITING'].includes(p.status))
  const invested = holding.reduce((a, p) => a + (p.invested || 0), 0)
  const unreal = holding.reduce((a, p) => a + (p.unrealized_pnl || 0), 0)
  const realised = closed.reduce((a, p) => a + (p.pnl || 0), 0)
  const toRow = (r: ToolPosition): TradeRow => {
    const isOpen = ['PENDING', 'OPEN', 'EXITING'].includes(r.status)
    return {
      id: r.id, symbol: r.symbol, name: r.name, side: 'LONG', quantity: r.qty, entry: r.fill_price ?? r.plan_price,
      now: isOpen ? r.ltp : undefined, live: isOpen && !!r.live, pnl: r.pnl ?? r.unrealized_pnl,
      source: r.auto ? 'auto' : 'manual',
      stop: isOpen ? r.stop_loss : undefined, target: isOpen ? r.target : undefined, kind: 'Shares',
      tags: [r.status.toLowerCase().replace('open', 'holding').replace('pending', 'buy pending').replace('exiting', 'selling'), ...(paper ? ['paper'] : [])],
      note: isOpen ? undefined : [r.exit_reason, r.closed_at ? dateTime(r.closed_at) : '', r.note].filter(Boolean).join(' · '),
      opened: r.opened_at || r.created_at, closedAt: r.closed_at,
      details: [
        ['Status', r.status.toLowerCase()], ['Mode', paper ? 'Paper (virtual money)' : 'Real money'],
        ['Planned price', r.plan_price != null ? price(r.plan_price) : null], ['Bought at', r.fill_price != null ? price(r.fill_price) : null],
        ['Money in', r.invested ? inr(r.invested) : null], ['GTT id', r.gtt_id], ['Exit reason', r.exit_reason],
        ['Your own shares (same stock)', r.outside_qty ? `${r.outside_qty} — never sold by the tool` : null],
        ['Placed', r.created_at ? dateTime(r.created_at) : null],
      ],
      search: `${r.exit_reason || ''} ${r.gtt_id || ''}`,
      action: r.status === 'OPEN' ? <Button size="sm" variant="outline" className="border-destructive/50 text-destructive hover:bg-destructive/10"
        onClick={() => setOrder({ action: 'SELL', symbol: r.symbol, qty: r.qty })}>Sell &amp; clear GTT</Button> : undefined,
    }
  }

  return (
    <div className="space-y-4">
      <UpstoxError error={q.error} />
      {paper && (
        <Alert><AlertDescription>
          <b>Paper trading</b> — these positions use virtual money and were never sent to Upstox. Stop-loss and target are
          checked against the live price each time this page refreshes. Switch back to real orders in Settings → Trading mode.
        </AlertDescription></Alert>
      )}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Open tool positions" term="tool_position" value={holding.length} note={`${active.length - holding.length} waiting for the buy to fill`} />
        <Stat label="Invested by the tool" value={inr(invested)} />
        <Stat label="Unrealised P&L" value={pnlInr(unreal)} valueClass={tone(unreal)} note="open positions at live price" />
        <Stat label="Realised P&L" value={pnlInr(realised)} valueClass={tone(realised)} note={`${closed.filter((p) => p.status === 'CLOSED').length} closed trades`} />
      </div>
      {rows.some((p) => p.status === 'OPEN' && /NO stop-loss/.test(p.note || '')) && (
        <Alert variant="destructive"><AlertDescription>A tool position has no stop-loss (its sell was rejected after the GTT was cancelled). Place a new GTT in Upstox.</AlertDescription></Alert>
      )}
      <TradeSections open={active.map(toRow)} closed={closed.map(toRow)}
        openText="Only positions opened from this app, with live price and P&L. Shares of the same stock you bought directly in Upstox are tracked separately and never sold by the tool. Synced with Upstox every 30 s."
        closedText="Target hits, stop-loss hits and sells from the tool, newest first." empty="No open positions from this tool yet — use “Buy + GTT” on Buy candidates."
        actions={<>{holding.length > 0 && <LiveBadge>LIVE PRICES</LiveBadge>}
          <Button variant="outline" size="sm" onClick={() => qc.invalidateQueries({ queryKey: ['tool'] })} disabled={q.isFetching}>
            <LuRefreshCw className={q.isFetching ? 'animate-spin' : ''} /> Sync</Button></>} />
      {order && <OrderDialog order={order} onClose={() => setOrder(null)} />}
    </div>
  )
}
