import { useState } from 'react'
import { GLOSSARY } from '../glossary'

const TITLES = {
  '52w_high': '52-week high', hit_date: 'Hit date', breakout: 'Breakout', fresh: 'NEW badge', hits5: 'Highs (5d)',
  vs_high: 'vs high', timeframe: 'Timeframe', signal_price: 'New high means', lookback: 'Lookback', tolerance: 'Tolerance',
  universe: 'NIFTY 100', sizing: 'Quantity sizing', capital_per_stock: 'Capital per stock', qty: 'Quantity',
  investment: 'Investment', price_gt_budget: 'Price > budget', max_positions: 'Max open positions', risk_pct: 'Risk %',
  cost: 'Costs', initial_sl: 'Initial SL', tsl: 'TSL (trailing stop-loss)', stop_loss: 'StopLoss', target: 'Target',
  target_action: 'When target is hit', same_bar: 'Same-day stop & target', time_stop: 'Time stop', max_loss: 'Max loss',
  potential_gain: 'If target hit', gtt: 'GTT / GTT OCO', starting_capital: 'Starting capital', invested_capital: 'Invested capital',
  current_cash: 'Current cash', market_value: 'Market value', portfolio_value: 'Portfolio value', net_pnl: 'Net PNL',
  net_return: 'Net % returns', return_on_capital: 'Return on starting capital', cmp: 'CMP', exit_price: 'Exit price',
  days_held: 'Days held', bars_held: 'Bars / weeks held', remarks: 'Remarks', charges: 'Charges', cagr: 'Annual return (CAGR)',
  buy_hold: 'Buy & hold', drawdown: 'Drawdown', exposure: 'Exposure', rar: 'Risk-adjusted return', win_rate: 'Win rate',
  breakeven: 'Break-even win rate', profit_factor: 'Profit factor', payoff: 'Payoff ratio', sharpe: 'Sharpe ratio',
  ulcer: 'Ulcer index', recovery: 'Recovery factor', expectancy: 'Expectancy', trust_score: 'Trust score',
  survivorship: 'Survivorship bias', paper: 'Paper trading', live: 'Live trading', guardrails: 'Order guardrails',
  clear: 'Sell & clear GTT', sheet_db: 'Google Sheet database',
}

export default function HelpPage() {
  const [q, setQ] = useState('')
  const items = Object.entries(GLOSSARY)
    .map(([k, v]) => [TITLES[k] || k, v])
    .filter(([t, v]) => !q || `${t} ${v}`.toLowerCase().includes(q.toLowerCase()))
    .sort((a, b) => a[0].localeCompare(b[0]))
  return (
    <section className="panel">
      <h2>Glossary</h2>
      <p className="muted small">Every ⓘ in the app explains one of these terms.</p>
      <input placeholder="Search terms…" value={q} onChange={(e) => setQ(e.target.value)} className="search" />
      <dl className="glossary">
        {items.map(([t, v]) => (
          <div key={t}><dt>{t}</dt><dd>{v}</dd></div>
        ))}
      </dl>
    </section>
  )
}
