import { useState } from 'react'
import DataTable from './DataTable'
import StockChart from '../charts/StockChart'
import { inr, num, pct } from '../format'

export default function SignalsTable({ result }) {
  const rows = result.signals
  const s = result.settings
  const [picked, setPicked] = useState(rows[0]?.symbol || null)
  const sel = rows.find((r) => r.symbol === picked)
  const columns = [
    {
      key: 'symbol', label: 'Stock', align: 'left',
      render: (r) => (
        <div>
          <strong>{r.symbol}</strong> {r.fresh_breakout && <span className="badge pos">NEW</span>}
          <div className="sub">{r.name}</div>
        </div>
      ),
    },
    { key: 'price', label: 'Price', render: (r) => <span title={r.price_source}>{num(r.price)}{r.price_source === 'upstox_ltp' ? ' •' : ''}</span> },
    { key: 'prior_52w_high', label: '52W high', render: (r) => num(r.prior_52w_high) },
    { key: 'pct_vs_52w_high', label: 'vs high', render: (r) => pct(r.pct_vs_52w_high) },
    {
      key: 'qty', label: 'Buy qty',
      render: (r) => r.qty > 0 ? <strong>{r.qty}</strong>
        : <span className="badge warn" title={`Price is above the ₹${s.capital_per_stock} per-stock budget`}>price &gt; budget</span>,
    },
    { key: 'investment', label: 'Investment', render: (r) => inr(r.investment) },
    { key: 'initial_sl', label: `Initial SL (${s.stop_loss_pct}%)`, render: (r) => num(r.initial_sl) },
    { key: 'tsl', label: `TSL (${s.trail_bars}-bar low)`, render: (r) => (r.tsl == null ? '' : num(r.tsl)) },
    { key: 'stop_loss', label: 'StopLoss', render: (r) => <span className="neg">{num(r.stop_loss)}</span> },
    { key: 'target', label: `Target (+${s.target_pct}%)`, render: (r) => <span className="pos">{num(r.target)}</span> },
    { key: 'max_loss', label: 'Max loss', render: (r) => <span className="neg">{inr(r.max_loss)}</span> },
    { key: 'potential_gain', label: 'If target hit', render: (r) => <span className="pos">{inr(r.potential_gain)}</span> },
  ]
  return (
    <>
    <section className="panel">
      <h2>Buy candidates — NIFTY 100 stocks making a new 52-week high this {s.timeframe === 'weekly' ? 'week' : 'day'}</h2>
      <p className="muted">
        {rows.length} stock{rows.length === 1 ? '' : 's'}.{' '}
        {s.timeframe === 'weekly' && 'Weekly system: buy on Friday around 3 PM, then place a GTT OCO order with the StopLoss and Target; update the StopLoss every Friday. '}
        {s.sizing_mode === 'fixed_amount'
          ? `Quantity = ${inr(s.capital_per_stock)} per stock ÷ price.`
          : `Quantity risks ${s.risk_per_trade_pct}% of ${inr(s.capital)} per trade (capped at ${s.max_position_pct}% of capital).`}
        {result.live_prices ? ' • = live Upstox price.' : ' Prices are the last close.'} Not investment advice.
      </p>
      <DataTable columns={columns} rows={rows} empty="No NIFTY 100 stock is at its 52-week high right now."
        onRowClick={(r) => setPicked(r.symbol)} isSelected={(r) => r.symbol === picked} />
      {rows.length > 0 && <p className="muted small">Click a stock to see its chart with the suggested entry, stop-loss and target.</p>}
    </section>
    {sel && <StockChart symbol={sel.symbol} signal={sel} defaultTf={s.timeframe} />}
    </>
  )
}
