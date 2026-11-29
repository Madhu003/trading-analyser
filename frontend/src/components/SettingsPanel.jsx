import { LuPlay } from 'react-icons/lu'
import Info from './Info'
const FIELDS = [
  { key: 'capital', label: 'Starting capital (₹)', term: 'starting_capital', step: 10000 },
  { key: 'capital_per_stock', label: 'Capital per stock (₹)', term: 'capital_per_stock', step: 1000, show: (v) => v.sizing_mode === 'fixed_amount' },
  { key: 'risk_per_trade_pct', label: 'Risk / trade %', term: 'risk_pct', step: 0.5, show: (v) => v.sizing_mode === 'risk_pct' },
  { key: 'max_position_pct', label: 'Max in one stock %', term: 'sizing', step: 1, show: (v) => v.sizing_mode === 'risk_pct' },
  { key: 'stop_loss_pct', label: 'Initial stop loss %', term: 'initial_sl', step: 1 },
  { key: 'target_pct', label: 'Target %', term: 'target', step: 1 },
  { key: 'trail_bars', label: 'Trailing SL: lowest low of N bars (0=off)', term: 'tsl', step: 1 },
  { key: 'max_open_positions', label: 'Max open positions', term: 'max_positions', step: 1 },
  { key: 'lookback_bars', label: '52W lookback (bars)', term: 'lookback', step: 1 },
  { key: 'near_high_tolerance_pct', label: 'Also count within % of high', term: 'tolerance', step: 0.5 },
  { key: 'cost_per_side_pct', label: 'Cost per side %', term: 'cost', step: 0.05 },
  { key: 'time_stop_days', label: 'Time stop (days, 0=off)', term: 'time_stop', step: 30 },
]

export default function SettingsPanel({ values, onChange, onRun, running }) {
  if (!values) return null
  const set = (k, v) => onChange({ ...values, [k]: v })

  return (
    <form
      className="panel settings"
      onSubmit={(e) => {
        e.preventDefault()
        onRun()
      }}
    >
      <h2>Strategy settings</h2>
      <div className="grid-fields">
        <label>
          <span>Quantity sizing <Info term="sizing" /></span>
          <select value={values.sizing_mode} onChange={(e) => set('sizing_mode', e.target.value)}>
            <option value="fixed_amount">Fixed ₹ per stock</option>
            <option value="risk_pct">% of capital at risk</option>
          </select>
        </label>
        <label>
          <span>Timeframe <Info term="timeframe" /></span>
          <select
            value={values.timeframe}
            onChange={(e) => onChange({ ...values, timeframe: e.target.value, lookback_bars: e.target.value === 'weekly' ? 52 : 252 })}
          >
            <option value="weekly">Weekly — scan Friday 3 PM</option>
            <option value="daily">Daily</option>
          </select>
        </label>
        <label>
          <span>New high means <Info term="signal_price" /></span>
          <select value={values.signal_price} onChange={(e) => set('signal_price', e.target.value)}>
            <option value="high">Bar's high crosses prior 52W range</option>
            <option value="close">Bar closes above prior 52W high</option>
          </select>
        </label>
        <label>
          <span>When target is hit <Info term="target_action" /></span>
          <select value={values.target_action} onChange={(e) => set('target_action', e.target.value)}>
            <option value="exit">Sell at target (GTT OCO)</option>
            <option value="hold">Keep holding, trailing SL only</option>
          </select>
        </label>
        {FIELDS.filter((f) => !f.show || f.show(values)).map((f) => (
          <label key={f.key}>
            <span>{f.label} <Info term={f.term} /></span>
            <input
              type="number"
              step={f.step}
              value={values[f.key] ?? ''}
              onChange={(e) => set(f.key, e.target.value === '' ? '' : Number(e.target.value))}
            />
          </label>
        ))}
        <label>
          <span>Backtest from</span>
          <input type="date" value={values.backtest_start} onChange={(e) => set('backtest_start', e.target.value)} />
        </label>
        <label>
          <span>Backtest to (blank = today)</span>
          <input type="date" value={values.backtest_end} onChange={(e) => set('backtest_end', e.target.value)} />
        </label>
        <label>
          <span>Price data</span>
          <select value={values.data_source} onChange={(e) => set('data_source', e.target.value)}>
            <option value="auto">Auto (Upstox if connected)</option>
            <option value="upstox">Upstox</option>
            <option value="yfinance">Yahoo Finance</option>
            <option value="dummy">Fake data (testing)</option>
          </select>
        </label>
        <label>
          <span>If SL &amp; target hit same day <Info term="same_bar" /></span>
          <select value={values.same_bar_rule} onChange={(e) => set('same_bar_rule', e.target.value)}>
            <option value="stop_first">Assume stop first (safer)</option>
            <option value="target_first">Assume target first</option>
          </select>
        </label>
        <label className="wide">
          <span>Only these symbols (comma separated, blank = all NIFTY 100) <Info term="universe" /></span>
          <input
            type="text"
            value={(values.symbols || []).join(', ')}
            placeholder="e.g. TCS, INFY, RELIANCE"
            onChange={(e) => set('symbols', e.target.value.split(',').map((x) => x.trim()).filter(Boolean))}
          />
        </label>
      </div>
      <div className="run-row">
        <p className="muted small">Saved to your Google Sheet after every run. Order limits and paper/live mode live in config.yaml.</p>
        <button type="submit" className="primary" disabled={running}>
          <LuPlay aria-hidden /> {running ? 'Running…' : 'Run scan + backtest'}
        </button>
      </div>
    </form>
  )
}
