import { useState, type ReactNode } from 'react'
import type { BreakoutSettings, RunResult, Signal } from '@/types/api'
import type { OrderRequest } from './OrderDialog'
import { LuClipboardList, LuShoppingCart } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import Section from './Section'
import Info from './Info'
import LiveDot from './LiveDot'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/responsive-dialog'
import { cn } from '@/lib/utils'
import OrderDialog from './OrderDialog'
import UpstoxOrderPreview from './UpstoxOrderPreview'
import { ToneBadge } from './badges'
import StockChart from '../charts/StockChart'
import { inr, istToday, num, pct } from '../format'

/** One share costs more than the per-stock budget: still buyable by hand, at 1 share, with a warning. */
const overBudget = (r: Signal) => r.qty <= 0
const buyQty = (r: Signal) => (overBudget(r) ? 1 : r.qty)

/** Money figures at the quantity a manual buy would use (1 share when over budget). */
const money = (r: Signal) => {
  const q = buyQty(r)
  return overBudget(r)
    ? { qty: q, invest: q * r.price, loss: q * (r.stop_loss - r.price), gain: q * (r.target - r.price) }
    : { qty: q, invest: r.investment, loss: r.max_loss, gain: r.potential_gain }
}

function Badges({ r }: { r: Signal }) {
  return (
    <>
      {r.fresh_breakout && <ToneBadge tone="success">NEW</ToneBadge>}
      {r.hit_on === 'live' && <ToneBadge tone="warning">LIVE</ToneBadge>}
      {r.filters_ok === false && <span title={r.filter_note || ''}><ToneBadge>filtered<Info term="filtered" /></ToneBadge></span>}
      {overBudget(r) && <ToneBadge tone="warning">over budget</ToneBadge>}
    </>
  )
}

/** One 52-week-high stock as a watchlist row (Kite / Upstox style): symbol and price, then size, stop and target. Tap for the rest. */
function SignalRow({ r, selected, onOpen }: { r: Signal; selected: boolean; onOpen: () => void }) {
  const m = money(r)
  return (
    <li>
      <button type="button" onClick={onOpen}
        className={cn('flex w-full min-w-0 flex-col gap-1 px-3 py-3 text-left transition-colors active:bg-muted/60 hover:bg-muted/40 focus-visible:bg-muted/40 focus-visible:outline-none',
          selected && 'bg-muted/30')}>
        <div className="flex min-w-0 items-center justify-between gap-3">
          <div className="flex min-w-0 flex-wrap items-center gap-1.5 text-[15px] font-semibold">{r.symbol}<Badges r={r} /></div>
          <div className="flex shrink-0 items-center gap-1 text-[15px] font-semibold tabular-nums">{r.price_source === 'upstox_ltp' && <LiveDot />}{num(r.price)}</div>
        </div>
        <div className="flex min-w-0 items-center justify-between gap-3 text-xs">
          <span className="min-w-0 truncate text-muted-foreground">{r.name}</span>
          <span className={cn('shrink-0 tabular-nums', r.pct_vs_52w_high >= 0 ? 'text-success' : 'text-destructive')}>{pct(r.pct_vs_52w_high)} vs 52W high</span>
        </div>
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-0.5 text-xs tabular-nums text-muted-foreground">
          <span>Qty <b className={cn('font-medium text-foreground', overBudget(r) && 'text-warning')}>{m.qty}</b></span>
          <span>{inr(m.invest)}</span>
          <span>SL <b className="font-medium text-destructive">{num(r.stop_loss)}</b></span>
          <span>TGT <b className="font-medium text-success">{num(r.target)}</b></span>
        </div>
      </button>
    </li>
  )
}

