const FIELDS = [
  { key: 'capital', label: 'Capital (₹)', step: 10000 },
  { key: 'risk_per_trade_pct', label: 'Risk / trade %', step: 0.5 },
  { key: 'stop_loss_pct', label: 'Stop loss %', step: 1 },
  { key: 'target_pct', label: 'Target %', step: 1 },
  { key: 'max_position_pct', label: 'Max in one stock %', step: 1 },
  { key: 'max_open_positions', label: 'Max open positions', step: 1 },
  { key: 'near_high_tolerance_pct', label: 'Within % of 52W high', step: 0.5 },
  { key: 'lookback_days', label: 'Lookback (trading days)', step: 1 },
  { key: 'cost_per_side_pct', label: 'Cost per side %', step: 0.05 },
  { key: 'time_stop_days', label: 'Time stop (days, 0=off)', step: 30 },
]

export default function SettingsPanel({ values, onChange, onRun, running, pushSheets, setPushSheets }) {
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
        {FIELDS.map((f) => (
          <label key={f.key}>
            <span>{f.label}</span>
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
          <span>If SL &amp; target hit same day</span>
          <select value={values.same_bar_rule} onChange={(e) => set('same_bar_rule', e.target.value)}>
            <option value="stop_first">Assume stop first (safer)</option>
            <option value="target_first">Assume target first</option>
          </select>
        </label>
        <label className="wide">
          <span>Only these symbols (comma separated, blank = all NIFTY 100)</span>
          <input
            type="text"
            value={(values.symbols || []).join(', ')}
            placeholder="e.g. TCS, INFY, RELIANCE"
            onChange={(e) => set('symbols', e.target.value.split(',').map((x) => x.trim()).filter(Boolean))}
          />
        </label>
      </div>
      <div className="run-row">
        <label className="check">
          <input type="checkbox" checked={pushSheets} onChange={(e) => setPushSheets(e.target.checked)} />
          Also write results to Google Sheets
        </label>
        <button type="submit" className="primary" disabled={running}>
          {running ? 'Running…' : 'Run screen + backtest'}
        </button>
      </div>
    </form>
  )
}
