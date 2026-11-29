import { useState } from 'react'
import DataTable from './DataTable'
import StockChart from '../charts/StockChart'
import { num, pct, tone } from '../format'

const REMARK_CLS = { 'TGT Hit': 'pos', 'TSL Hit': 'pos', 'SL Hit': 'neg', Open: '', 'Time Stop': 'warn' }
const money = (v) => (v == null ? '—' : num(v))

function Row({ label, value, cls }) {
  return (
    <div className="pf-row">
      <span>{label}</span>
      <strong className={cls}>{value}</strong>
    </div>
  )
}

export default function PortfolioView({ result }) {
  const bt = result.backtest
  const pf = bt.portfolio
  const s = result.settings
  const [status, setStatus] = useState('')
  const [remark, setRemark] = useState('')
  const [q, setQ] = useState('')
  const [trade, setTrade] = useState(null)

  const remarks = [...new Set(bt.ledger.map((r) => r.remarks))]
  const rows = bt.ledger.filter(
    (r) =>
      (!status || r.status === status) &&
      (!remark || r.remarks === remark) &&
      (!q || r.symbol.includes(q.toUpperCase())),
  )
  const shownPnl = rows.reduce((a, r) => a + r.pnl, 0)

  const columns = [
    { key: 'sr', label: 'SR' },
    { key: 'symbol', label: 'Stock Name', align: 'left', render: (r) => <strong>{r.symbol}</strong> },
    { key: 'entry_date', label: 'Entry Date' },
    { key: 'exit_date', label: 'Exit Date', render: (r) => r.exit_date || <span className="badge">OPEN</span> },
    { key: 'entry_price', label: 'Entry Price', render: (r) => money(r.entry_price) },
    { key: 'days_held', label: 'Days held' },
    { key: 'bars_held', label: s.timeframe === 'weekly' ? 'Weeks' : 'Bars' },
    { key: 'cmp', label: 'CMP', render: (r) => money(r.cmp) },
    { key: 'initial_sl', label: `Initial SL (${s.stop_loss_pct}%)`, render: (r) => money(r.initial_sl) },
    { key: 'tsl', label: `TSL (${s.trail_bars}-bar low)`, render: (r) => (r.tsl == null ? '' : money(r.tsl)) },
    { key: 'stop_loss', label: 'StopLoss', render: (r) => <span className="neg">{money(r.stop_loss)}</span> },
    { key: 'target', label: `Target (${s.target_pct}%)`, render: (r) => <span className="pos">{money(r.target)}</span> },
    { key: 'exit_price', label: 'Exit Price', render: (r) => <span title={r.status === 'open' ? 'Open trade: CMP' : ''}>{money(r.exit_price)}</span> },
    { key: 'qty', label: 'Quantity' },
    { key: 'invested', label: 'Invested Value', render: (r) => money(r.invested) },
    { key: 'pnl', label: 'PNL', render: (r) => <span className={tone(r.pnl)}>{money(r.pnl)}</span> },
    { key: 'ret_pct', label: '%Ret', render: (r) => <span className={tone(r.ret_pct)}>{pct(r.ret_pct)}</span> },
    {
      key: 'remarks', label: 'Remarks', align: 'left',
      render: (r) => <span className={`badge ${REMARK_CLS[r.remarks.replace(' (gap)', '')] || ''}`}>{r.remarks}</span>,
    },
  ]

  return (
    <>
      <section className="panel pf">
        <div className="pf-grid">
          <div>
            <Row label="Starting Capital" value={money(pf.starting_capital)} />
            <Row label="Invested Capital" value={money(pf.invested_capital)} />
            <Row label="Current Cash" value={money(pf.current_cash)} />
            <Row label="Market Value (open trades)" value={money(pf.market_value)} />
            <Row label="Portfolio Value" value={money(pf.portfolio_value)} />
          </div>
          <div>
            <Row label="NET PNL" value={money(pf.net_pnl)} cls={tone(pf.net_pnl)} />
            <Row label="Realized / Unrealized" value={`${money(pf.realized_pnl)} / ${money(pf.unrealized_pnl)}`} />
            <Row label="Capital per Stock" value={pf.capital_per_stock ? money(pf.capital_per_stock) : pf.sizing} />
            <Row label="Net %Returns (on invested)" value={`${num(pf.net_return_pct)}%`} cls={tone(pf.net_return_pct)} />
            <Row label="Return on Starting Capital" value={`${num(pf.return_on_capital_pct)}%`} cls={tone(pf.return_on_capital_pct)} />
          </div>
          <div>
            <Row label="Total trades" value={pf.total_trades} />
            <Row label="Open / Closed" value={`${pf.open_trades} / ${pf.closed_trades}`} />
            <Row label="TGT Hit" value={pf.tgt_hit} cls="pos" />
            <Row label="TSL Hit" value={pf.tsl_hit} cls="pos" />
            <Row label="SL Hit" value={pf.sl_hit} cls="neg" />
          </div>
        </div>
        <p className="muted small">
          Backtest {bt.summary.start} → {bt.summary.end} · {pf.sizing} ·{' '}
          {s.timeframe} bars · StopLoss = max(initial {s.stop_loss_pct}% SL, lowest low of last {s.trail_bars} bars) ·{' '}
          {s.target_action === 'hold' ? 'keep holding past target' : 'sell at target'}{' '}
          · open trades use CMP as exit price{result.live_prices ? ' (live Upstox LTP)' : ''} · PNL is after{' '}
          {s.cost_per_side_pct}% charges per side.
        </p>
      </section>

      {trade && <StockChart symbol={trade.symbol} trade={trade} defaultTf={s.timeframe} onClose={() => setTrade(null)} />}

      <section className="panel">
        <h2>Trade ledger</h2>
        <div className="filters">
          <input placeholder="Stock…" value={q} onChange={(e) => setQ(e.target.value)} />
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">Open + closed</option>
            <option value="open">Open only</option>
            <option value="closed">Closed only</option>
          </select>
          <select value={remark} onChange={(e) => setRemark(e.target.value)}>
            <option value="">All remarks</option>
            {remarks.map((r) => <option key={r}>{r}</option>)}
          </select>
          <span className="muted">
            {rows.length} trades · PNL <span className={tone(shownPnl)}>{money(Math.round(shownPnl * 100) / 100)}</span>
          </span>
        </div>
        <p className="muted small">Click any trade to see it on the candle chart.</p>
        <DataTable columns={columns} rows={rows} maxRows={100} initialSort={{ key: 'sr', dir: 'asc' }}
          onRowClick={setTrade} isSelected={(r) => trade?.sr === r.sr} />
      </section>
    </>
  )
}
