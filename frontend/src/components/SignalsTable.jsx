import DataTable from './DataTable'
import { inr, num, pct } from '../format'

export default function SignalsTable({ result }) {
  const rows = result.signals
  const s = result.settings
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
    { key: 'days_in_zone', label: 'Days at high' },
    { key: 'qty', label: 'Buy qty', render: (r) => <strong>{r.qty}</strong> },
    { key: 'investment', label: 'Investment', render: (r) => inr(r.investment) },
    { key: 'stop_loss', label: `Stop (−${s.stop_loss_pct}%)`, render: (r) => <span className="neg">{num(r.stop_loss)}</span> },
    { key: 'target', label: `Target (+${s.target_pct}%)`, render: (r) => <span className="pos">{num(r.target)}</span> },
    { key: 'max_loss', label: 'Max loss', render: (r) => <span className="neg">{inr(r.max_loss)}</span> },
    { key: 'potential_gain', label: 'If target hit', render: (r) => <span className="pos">{inr(r.potential_gain)}</span> },
  ]
  return (
    <section className="panel">
      <h2>Buy candidates — NIFTY 100 stocks at their 52-week high</h2>
      <p className="muted">
        {rows.length} stock{rows.length === 1 ? '' : 's'} within {s.near_high_tolerance_pct}% of their 52-week high.
        Quantity risks {s.risk_per_trade_pct}% of {inr(s.capital)} per trade (capped at {s.max_position_pct}% of capital).
        {result.live_prices ? ' • = live Upstox price.' : ' Prices are the last close.'} Not investment advice.
      </p>
      <DataTable columns={columns} rows={rows} empty="No NIFTY 100 stock is at its 52-week high right now." />
    </section>
  )
}
