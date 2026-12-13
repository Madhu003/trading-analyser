import { useState } from 'react'
import { useLiveQuotes } from '@/lib/live'
import LiveDot from '../components/LiveDot'
import { useQueryClient } from '@tanstack/react-query'
import { LuRefreshCw } from 'react-icons/lu'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { useToolPositions } from '../api/queries'
import DataTable from '../components/DataTable'
import { Term } from '../components/Info'
import OrderDialog from '../components/OrderDialog'
import { UpstoxError } from '../components/UpstoxConnect'
import Section from '../components/Section'
import Stat from '../components/Stat'
import Tabs from '../components/Tabs'
import { ToneBadge } from '../components/badges'
import { dateTime, inr, num, pct, pnlInr, tone } from '../format'

import type { ToolPosition } from '@/types/api'
import type { Tone } from '../components/badges'
import type { Column } from '../components/DataTable'
import type { OrderRequest } from '../components/OrderDialog'

const STATUS_TONE: Record<string, Tone> = { PENDING: 'warning', OPEN: 'success', EXITING: 'warning', CLOSED: 'muted', CANCELLED: 'muted' }
const REASON_TONE: Record<string, Tone> = { 'TGT Hit': 'success', 'SL Hit': 'danger', 'Sold from tool': 'muted', 'Closed outside tool': 'warning' }

export default function ToolPortfolioPage() {
  const qc = useQueryClient()
  const q = useToolPositions()
  const [tab, setTab] = useState<'active' | 'closed' | 'all'>('active')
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
  const shown = tab === 'active' ? active : tab === 'closed' ? closed : rows

  const columns: Column<ToolPosition>[] = [
    { key: 'id', label: '#' },
    { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <div className="min-w-32"><div className="font-medium">{r.symbol}</div><div className="text-xs text-muted-foreground">{r.name}</div></div> },
    { key: 'status', label: <Term term="tool_status">Status</Term>, render: (r) => <ToneBadge tone={STATUS_TONE[r.status]}>{r.status}</ToneBadge> },
    { key: 'qty', label: 'Qty' },
    { key: 'fill_price', label: 'Buy price', render: (r) => num(r.fill_price ?? r.plan_price) },
    { key: 'ltp', label: <Term term="cmp">LTP</Term>, render: (r) => <>{num(r.ltp)}{r.live && <LiveDot />}</> },
    { key: 'stop_loss', label: <Term term="stop_loss">StopLoss</Term>, render: (r) => <span className="text-destructive">{num(r.stop_loss)}</span> },
    { key: 'target', label: <Term term="target">Target</Term>, render: (r) => <span className="text-success">{num(r.target)}</span> },
    { key: 'invested', label: 'Invested', render: (r) => inr(r.invested) },
    { key: 'pnl', label: 'P&L', sortValue: (r) => r.pnl ?? r.unrealized_pnl,
      render: (r) => { const v = r.pnl ?? r.unrealized_pnl; return <span className={tone(v)}>{pnlInr(v)}{r.pnl == null && v != null ? ' (open)' : ''}</span> } },
    { key: 'ret', label: '%', sortValue: (r) => (r.invested ? (r.pnl ?? r.unrealized_pnl ?? 0) / r.invested : null),
      render: (r) => { const v = r.pnl ?? r.unrealized_pnl; return <span className={tone(v)}>{r.invested && v != null ? pct((v / r.invested) * 100) : '—'}</span> } },
    { key: 'outside_qty', label: <Term term="tool_vs_yours">Yours (same stock)</Term>, render: (r) => r.outside_qty || '—' },
    { key: 'exit_reason', label: 'Exit', render: (r) => (r.exit_reason ? <ToneBadge tone={REASON_TONE[r.exit_reason] || 'muted'}>{r.exit_reason}</ToneBadge> : '—') },
    { key: 'created_at', label: 'Opened', align: 'left', render: (r) => dateTime(r.opened_at || r.created_at) },
    { key: 'closed_at', label: 'Closed', align: 'left', render: (r) => dateTime(r.closed_at) || '—' },
    { key: 'note', label: 'Note', align: 'left', sortable: false, render: (r) => <span className="text-xs text-muted-foreground">{r.note}</span> },
    { key: 'gtt_id', label: <Term term="gtt">GTT</Term>, align: 'left', render: (r) => <code className="text-xs">{r.gtt_id || '—'}</code> },
    {
      key: 'sell', label: <Term term="clear">Order</Term>, sortable: false,
      render: (r) => (r.status === 'OPEN'
        ? <Button size="xs" variant="outline" className="border-destructive/50 text-destructive hover:bg-destructive/10"
            onClick={() => setOrder({ action: 'SELL', symbol: r.symbol, qty: r.qty })}>Sell & clear GTT</Button>
        : '—'),
    },
  ]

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
      <Section title="Tool portfolio" term="tool_position"
        description="Only positions opened from this app. Shares of the same stock you bought directly in Upstox are tracked separately and never sold by the tool. Synced with Upstox every 30 s."
        actions={<Button variant="outline" size="sm" onClick={() => qc.invalidateQueries({ queryKey: ['tool'] })} disabled={q.isFetching}>
          <LuRefreshCw className={q.isFetching ? 'animate-spin' : ''} /> Sync</Button>}>
        <Tabs className="mb-3" value={tab} onChange={setTab} items={[
          { id: 'active', label: 'Active', count: active.length },
          { id: 'closed', label: 'Closed', count: closed.length },
          { id: 'all', label: 'All', count: rows.length },
        ]} />
        <DataTable columns={columns} rows={shown} initialSort={{ key: 'id', dir: 'desc' }}
          empty={q.isLoading ? 'Loading…' : q.error ? q.error.message : tab === 'active' ? 'No open positions from this tool yet — use “Buy + GTT” on Buy candidates.' : 'Nothing here yet.'} />
      </Section>
      {order && <OrderDialog order={order} onClose={() => setOrder(null)} />}
    </div>
  )
}
