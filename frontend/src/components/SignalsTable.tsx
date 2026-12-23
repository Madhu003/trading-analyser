import { useState } from 'react'
import type { RunResult, Signal } from '@/types/api'
import type { OrderRequest } from './OrderDialog'
import type { Column } from './DataTable'
import { LuClipboardList, LuShoppingCart } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import Section from './Section'
import DataTable from './DataTable'
import Info, { Term } from './Info'
import OrderDialog from './OrderDialog'
import UpstoxOrderPreview from './UpstoxOrderPreview'
import { ToneBadge } from './badges'
import StockChart from '../charts/StockChart'
import { inr, istToday, num, pct } from '../format'

/** One share costs more than the per-stock budget: still buyable by hand, at 1 share, with a warning. */
const overBudget = (r: Signal) => r.qty <= 0
const buyQty = (r: Signal) => (overBudget(r) ? 1 : r.qty)

const fmtDate = (d: string) => new Date(`${d}T00:00:00+05:30`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' })

/** `canBuy` adds the by-hand buy buttons (only the Manual trade page sets it; the system pages just show the scan). */
export default function SignalsTable({ result, canBuy = false }: { result: RunResult; canBuy?: boolean }) {
  const rows = result.signals
  const s = result.settings
  const [picked, setPicked] = useState<string | null>(rows[0]?.symbol || null)
  const [order, setOrder] = useState<OrderRequest | null>(null)
  const [preview, setPreview] = useState<Signal | null>(null)
  const sel = rows.find((r) => r.symbol === picked)
  const marketDate = result.market_date || rows[0]?.hit_date
  const today = istToday()
  const market = result.backtest?.summary?.market
  const marketBlocks = market && market.filter !== 'off' && market.buys_allowed === false

  const columns: Column<Signal>[] = ([
    {
      key: 'symbol', label: 'Stock', align: 'left',
      render: (r) => (
        <div className="min-w-36">
          <div className="flex items-center gap-1.5 font-medium">{r.symbol}
            {r.fresh_breakout && <ToneBadge tone="success">NEW</ToneBadge>}
            {r.hit_on === 'live' && <ToneBadge tone="warning">LIVE</ToneBadge>}
            {r.filters_ok === false && <span title={r.filter_note || ''}><ToneBadge>filtered<Info term="filtered" /></ToneBadge></span>}
          </div>
          {r.filters_ok === false && r.filter_note && <div className="text-xs text-muted-foreground">{r.filter_note}</div>}
          <div className="text-xs text-muted-foreground">{r.name}</div>
        </div>
      ),
    },
    {
      key: 'action', label: <Term term="gtt">Order</Term>, sortable: false, align: 'left',
      render: (r) => (
        <div className="flex flex-wrap items-center gap-1.5">
          {overBudget(r) && <ToneBadge tone="warning">over budget · 1 share</ToneBadge>}
          <Button size="xs" variant="outline" title="What to enter in Upstox (copy each value)"
            onClick={(e) => { e.stopPropagation(); setPreview(overBudget(r) ? { ...r, qty: 1 } : r) }}>
            <LuClipboardList /> Buy preview
          </Button>
          <Button size="xs"
            onClick={(e) => { e.stopPropagation(); setOrder({ action: 'BUY', symbol: r.symbol, qty: buyQty(r), price: r.price, stop_loss: r.stop_loss, target: r.target }) }}>
            <LuShoppingCart /> Buy + GTT
          </Button>
        </div>
      ),
    },
    { key: 'price', label: <Term term="cmp">Price</Term>, render: (r) => <span title={r.price_source}>{num(r.price)}{r.price_source === 'upstox_ltp' ? ' •' : ''}</span> },
    { key: 'day_high', label: 'Day high', render: (r) => num(r.day_high) },
    { key: 'prior_52w_high', label: <Term term="52w_high">Prev 52W high</Term>, render: (r) => num(r.prior_52w_high) },
    { key: 'pct_vs_52w_high', label: <Term term="vs_high">vs high</Term>, render: (r) => pct(r.pct_vs_52w_high) },
    { key: 'hits_last_5_days', label: <Term term="hits5">Highs 5d</Term> },
    {
      key: 'qty', label: <Term term="qty">Qty</Term>,
      render: (r) => (r.qty > 0 ? <span className="font-semibold">{r.qty}</span>
        : <ToneBadge tone="warning">price &gt; budget ({inr(r.price)})<Info term="price_gt_budget" /></ToneBadge>),
    },
    { key: 'investment', label: <Term term="investment">Investment</Term>, render: (r) => inr(r.investment) },
    { key: 'initial_sl', label: <Term term="initial_sl">{`Initial SL ${s.stop_loss_pct}%`}</Term>, render: (r) => num(r.initial_sl) },
    { key: 'tsl', label: <Term term="tsl">TSL</Term>, render: (r) => (r.tsl == null ? '—' : num(r.tsl)) },
    { key: 'stop_loss', label: <Term term="stop_loss">StopLoss</Term>, render: (r) => <span className="text-destructive">{num(r.stop_loss)}</span> },
    { key: 'target', label: <Term term="target">{`Target +${s.target_pct}%`}</Term>, render: (r) => <span className="text-success">{num(r.target)}</span> },
    { key: 'max_loss', label: <Term term="max_loss">Max loss</Term>, render: (r) => <span className="text-destructive">{inr(r.max_loss)}</span> },
    { key: 'potential_gain', label: <Term term="potential_gain">If target hit</Term>, render: (r) => <span className="text-success">{inr(r.potential_gain)}</span> },
  ] as Column<Signal>[]).filter((c) => canBuy || c.key !== 'action')

  return (
    <div className="space-y-4">
      {market && market.filter !== 'off' && (
        <Alert variant={marketBlocks ? 'destructive' : 'default'}>
          <AlertTitle>{marketBlocks ? 'Market filter: no new buys' : 'Market filter: buys allowed'}</AlertTitle>
          <AlertDescription>
            {market.index} closed at {num(market.close ?? 0)} on {market.date}, {marketBlocks ? 'below' : 'above'} its {market.ema_days}-day EMA
            {market.ema != null && <> ({num(market.ema)})</>}. {marketBlocks ? 'The system waits until it is back above.' : ''}
            {market.note && <> {market.note}.</>}
          </AlertDescription>
        </Alert>
      )}
      <Section
        title={<span className="flex flex-wrap items-center gap-2">New 52-week highs {marketDate && <>on {fmtDate(marketDate)}</>}
          {marketDate && marketDate !== today && <ToneBadge>last trading day</ToneBadge>}</span>}
        term="hit_date"
        description={<>
          {rows.length} NIFTY 100 stock{rows.length === 1 ? '' : 's'}.{' '}
          {s.sizing_mode === 'fixed_amount' ? `Quantity = ${inr(s.capital_per_stock)} ÷ price. ` : `Quantity risks ${s.risk_per_trade_pct}% of capital. `}
          {result.live_prices ? '• = live Upstox price. ' : ''}Click a row for its chart.{canBuy && ' “Buy preview” shows exactly what to enter in Upstox by hand; “Buy + GTT” places a real Upstox order after you confirm.'}
        </>}
      >
        <DataTable columns={columns} rows={rows} empty="No NIFTY 100 stock hit a new 52-week high on the last trading day."
          onRowClick={(r) => setPicked(r.symbol)} isSelected={(r) => r.symbol === picked} />
      </Section>
      {sel && <StockChart symbol={sel.symbol} signal={sel} defaultTf="daily" />}
      {order && <OrderDialog order={order} onClose={() => setOrder(null)} />}
      {preview && <UpstoxOrderPreview row={preview} settings={s} onClose={() => setPreview(null)} />}
    </div>
  )
}
