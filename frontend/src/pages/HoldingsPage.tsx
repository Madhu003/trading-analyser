import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { useBrokerHoldings, useBrokerOverview, useBrokerPositions, useBrokerTrades } from '../api/queries'
import BrokerBanner from '../components/BrokerBanner'
import DataTable from '../components/DataTable'
import { Term } from '../components/Info'
import OrderDialog, { type OrderRequest } from '../components/OrderDialog'
import Section from '../components/Section'
import Stat from '../components/Stat'
import Tabs from '../components/Tabs'
import { ToneBadge } from '../components/badges'
import { inr, num, pct, pnlInr, tone } from '../format'
import { useLiveQuotes } from '@/lib/live'
import LiveDot from '../components/LiveDot'
import TallyPage from './TallyPage'

function HoldingsView() {
  const qc = useQueryClient()
  const overview = useBrokerOverview()
  const holdings = useBrokerHoldings()
  const positions = useBrokerPositions()
  const trades = useBrokerTrades()
  const [tab, setTab] = useState('holdings')
  const [order, setOrder] = useState<OrderRequest | null>(null)

  // live Upstox prices (WebSocket push): price, value and P&L move with every tick
  const live = useLiveQuotes([...(holdings.data || []), ...(positions.data || [])].map((r) => ({ key: r.instrument_key, symbol: r.symbol })))
  const hs = (holdings.data || []).map((h) => {
    const q = live({ key: h.instrument_key, symbol: h.symbol })
    if (!q || h.last_price == null) return { ...h, live: false }
    const value = Math.round(q.ltp * h.qty * 100) / 100
    return { ...h, live: true, last_price: q.ltp, value,
      pnl: h.pnl != null ? Math.round((h.pnl + (q.ltp - h.last_price) * h.qty) * 100) / 100 : h.pnl,
      pnl_pct: h.avg_price ? (q.ltp / h.avg_price - 1) * 100 : h.pnl_pct,
      day_change_pct: q.cp ? (q.ltp / q.cp - 1) * 100 : h.day_change_pct }
  })
  const ps = (positions.data || []).map((p) => {
    const q = live({ key: p.instrument_key, symbol: p.symbol })
    if (!q || p.last_price == null || !p.qty) return { ...p, live: !!q, last_price: q?.ltp ?? p.last_price }
    return { ...p, live: true, last_price: q.ltp,
      unrealised: p.unrealised != null ? Math.round((p.unrealised + (q.ltp - p.last_price) * p.qty) * 100) / 100 : p.unrealised }
  })
  const invested = hs.reduce((a, h) => a + (h.invested || 0), 0)
  const value = hs.reduce((a, h) => a + (h.value || 0), 0)
  const refresh = () => qc.invalidateQueries({ queryKey: ['broker'] })
  const sell = (symbol: string, qty: number) => (
    <Button size="xs" variant="outline" className="border-destructive/50 text-destructive hover:bg-destructive/10"
      onClick={() => setOrder({ action: 'SELL', symbol, qty })}>Sell tool’s shares</Button>
  )

  return (
    <div className="space-y-4">
      <BrokerBanner query={overview} onRefresh={refresh} refreshing={holdings.isFetching} />
      {hs.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-3">
          <Stat label="Invested" value={inr(invested)} note={`${hs.length} holdings`} />
          <Stat label="Current value" value={inr(value)} />
          <Stat label="P&L" value={`${pnlInr(value - invested)}`} valueClass={tone(value - invested)} note={pct(invested ? (value / invested - 1) * 100 : 0)} />
        </div>
      )}
      <Tabs value={tab} onChange={setTab} items={[
        { id: 'holdings', label: 'Holdings', count: hs.length },
        { id: 'positions', label: 'Positions today', count: positions.data?.length },
        { id: 'trades', label: 'Trades today', count: trades.data?.length },
      ]} />

      {tab === 'holdings' && (
        <Section title="Upstox holdings" term="tool_vs_yours"
          description="Every share in your demat. “Tool” shares were bought from this app (with its stop-loss / target); “yours” were bought directly in Upstox and are never sold by the tool.">
          <DataTable rows={hs} empty={holdings.isLoading ? 'Loading…' : holdings.error ? holdings.error.message : 'No holdings.'} columns={[
            {
              key: 'symbol', label: 'Stock', align: 'left',
              render: (r) => (
                <div className="min-w-40">
                  <div className="flex items-center gap-1.5 font-medium">{r.symbol}
                    {r.nifty100 && <ToneBadge>NIFTY 100</ToneBadge>}</div>
                  <div className="text-xs text-muted-foreground">{r.name}</div>
                </div>
              ),
            },
            { key: 'qty', label: 'Qty', render: (r) => <>{r.qty}{r.t1_qty ? <span className="text-xs text-muted-foreground"> ({r.t1_qty} T1)</span> : ''}</> },
            {
              key: 'tool_qty', label: <Term term="tool_vs_yours">Tool / yours</Term>,
              render: (r) => (
                <span className="inline-flex gap-1">
                  {r.tool_qty > 0 && <ToneBadge tone="success">tool {r.tool_qty}</ToneBadge>}
                  {r.other_qty > 0 && <ToneBadge>yours {r.other_qty}</ToneBadge>}
                </span>
              ),
            },
            { key: 'avg_price', label: 'Avg price', render: (r) => num(r.avg_price) },
            { key: 'last_price', label: <Term term="cmp">LTP</Term>, render: (r) => <>{num(r.last_price)}{r.live && <LiveDot />}</> },
            { key: 'invested', label: 'Invested', render: (r) => inr(r.invested) },
            { key: 'value', label: 'Value', render: (r) => inr(r.value) },
            { key: 'pnl', label: 'P&L', render: (r) => <span className={tone(r.pnl)}>{pnlInr(r.pnl)}</span> },
            { key: 'pnl_pct', label: 'P&L %', render: (r) => <span className={tone(r.pnl_pct)}>{pct(r.pnl_pct)}</span> },
            { key: 'day_change_pct', label: 'Day', render: (r) => <span className={tone(r.day_change_pct)}>{pct(r.day_change_pct)}</span> },
            { key: 'stop_loss', label: <Term term="stop_loss">StopLoss</Term>, render: (r) => num(r.stop_loss) },
            { key: 'target', label: <Term term="target">Target</Term>, render: (r) => num(r.target) },
            { key: 'sell', label: <Term term="clear">Order</Term>, sortable: false,
              render: (r) => (r.tool_qty > 0 ? sell(r.symbol, r.tool_qty)
                : <span className="text-muted-foreground" title="Not bought by this tool — sell it in Upstox">—</span>) },
          ]} />
        </Section>
      )}
      {tab === 'positions' && (
        <Section title="Today’s positions" info="Shares bought or sold today. Delivery buys move to Holdings after settlement.">
          <DataTable rows={ps} empty={positions.isLoading ? 'Loading…' : 'No positions today.'} columns={[
            { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <span className="font-medium">{r.symbol}</span> },
            { key: 'product', label: 'Product' }, { key: 'qty', label: 'Net qty' }, { key: 'buy_qty', label: 'Bought' }, { key: 'sell_qty', label: 'Sold' },
            { key: 'avg_price', label: 'Avg price', render: (r) => num(r.avg_price) },
            { key: 'last_price', label: 'LTP', render: (r) => <>{num(r.last_price)}{r.live && <LiveDot />}</> },
            { key: 'realised', label: 'Realised', render: (r) => <span className={tone(r.realised)}>{pnlInr(r.realised)}</span> },
            { key: 'unrealised', label: 'Unrealised', render: (r) => <span className={tone(r.unrealised)}>{pnlInr(r.unrealised)}</span> },
          ]} />
        </Section>
      )}
      {tab === 'trades' && (
        <Section title="Today’s trades" info="Actual fills at the exchange today (one order can fill in several trades).">
          <DataTable rows={trades.data || []} empty={trades.isLoading ? 'Loading…' : 'No trades today.'} columns={[
            { key: 'time', label: 'Time', align: 'left' },
            { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <span className="font-medium">{r.symbol}</span> },
            { key: 'side', label: 'Side', render: (r) => <span className={r.side === 'BUY' ? 'text-success' : 'text-destructive'}>{r.side}</span> },
            { key: 'qty', label: 'Qty' }, { key: 'price', label: 'Price', render: (r) => num(r.price) },
            { key: 'order_id', label: 'Order ID', align: 'left', render: (r) => <code className="text-xs">{r.order_id}</code> },
          ]} />
        </Section>
      )}
      {order && <OrderDialog order={order} onClose={() => setOrder(null)} />}
    </div>
  )
}

/** Holdings & positions, plus the "does Upstox match the app?" check. */
export default function HoldingsPage({ params }: { params?: Record<string, string> }) {
  const [view, setView] = useState<'holdings' | 'check'>(params?.tab === 'check' ? 'check' : 'holdings')
  return (
    <div className="space-y-4">
      <Tabs value={view} onChange={setView} items={[{ id: 'holdings', label: 'Holdings & positions' }, { id: 'check', label: 'Upstox check' }]} />
      {view === 'holdings' ? <HoldingsView /> : <TallyPage />}
    </div>
  )
}
