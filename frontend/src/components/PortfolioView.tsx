import { useMemo, useState } from 'react'
import type { LedgerRow, RunResult } from '@/types/api'
import type { Column } from './DataTable'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import DataTable from './DataTable'
import Section from './Section'
import Stat from './Stat'
import { Term } from './Info'
import { RemarkBadge, ToneBadge } from './badges'
import StockChart from '../charts/StockChart'
import { num, pct, tone } from '../format'

const money = (v: number | null | undefined) => (v == null ? '—' : num(v))

export default function PortfolioView({ result }: { result: RunResult }) {
  const bt = result.backtest
  const pf = bt.portfolio
  const s = result.settings
  const [status, setStatus] = useState('all')
  const [remark, setRemark] = useState('all')
  const [q, setQ] = useState('')
  const [trade, setTrade] = useState<LedgerRow | null>(null)

  const remarks = useMemo(() => [...new Set(bt.ledger.map((r) => r.remarks))], [bt.ledger])
  const rows = useMemo(() => bt.ledger.filter((r) =>
    (status === 'all' || r.status === status) && (remark === 'all' || r.remarks === remark)
    && (!q || r.symbol.includes(q.toUpperCase()))), [bt.ledger, status, remark, q])
  const shownPnl = rows.reduce((a, r) => a + r.pnl, 0)

  const columns: Column<LedgerRow>[] = [
    { key: 'sr', label: 'SR' },
    { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <span className="font-medium">{r.symbol}</span> },
    { key: 'entry_date', label: 'Entry', align: 'left' },
    { key: 'exit_date', label: 'Exit', align: 'left', render: (r) => r.exit_date || <ToneBadge tone="warning">OPEN</ToneBadge> },
    { key: 'entry_price', label: 'Entry ₹', render: (r) => money(r.entry_price) },
    { key: 'days_held', label: <Term term="days_held">Days</Term> },
    { key: 'bars_held', label: <Term term="bars_held">{s.timeframe === 'weekly' ? 'Weeks' : 'Bars'}</Term> },
    { key: 'cmp', label: <Term term="cmp">CMP</Term>, render: (r) => money(r.cmp) },
    { key: 'initial_sl', label: <Term term="initial_sl">{`SL ${s.stop_loss_pct}%`}</Term>, render: (r) => money(r.initial_sl) },
    { key: 'tsl', label: <Term term="tsl">TSL</Term>, render: (r) => (r.tsl == null ? '—' : money(r.tsl)) },
    { key: 'stop_loss', label: <Term term="stop_loss">StopLoss</Term>, render: (r) => <span className="text-destructive">{money(r.stop_loss)}</span> },
    { key: 'target', label: <Term term="target">{`Target ${s.target_pct}%`}</Term>, render: (r) => <span className="text-success">{money(r.target)}</span> },
    { key: 'exit_price', label: <Term term="exit_price">Exit ₹</Term>, render: (r) => money(r.exit_price) },
    { key: 'qty', label: 'Qty' },
    { key: 'invested', label: 'Invested', render: (r) => money(r.invested) },
    { key: 'pnl', label: 'PNL', render: (r) => <span className={tone(r.pnl)}>{money(r.pnl)}</span> },
    { key: 'ret_pct', label: '%Ret', render: (r) => <span className={tone(r.ret_pct)}>{pct(r.ret_pct)}</span> },
    { key: 'remarks', label: <Term term="remarks">Remarks</Term>, align: 'left', render: (r) => <RemarkBadge remark={r.remarks} /> },
  ]

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Net PNL" term="net_pnl" value={money(pf.net_pnl)} valueClass={tone(pf.net_pnl)}
          note={`Realised ${money(pf.realized_pnl)} · unrealised ${money(pf.unrealized_pnl)}`} />
        <Stat label="Portfolio value" term="portfolio_value" value={money(pf.portfolio_value)}
          note={`Started with ${money(pf.starting_capital)} · ${pf.sizing}`} />
        <Stat label="Net % returns" term="net_return" value={`${num(pf.net_return_pct)}%`} valueClass={tone(pf.net_return_pct)}
          note={`On starting capital: ${num(pf.return_on_capital_pct)}%`} />
        <Stat label="Trades" value={pf.total_trades}
          note={`${pf.open_trades} open · TGT ${pf.tgt_hit} · TSL ${pf.tsl_hit} · SL ${pf.sl_hit}`} />
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <Stat label="Invested capital" term="invested_capital" value={money(pf.invested_capital)} />
        <Stat label="Current cash" term="current_cash" value={money(pf.current_cash)} />
        <Stat label="Market value (open)" term="market_value" value={money(pf.market_value)} />
      </div>

      {trade && <StockChart symbol={trade.symbol} trade={trade} defaultTf={s.timeframe} onClose={() => setTrade(null)} />}

      <Section title="Trade ledger"
        description={`${s.timeframe} bars · StopLoss = max(initial ${s.stop_loss_pct}% SL, lowest low of ${s.trail_bars} bars) · ${s.target_action === 'hold' ? 'hold past target' : 'sell at target'} · open trades use CMP · PNL after ${s.cost_per_side_pct}% charges per side. Click a trade for its chart.`}>
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Input placeholder="Stock…" value={q} onChange={(e) => setQ(e.target.value)} className="h-8 w-40" />
          <Select value={status} onValueChange={setStatus}>
            <SelectTrigger size="sm" className="w-40"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="all">Open + closed</SelectItem><SelectItem value="open">Open only</SelectItem><SelectItem value="closed">Closed only</SelectItem></SelectContent>
          </Select>
          <Select value={remark} onValueChange={setRemark}>
            <SelectTrigger size="sm" className="w-40"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="all">All remarks</SelectItem>{remarks.map((r) => <SelectItem key={r} value={r}>{r}</SelectItem>)}</SelectContent>
          </Select>
          <span className="text-xs text-muted-foreground">{rows.length} trades · PNL <span className={tone(shownPnl)}>{money(Math.round(shownPnl * 100) / 100)}</span></span>
        </div>
        <DataTable columns={columns} rows={rows} initialSort={{ key: 'sr', dir: 'asc' }}
          onRowClick={setTrade} isSelected={(r) => trade?.sr === r.sr} />
      </Section>
    </div>
  )
}
