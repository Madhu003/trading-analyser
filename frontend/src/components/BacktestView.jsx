import DataTable from './DataTable'
import { useState } from 'react'
import EquityChart from '../charts/EquityChart'
import StockChart from '../charts/StockChart'
import { inr, num, pct, tone } from '../format'
import Info from './Info'

const ICON = { pass: '✅', warn: '⚠️', fail: '❌' }

function Kpi({ label, value, sub, cls, term }) {
  return (
    <div className="kpi">
      <div className="kpi-label">{label}{term && <Info term={term} />}</div>
      <div className={`kpi-value ${cls || ''}`}>{value}</div>
      {sub && <div className="kpi-sub">{sub}</div>}
    </div>
  )
}

export default function BacktestView({ result }) {
  const bt = result.backtest
  const m = bt.summary
  const t = bt.trust
  const [stock, setStock] = useState(null)
  const verdictCls = t.score >= 75 && !t.checks.some((c) => c.status === 'fail') ? 'pos' : t.score >= 50 ? 'warn' : 'neg'

  return (
    <>
      <section className={`panel verdict ${verdictCls}`}>
        <div className="verdict-head">
          <div className="score">{t.score}<span>/100</span></div>
          <div>
            <h2>Should you trust it? {t.verdict} <Info term="trust_score" /></h2>
            <p className="muted">
              {m.start} → {m.end} ({m.years} yrs) · {m.closed_trades} closed trades · data: {result.data_source}
            </p>
          </div>
        </div>
        <ul className="checks">
          {t.checks.map((c) => (
            <li key={c.check}>
              <span>{ICON[c.status]}</span> <strong>{c.check}</strong> — {c.detail}
            </li>
          ))}
        </ul>
        <ul className="caveats">
          {t.caveats.map((c) => <li key={c}>{c}</li>)}
        </ul>
      </section>

      <section className="kpis">
        <Kpi term="portfolio_value" label="Final equity" value={inr(m.final_equity)} sub={`from ${inr(m.initial_capital)}`} />
        <Kpi term="cagr" label="CAGR" value={pct(m.cagr_pct)} cls={m.cagr_pct >= m.benchmark_cagr_pct ? 'pos' : 'neg'} sub={`buy & hold ${pct(m.benchmark_cagr_pct)}`} />
        <Kpi term="drawdown" label="Max drawdown" value={pct(m.max_drawdown_pct)} cls="neg" sub={`buy & hold ${pct(m.benchmark_max_drawdown_pct)}`} />
        <Kpi term="win_rate" label="Win rate" value={`${num(m.win_rate_pct)}%`} sub={`break-even ${m.breakeven_win_rate_pct}%`} cls={m.win_rate_pct > m.breakeven_win_rate_pct ? 'pos' : 'neg'} />
        <Kpi term="profit_factor" label="Profit factor" value={num(m.profit_factor)} sub="₹ won per ₹ lost" />
        <Kpi term="sharpe" label="Sharpe" value={num(m.sharpe)} />
        <Kpi term="payoff" label="Avg win / loss" value={`${inr(m.avg_win)} / ${inr(m.avg_loss)}`} />
        <Kpi term="bars_held" label="Avg hold" value={`${m.avg_hold_days} days`} sub={`${m.avg_invested_pct}% capital invested on avg`} />
        <Kpi term="net_pnl" label="Realized P&L" value={inr(m.realized_pnl)} cls={tone(m.realized_pnl)} />
        <Kpi term="market_value" label="Unrealized P&L" value={inr(m.unrealized_pnl)} cls={tone(m.unrealized_pnl)} sub={`${m.open_positions} open positions`} />
        <Kpi label="Signals" value={m.signals_total} sub={`${m.skipped_no_slot} skipped (slots full)`} />
      </section>

      <section className="panel">
        <h2>Equity curve <Info term="buy_hold" /></h2>
        <EquityChart curve={bt.equity_curve} />
      </section>

      <div className="two-col">
        <section className="panel">
          <h2>Year by year</h2>
          <DataTable
            rows={bt.yearly}
            columns={[
              { key: 'year', label: 'Year', align: 'left' },
              { key: 'strategy_pct', label: 'Strategy', render: (r) => <span className={tone(r.strategy_pct)}>{pct(r.strategy_pct)}</span> },
              { key: 'benchmark_pct', label: 'Buy & hold', render: (r) => <span className={tone(r.benchmark_pct)}>{pct(r.benchmark_pct)}</span> },
              { key: 'max_drawdown_pct', label: 'Max DD', render: (r) => pct(r.max_drawdown_pct) },
            ]}
          />
        </section>
        <section className="panel">
          <h2>How trades ended (incl. open)</h2>
          <DataTable
            rows={bt.exit_breakdown}
            columns={[
              { key: 'remarks', label: 'Remarks', align: 'left' },
              { key: 'count', label: 'Trades' },
              { key: 'total_pnl', label: 'Total P&L', render: (r) => <span className={tone(r.total_pnl)}>{inr(r.total_pnl)}</span> },
              { key: 'avg_pnl', label: 'Avg P&L', render: (r) => inr(r.avg_pnl) },
              { key: 'avg_ret_pct', label: 'Avg %', render: (r) => pct(r.avg_ret_pct) },
              { key: 'avg_days', label: 'Avg days' },
            ]}
          />
        </section>
      </div>

      <section className="panel">
        <h2>By stock <span className="muted small">(click for chart)</span></h2>
        <DataTable
          rows={bt.per_symbol}
          maxRows={15}
          onRowClick={(r) => setStock(r.symbol)}
          isSelected={(r) => r.symbol === stock}
          columns={[
            { key: 'symbol', label: 'Stock', align: 'left' },
            { key: 'trades', label: 'Trades' },
            { key: 'total_pnl', label: 'Total P&L', render: (r) => <span className={tone(r.total_pnl)}>{inr(r.total_pnl)}</span> },
            { key: 'win_rate_pct', label: 'Win %', render: (r) => `${r.win_rate_pct}%` },
            { key: 'best', label: 'Best', render: (r) => inr(r.best) },
            { key: 'worst', label: 'Worst', render: (r) => inr(r.worst) },
          ]}
        />
      </section>
      {stock && <StockChart symbol={stock} defaultTf={result.settings.timeframe} onClose={() => setStock(null)} />}
    </>
  )
}