/** Every field of one signal, in a dialog (a bottom sheet on phones). */
function SignalDetails({ r, settings: s, buttons, onClose }: { r: Signal; settings: BreakoutSettings; buttons: ReactNode; onClose: () => void }) {
  const m = money(r)
  const rows: [string, ReactNode][] = [
    ['Day high', num(r.day_high)],
    ['Previous 52-week high', num(r.prior_52w_high)],
    ['New highs in last 5 days', r.hits_last_5_days],
    ['Hit on', `${r.hit_date}${r.hit_on === 'live' ? ' (live, during today)' : ''}`],
    ['Industry', r.industry],
    ['Volume vs average', r.volume_ratio != null ? `${num(r.volume_ratio)}x` : null],
    ['Quantity', overBudget(r) ? <ToneBadge tone="warning">1 share (system qty 0: price &gt; {inr(s.capital_per_stock)})</ToneBadge> : `${r.qty}${r.size_capped ? ' (capped)' : ''}`],
    ['Investment', inr(m.invest)],
    [`Initial SL (${s.stop_loss_pct}%)`, num(r.initial_sl)],
    ['Trailing SL', r.tsl == null ? '—' : num(r.tsl)],
    ['Stop-loss', <span className="text-destructive">{num(r.stop_loss)}</span>],
    [`Target (+${s.target_pct}%)`, <span className="text-success">{num(r.target)}</span>],
    ['Max loss', <span className="text-destructive">{inr(m.loss)}</span>],
    ['If target hit', <span className="text-success">{inr(m.gain)}</span>],
    ['Entry filters', r.filters_ok === false ? (r.filter_note || 'failed') : null],
  ]
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle className="flex flex-wrap items-center gap-2">{r.symbol}<Badges r={r} /></DialogTitle>
          <DialogDescription>{r.name}</DialogDescription>
        </DialogHeader>
        <div className="flex items-end justify-between gap-3 rounded-lg bg-muted/50 px-3 py-2">
          <div><div className="text-xs text-muted-foreground">Price</div><div className="flex items-center gap-1 text-xl font-semibold tabular-nums">{r.price_source === 'upstox_ltp' && <LiveDot />}{num(r.price)}</div></div>
          <div className={cn('text-sm tabular-nums', r.pct_vs_52w_high >= 0 ? 'text-success' : 'text-destructive')}>{pct(r.pct_vs_52w_high)} vs 52W high</div>
        </div>
        {overBudget(r) && <p className="rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-xs text-warning">
          One share costs more than your {inr(s.capital_per_stock)} per stock, so the system won’t buy it. You can still buy it here: 1 share by default, and you can change the quantity in the order.</p>}
        <dl className="max-h-[45svh] divide-y overflow-y-auto text-sm">
          {rows.filter(([, v]) => v != null && v !== '').map(([k, v]) => (
            <div key={k} className="flex items-start justify-between gap-4 py-1.5">
              <dt className="shrink-0 text-muted-foreground">{k}</dt>
              <dd className="min-w-0 break-words text-right tabular-nums">{v}</dd>
            </div>
          ))}
        </dl>
        {buttons}
      </DialogContent>
    </Dialog>
  )
}

const fmtDate = (d: string) => new Date(`${d}T00:00:00+05:30`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone: 'Asia/Kolkata' })

/** `canBuy` adds the by-hand buy buttons (only the Manual trade page sets it; the system pages just show the scan). */
export default function SignalsTable({ result, canBuy = false }: { result: RunResult; canBuy?: boolean }) {
  const rows = result.signals
  const s = result.settings
  const [picked, setPicked] = useState<string | null>(rows[0]?.symbol || null)
  const [order, setOrder] = useState<OrderRequest | null>(null)
  const [preview, setPreview] = useState<Signal | null>(null)
  const [detail, setDetail] = useState<Signal | null>(null)
  const sel = rows.find((r) => r.symbol === picked)
  const marketDate = result.market_date || rows[0]?.hit_date
  const today = istToday()
  const market = result.backtest?.summary?.market
  const marketBlocks = market && market.filter !== 'off' && market.buys_allowed === false

  const openOrder = (r: Signal) => setOrder({ action: 'BUY', symbol: r.symbol, qty: buyQty(r), price: r.price, stop_loss: r.stop_loss, target: r.target })
  const openPreview = (r: Signal) => setPreview(overBudget(r) ? { ...r, qty: 1 } : r)
  const buttons = (r: Signal, after?: () => void) => canBuy && (
    <div className="grid grid-cols-2 gap-2">
      <Button size="lg" variant="outline" title="What to enter in Upstox (copy each value)"
        onClick={(e) => { e.stopPropagation(); after?.(); openPreview(r) }}>
        <LuClipboardList /> Buy preview
      </Button>
      <Button size="lg" className="bg-primary font-semibold" onClick={(e) => { e.stopPropagation(); after?.(); openOrder(r) }}>
        <LuShoppingCart /> Buy + GTT
      </Button>
    </div>
  )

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
          {result.live_prices ? '• = live Upstox price. ' : ''}Tap a stock for every detail, its chart and the buy buttons.{canBuy && ' “Buy preview” shows what to enter in Upstox by hand; “Buy + GTT” places the order after you confirm.'}
        </>}
      >
        {!rows.length ? <p className="text-sm text-muted-foreground">No NIFTY 100 stock hit a new 52-week high on the last trading day.</p> : (
          <ul className="mx-[calc(var(--card-spacing)*-1)] divide-y border-y sm:mx-0 sm:overflow-hidden sm:rounded-xl sm:border">
            {rows.map((r) => (
              <SignalRow key={r.symbol} r={r} selected={r.symbol === picked} onOpen={() => { setPicked(r.symbol); setDetail(r) }} />
            ))}
          </ul>
        )}
      </Section>
      {sel && <StockChart symbol={sel.symbol} signal={sel} defaultTf="daily" />}
      {detail && <SignalDetails r={detail} settings={s} buttons={buttons(detail, () => setDetail(null))} onClose={() => setDetail(null)} />}
      {order && <OrderDialog order={order} onClose={() => setOrder(null)} />}
      {preview && <UpstoxOrderPreview row={preview} settings={s} onClose={() => setPreview(null)} />}
    </div>
  )
}
