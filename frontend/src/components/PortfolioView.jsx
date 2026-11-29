import { useState } from 'react'
import DataTable from './DataTable'
import StockChart from '../charts/StockChart'
import Info, { Term } from './Info'
import { num, pct, tone } from '../format'

const REMARK_CLS = { 'TGT Hit': 'pos', 'TSL Hit': 'pos', 'SL Hit': 'neg', Open: '', 'Time Stop': 'warn' }
const money = (v) => (v == null ? '—' : num(v))

function Row({ label, value, cls, term }) {
  return (
    <div className="pf-row">
      <span>{label}{term && <Info term={term} />}</span>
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
    { key: 'days_held', label: <Term term="days_held">Days held</Term> },
    { key: 'bars_held', label: <Term term="bars_held">{s.timeframe === 'weekly' ? 'Weeks' : 'Bars'}</Term> },
    { key: 'cmp', label: <Term term="cmp">CMP</Term>, render: (r) => money(r.cmp) },
    { key: 'initial_sl', label: <Term term="initial_sl">{`Initial SL (${s.stop_loss_pct}%)`}</Term>, render: (r) => money(r.initial_sl) },
    { key: 'tsl', label: <Term term="tsl">{`TSL (${s.trail_bars}-bar low)`}</Term>, render: (r) => (r.tsl == null ? '' : money(r.tsl)) },
    { key: 'stop_loss', label: <Term term="stop_loss">StopLoss</Term>, render: (r) => <span className="neg">{money(r.stop_loss)}</span> },
    { key: 'target', label: <Term term="target">{`Target (${s.target_pct}%)`}</Term>, render: (r) => <span className="pos">{money(r.target)}</span> },
    { key: 'exit_price', label: <Term term="exit_price">Exit Price</Term>, render: (r) => <span title={r.status === 'open' ? 'Open trade: CMP' : ''}>{money(r.exit_price)}</span> },
    { key: 'qty', label: 'Quantity' },
    { key: 'invested', label: 'Invested Value', render: (r) => money(r.invested) },
    { key: 'pnl', label: 'PNL', render: (r) => <span className={tone(r.pnl)}>{money(r.pnl)}</span> },
    { key: 'ret_pct', label: '%Ret', render: (r) => <span className={tone(r.ret_pct)}>{pct(r.ret_pct)}</span> },
    {
      key: 'remarks', label: <Term term="remarks">Remarks</Term>, align: 'left',
      render: (r) => <span className={`badge ${REMARK_CLS[r.remarks.replace(' (gap)', '')] || ''}`}>{r.remarks}</span>,
    },
  ]

  return (
    <>
      <section className="panel pf">
        <div className="pf-grid">
          <div>
            <Row term="starting_capital" label="Starting Capital" value={money(pf.starting_capital)} />
            <Row term="invested_capital" label="Invested Capital" value={money(pf.invested_capital)} />
            <Row term="current_cash" label="Current Cash" value={money(pf.current_cash)} />
            <Row term="market_value" label="Market Value (open trades)" value={money(pf.market_value)} />
            <Row term="portfolio_value" label="Portfolio Value" value={money(pf.portfolio_value)} />
          </div>
          <div>
            <Row term="net_pnl" label="NET PNL" value={money(pf.net_pnl)} cls={tone(pf.net_pnl)} />
            <Row label="Realized / Unrealized" value={`${money(pf.realized_pnl)} / ${money(pf.unrealized_pnl)}`} />
            <Row term="capital_per_stock" label="Capital per Stock" value={pf.capital_per_stock ? money(pf.capital_per_stock) : pf.sizing} />
            <Row term="net_return" label="Net %Returns (on invested)" value={`${num(pf.net_return_pct)}%`} cls={tone(pf.net_return_pct)} />
            <Row term="return_on_capital" label="Return on Starting Capital" value={`${num(pf.return_on_capital_pct)}%`} cls={tone(pf.return_on_capital_pct)} />
          </div>
          <div>
            <Row label="Total trades" value={pf.total_trades} />
            <Row label="Open / Closed" value={`${pf.open_trades} / ${pf.closed_trades}`} />
            <Row term="remarks" label="TGT Hit" value={pf.tgt_hit} cls="pos" />
            <Row term="tsl" label="TSL Hit" value={pf.tsl_hit} cls="pos" />
            <Row term="initial_sl" label="SL Hit" value={pf.sl_hit} cls="neg" />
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
