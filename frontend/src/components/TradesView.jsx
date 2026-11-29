import { useState } from 'react'
import DataTable from './DataTable'
import { inr, num, pct, tone } from '../format'

export default function TradesView({ trades }) {
  const [q, setQ] = useState('')
  const [reason, setReason] = useState('')
  const reasons = [...new Set(trades.map((t) => t.exit_reason))]
  const rows = trades.filter(
    (t) => (!q || t.symbol.includes(q.toUpperCase())) && (!reason || t.exit_reason === reason),
  )
  const total = rows.reduce((a, t) => a + t.pnl, 0)

  return (
    <section className="panel">
      <h2>Every backtest trade</h2>
      <div className="filters">
        <input placeholder="Filter symbol…" value={q} onChange={(e) => setQ(e.target.value)} />
        <select value={reason} onChange={(e) => setReason(e.target.value)}>
          <option value="">All exits</option>
          {reasons.map((r) => <option key={r}>{r}</option>)}
        </select>
        <span className="muted">
          {rows.length} trades · total <span className={tone(total)}>{inr(total)}</span>
        </span>
      </div>
      <DataTable
        rows={rows}
        maxRows={100}
        initialSort={{ key: 'exit_date', dir: 'desc' }}
        columns={[
          { key: 'symbol', label: 'Stock', align: 'left' },
          { key: 'entry_date', label: 'Entry' },
          { key: 'exit_date', label: 'Exit' },
          { key: 'entry_price', label: 'Entry ₹', render: (r) => num(r.entry_price) },
          { key: 'exit_price', label: 'Exit ₹', render: (r) => num(r.exit_price) },
          { key: 'qty', label: 'Qty' },
          { key: 'invested', label: 'Invested', render: (r) => inr(r.invested) },
          { key: 'pnl', label: 'P&L', render: (r) => <span className={tone(r.pnl)}>{inr(r.pnl)}</span> },
          { key: 'pnl_pct', label: '%', render: (r) => <span className={tone(r.pnl_pct)}>{pct(r.pnl_pct)}</span> },
          { key: 'hold_days', label: 'Days' },
          { key: 'exit_reason', label: 'Exit reason', align: 'left' },
        ]}
      />
    </section>
  )
}
