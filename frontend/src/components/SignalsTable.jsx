import { useState } from 'react'
import DataTable from './DataTable'
import Info, { Term } from './Info'
import OrderDialog from './OrderDialog'
import StockChart from '../charts/StockChart'
import { inr, num, pct } from '../format'

const fmtDate = (d) => new Date(`${d}T00:00:00`).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })

export default function SignalsTable({ result }) {
  const rows = result.signals
  const s = result.settings
  const [picked, setPicked] = useState(rows[0]?.symbol || null)
  const [order, setOrder] = useState(null)
  const sel = rows.find((r) => r.symbol === picked)
  const marketDate = result.market_date || rows[0]?.hit_date
  const today = new Date().toISOString().slice(0, 10)

  const columns = [
    {
      key: 'symbol', label: 'Stock', align: 'left',
      render: (r) => (
        <div>
          <strong>{r.symbol}</strong> {r.fresh_breakout && <span className="badge pos">NEW</span>}
          {r.hit_on === 'live' && <span className="badge warn">LIVE</span>}
          <div className="sub">{r.name}</div>
        </div>
      ),
    },
    {
      key: 'action', label: <Term term="gtt">Order</Term>, sortValue: () => 0,
      render: (r) => (
        <button
          className="small-btn"
          disabled={r.qty <= 0}
          onClick={(e) => {
            e.stopPropagation()
            setOrder({ action: 'BUY', symbol: r.symbol, qty: r.qty, price: r.price, stop_loss: r.stop_loss, target: r.target })
          }}
        >
          Buy + GTT
        </button>
      ),
    },
    { key: 'price', label: <Term term="cmp">Price</Term>, render: (r) => <span title={r.price_source}>{num(r.price)}{r.price_source === 'upstox_ltp' ? ' •' : ''}</span> },
    { key: 'day_high', label: 'Day high', render: (r) => num(r.day_high) },
    { key: 'prior_52w_high', label: <Term term="52w_high">Prev 52W high</Term>, render: (r) => num(r.prior_52w_high) },
    { key: 'pct_vs_52w_high', label: <Term term="vs_high">vs high</Term>, render: (r) => pct(r.pct_vs_52w_high) },
    { key: 'hits_last_5_days', label: <Term term="hits5">Highs (5d)</Term> },
    {
      key: 'qty', label: <Term term="qty">Qty</Term>,
      render: (r) => (r.qty > 0 ? <strong>{r.qty}</strong>
        : <span className="badge warn">price &gt; budget <Info term="price_gt_budget" /></span>),
    },
    { key: 'investment', label: <Term term="investment">Investment</Term>, render: (r) => inr(r.investment) },
    { key: 'initial_sl', label: <Term term="initial_sl">{`Initial SL (${s.stop_loss_pct}%)`}</Term>, render: (r) => num(r.initial_sl) },
    { key: 'tsl', label: <Term term="tsl">TSL</Term>, render: (r) => (r.tsl == null ? '' : num(r.tsl)) },
    { key: 'stop_loss', label: <Term term="stop_loss">StopLoss</Term>, render: (r) => <span className="neg">{num(r.stop_loss)}</span> },
    { key: 'target', label: <Term term="target">{`Target (+${s.target_pct}%)`}</Term>, render: (r) => <span className="pos">{num(r.target)}</span> },
    { key: 'max_loss', label: <Term term="max_loss">Max loss</Term>, render: (r) => <span className="neg">{inr(r.max_loss)}</span> },
    { key: 'potential_gain', label: <Term term="potential_gain">If target hit</Term>, render: (r) => <span className="pos">{inr(r.potential_gain)}</span> },
  ]

  return (
    <>
      <section className="panel">
        <h2>
          Stocks that hit a new 52-week high {marketDate ? `on ${fmtDate(marketDate)}` : ''}
          {marketDate && marketDate !== today && <span className="badge">last trading day</span>}
          <Info term="hit_date" />
        </h2>
        <p className="muted">
          {rows.length} NIFTY 100 stock{rows.length === 1 ? '' : 's'}. {s.timeframe === 'weekly'
            ? 'LearnApp system: buy on Friday around 3 PM, then keep a GTT with the StopLoss and Target and update the StopLoss every Friday. '
            : ''}
          {s.sizing_mode === 'fixed_amount'
            ? `Quantity = ${inr(s.capital_per_stock)} per stock ÷ price. `
            : `Quantity risks ${s.risk_per_trade_pct}% of ${inr(s.capital)} per trade. `}
          {result.live_prices ? '• = live Upstox price. ' : 'Prices are the last close. '}
          Not investment advice.
        </p>
        <DataTable columns={columns} rows={rows} empty="No NIFTY 100 stock hit a new 52-week high on the last trading day."
          onRowClick={(r) => setPicked(r.symbol)} isSelected={(r) => r.symbol === picked} />
        {rows.length > 0 && <p className="muted small">Click a row for its chart. “Buy + GTT” opens a confirmation — nothing is ordered until you confirm.</p>}
      </section>
      {sel && <StockChart symbol={sel.symbol} signal={sel} defaultTf="daily" />}
      {order && <OrderDialog order={order} onClose={() => setOrder(null)} />}
    </>
  )
}
