import { LuPrinter } from 'react-icons/lu'
import MonthlyChart from '../charts/MonthlyChart'
import EquityChart from '../charts/EquityChart'
import { num } from '../format'
import Info from './Info'

const STAT_TERMS = {
  'Exposure %': 'exposure', 'Net Risk Adjusted Return %': 'rar', 'Annual Return %': 'cagr', 'Risk Adjusted Return %': 'rar',
  'Total transaction costs': 'cost', 'Avg. Bars Held': 'bars_held', 'Max. system drawdown': 'drawdown',
  'Max. system % drawdown': 'drawdown', 'Recovery Factor': 'recovery', 'Profit Factor': 'profit_factor',
  'Payoff Ratio': 'payoff', 'Sharpe Ratio of trades': 'sharpe', 'Ulcer Index': 'ulcer', 'Avg. Profit/Loss': 'expectancy',
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec', 'full_year']
const LABEL = { full_year: 'Year' }

function fmt(r) {
  if (r.value == null) return '—'
  if (r.kind === 'pct') return `${num(r.value)}%`
  if (r.kind === 'int') return r.value.toLocaleString('en-IN')
  return r.value.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function heat(v) {
  if (v == null) return {}
  const a = Math.min(Math.abs(v) / 8, 1) * 0.55 + 0.08
  return { background: v >= 0 ? `rgba(74,222,128,${a})` : `rgba(248,113,113,${a})` }
}

/** AmiBroker-style backtest report. */
export default function ReportView({ result }) {
  const bt = result.backtest
  const s = result.settings
  const m = bt.summary

  return (
    <div className="report">
      <section className="panel">
        <div className="chart-head">
          <div>
            <h2>Backtest report — NIFTY 100 · 52-week high breakout</h2>
            <p className="muted small">
              {m.start} → {m.end} ({m.years} yrs) · data: {result.data_source} · run {result.run_at.replace('T', ' ')}
              <br />
              {s.timeframe === 'weekly' ? 'Weekly' : 'Daily'} bars · buy when the bar crosses the prior {s.lookback_bars}-bar high
              {s.timeframe === 'weekly' ? ' (Friday close)' : ' (next open)'} ·{' '}
              {s.sizing_mode === 'fixed_amount' ? `₹${s.capital_per_stock.toLocaleString('en-IN')} per stock` : `${s.risk_per_trade_pct}% risk`} ·
              SL −{s.stop_loss_pct}% · target +{s.target_pct}%
              {s.trail_bars ? ` · trailing SL = ${s.trail_bars}-bar low` : ''}
              {s.target_action === 'hold' ? ' (hold past target)' : ''} · max {s.max_open_positions} positions ·
              costs {s.cost_per_side_pct}%/side
            </p>
          </div>
          <button onClick={() => window.print()}><LuPrinter aria-hidden /> Print / Save PDF</button>
        </div>

        <table className="stats">
          <tbody>
            {bt.report.map((sec, i) => (
              <Section key={sec.title} sec={sec} first={i === 0} />
            ))}
          </tbody>
        </table>
        <p className="muted small"><Info term="survivorship" /> Open trades at the end of the test are valued at CMP and included, as AmiBroker does. Bars = {s.timeframe === 'weekly' ? 'weeks' : 'trading days'}.</p>
      </section>

      <section className="panel">
        <h2>Equity &amp; drawdown <Info term="drawdown" /></h2>
        <EquityChart curve={bt.equity_curve} />
      </section>

      <section className="panel">
        <h2>Monthly returns</h2>
        <MonthlyChart monthly={bt.monthly} />
        <div className="table-wrap">
          <table className="heat">
            <thead>
              <tr><th className="left">Year</th>{MONTHS.map((x) => <th key={x}>{LABEL[x] || x}</th>)}</tr>
            </thead>
            <tbody>
              {bt.monthly.map((row) => (
                <tr key={row.year}>
                  <td className="left"><strong>{row.year}</strong></td>
                  {MONTHS.map((x) => (
                    <td key={x} style={heat(row[x])} className={x === 'full_year' ? 'year' : ''}>
                      {row[x] == null ? '' : num(row[x])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}

function Section({ sec, first }) {
  return (
    <>
      <tr className={first ? 'sec first' : 'sec'}>
        <th className="left">{sec.title}</th>
        <th>{sec.headline}</th>
      </tr>
      {sec.rows.map((r) => (
        <tr key={r.label}>
          <td className="left">{r.label}{STAT_TERMS[r.label] && <Info term={STAT_TERMS[r.label]} />}</td>
          <td className={r.tone}>{fmt(r)}</td>
        </tr>
      ))}
    </>
  )
}
