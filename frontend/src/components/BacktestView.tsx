import { useState } from 'react'
import type { IconType } from 'react-icons'
import type { RunResult, TrustCheck } from '@/types/api'
import { LuBan, LuCircleCheck, LuTriangleAlert } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Progress } from '@/components/ui/progress'
import EquityChart from '../charts/EquityChart'
import StockChart from '../charts/StockChart'
import DataTable from './DataTable'
import Section from './Section'
import Stat from './Stat'
import { RemarkBadge } from './badges'
import { inr, num, pct, tone } from '../format'

const CHECK: Record<TrustCheck['status'], { icon: IconType; cls: string }> = {
  pass: { icon: LuCircleCheck, cls: 'text-success' },
  warn: { icon: LuTriangleAlert, cls: 'text-warning' },
  fail: { icon: LuBan, cls: 'text-destructive' },
}

export default function BacktestView({ result }: { result: RunResult }) {
  const bt = result.backtest
  const m = bt.summary
  const t = bt.trust
  const [stock, setStock] = useState<string | null>(null)
  const good = t.score >= 75 && !t.checks.some((c) => c.status === 'fail')

  return (
    <div className="space-y-4">
      <Section title={`Should you trust it? ${t.verdict}`} term="trust_score"
        description={`${m.start} → ${m.end} (${m.years} yrs) · ${m.closed_trades} closed trades · data: ${result.data_source}`}>
        <div className="mb-4 flex items-center gap-4">
          <div className="text-4xl font-bold tabular-nums">{t.score}<span className="text-base text-muted-foreground">/100</span></div>
          <Progress value={t.score} className={`h-2 flex-1 ${good ? '[&>div]:bg-success' : t.score >= 50 ? '[&>div]:bg-warning' : '[&>div]:bg-destructive'}`} />
        </div>
        <ul className="space-y-2 text-sm">
          {t.checks.map((c) => {
            const { icon: Icon, cls } = CHECK[c.status]
            return (
              <li key={c.check} className="flex items-start gap-2">
                <Icon className={`mt-0.5 size-4 shrink-0 ${cls}`} aria-label={c.status} />
                <span><span className="font-medium">{c.check}</span> <span className="text-muted-foreground">— {c.detail}</span></span>
              </li>
            )
          })}
        </ul>
        <Alert className="mt-4">
          <AlertTitle>Caveats</AlertTitle>
          <AlertDescription><ul className="ml-4 list-disc space-y-1">{t.caveats.map((c) => <li key={c}>{c}</li>)}</ul></AlertDescription>
        </Alert>
      </Section>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="CAGR" term="cagr" value={pct(m.cagr_pct)} valueClass={m.cagr_pct >= m.benchmark_cagr_pct ? 'text-success' : 'text-destructive'} note={`Buy & hold ${pct(m.benchmark_cagr_pct)}`} />
        <Stat label="Max drawdown" term="drawdown" value={pct(m.max_drawdown_pct)} valueClass="text-destructive" note={`Buy & hold ${pct(m.benchmark_max_drawdown_pct)}`} />
        <Stat label="Win rate" term="win_rate" value={`${num(m.win_rate_pct)}%`} valueClass={m.win_rate_pct > m.breakeven_win_rate_pct ? 'text-success' : 'text-destructive'} note={`Break-even ${m.breakeven_win_rate_pct}%`} />
        <Stat label="Profit factor" term="profit_factor" value={num(m.profit_factor)} note={`Sharpe ${num(m.sharpe)}`} />
        <Stat label="Final equity" term="portfolio_value" value={inr(m.final_equity)} note={`From ${inr(m.initial_capital)}`} />
        <Stat label="Avg win / loss" term="payoff" value={`${inr(m.avg_win)} / ${inr(m.avg_loss)}`} />
        <Stat label="Avg hold" term="bars_held" value={`${m.avg_hold_days} days`} note={`${m.avg_invested_pct}% of capital invested on average`} />
        <Stat label="Signals" value={m.signals_total} note={`${m.skipped_no_slot} skipped (slots full) · ${m.skipped_no_cash} no cash`} />
      </div>

      <Section title="Equity curve" term="buy_hold"><EquityChart curve={bt.equity_curve} /></Section>

      <div className="grid gap-4 lg:grid-cols-2">
        <Section title="Year by year">
          <DataTable rows={bt.yearly} pageSize={50} columns={[
            { key: 'year', label: 'Year', align: 'left' },
            { key: 'strategy_pct', label: 'Strategy', render: (r) => <span className={tone(r.strategy_pct)}>{pct(r.strategy_pct)}</span> },
            { key: 'benchmark_pct', label: 'Buy & hold', render: (r) => <span className={tone(r.benchmark_pct)}>{pct(r.benchmark_pct)}</span> },
            { key: 'max_drawdown_pct', label: 'Max DD', render: (r) => pct(r.max_drawdown_pct) },
          ]} />
        </Section>
        <Section title="How trades ended (incl. open)" term="remarks">
          <DataTable rows={bt.exit_breakdown} columns={[
            { key: 'remarks', label: 'Remarks', align: 'left', render: (r) => <RemarkBadge remark={r.remarks} /> },
            { key: 'count', label: 'Trades' },
            { key: 'total_pnl', label: 'Total P&L', render: (r) => <span className={tone(r.total_pnl)}>{inr(r.total_pnl)}</span> },
            { key: 'avg_ret_pct', label: 'Avg %', render: (r) => pct(r.avg_ret_pct) },
            { key: 'avg_days', label: 'Avg days' },
          ]} />
        </Section>
      </div>

      <Section title="By stock" description="Click a stock to see its chart with every backtest trade.">
        <DataTable rows={bt.per_symbol} pageSize={15} onRowClick={(r) => setStock(r.symbol)} isSelected={(r) => r.symbol === stock} columns={[
          { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <span className="font-medium">{r.symbol}</span> },
          { key: 'trades', label: 'Trades' },
          { key: 'total_pnl', label: 'Total P&L', render: (r) => <span className={tone(r.total_pnl)}>{inr(r.total_pnl)}</span> },
          { key: 'win_rate_pct', label: 'Win %', render: (r) => `${r.win_rate_pct}%` },
          { key: 'best', label: 'Best', render: (r) => inr(r.best) },
          { key: 'worst', label: 'Worst', render: (r) => inr(r.worst) },
        ]} />
      </Section>
      {stock && <StockChart symbol={stock} defaultTf={result.settings.timeframe} onClose={() => setStock(null)} />}
    </div>
  )
}
