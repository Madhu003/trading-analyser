import { LuPrinter } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn } from '@/lib/utils'
import MonthlyChart from '../charts/MonthlyChart'
import EquityChart from '../charts/EquityChart'
import Info from './Info'
import Section from './Section'
import { num } from '../format'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec', 'full_year'] as const
import type { MonthRow, ReportStat, RunResult } from '@/types/api'

const LABEL: Record<string, string> = { full_year: 'Year' }
const STAT_TERMS: Record<string, string> = {
  'Exposure %': 'exposure', 'Net Risk Adjusted Return %': 'rar', 'Annual Return %': 'cagr', 'Risk Adjusted Return %': 'rar',
  'Total transaction costs': 'cost', 'Avg. Bars Held': 'bars_held', 'Max. system drawdown': 'drawdown',
  'Max. system % drawdown': 'drawdown', 'Recovery Factor': 'recovery', 'Profit Factor': 'profit_factor',
  'Payoff Ratio': 'payoff', 'Sharpe Ratio of trades': 'sharpe', 'Ulcer Index': 'ulcer', 'Avg. Profit/Loss': 'expectancy',
}
const TONE: Record<string, string> = { pos: 'text-success', neg: 'text-destructive' }

function fmt(r: ReportStat): string {
  if (r.value == null) return '—'
  if (r.kind === 'pct') return `${num(r.value)}%`
  if (r.kind === 'int') return r.value.toLocaleString('en-IN')
  return r.value.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

/** Background tint for the monthly heatmap (green up / red down, stronger = bigger). */
function heat(v: number | null | undefined) {
  if (v == null) return undefined
  const a = Math.min(Math.abs(v) / 8, 1) * 0.5 + 0.06
  return { background: v >= 0 ? `color-mix(in oklch, var(--success) ${a * 100}%, transparent)` : `color-mix(in oklch, var(--destructive) ${a * 100}%, transparent)` }
}

/** AmiBroker-style backtest report. */
export default function ReportView({ result }: { result: RunResult }) {
  const bt = result.backtest
  const s = result.settings
  const m = bt.summary

  return (
    <div className="space-y-4">
      <Section
        title="Backtest report — NIFTY 100 · 52-week high breakout"
        description={<>
          {m.start} → {m.end} ({m.years} yrs) · data: {result.data_source} · {s.timeframe} bars · buy when the bar crosses the prior {s.lookback_bars}-bar high ·{' '}
          {s.sizing_mode === 'fixed_amount' ? `₹${Number(s.capital_per_stock).toLocaleString('en-IN')} per stock` : `${s.risk_per_trade_pct}% risk`} · SL −{s.stop_loss_pct}% ·
          target +{s.target_pct}%{s.trail_bars ? ` · trailing SL = ${s.trail_bars}-bar low` : ''} · max {s.max_open_positions} positions · costs {s.cost_per_side_pct}%/side
        </>}
        actions={<Button variant="outline" size="sm" className="no-print" onClick={() => window.print()}><LuPrinter /> Print / PDF</Button>}
      >
        <div className="grid gap-6 lg:grid-cols-2">
          {[bt.report.slice(0, 3), bt.report.slice(3)].map((col, i) => (
            <div key={i} className="space-y-4">
              {col.map((sec) => (
                <Table key={sec.title}>
                  <TableHeader>
                    <TableRow className="hover:bg-transparent">
                      <TableHead className="text-foreground font-semibold">{sec.title}</TableHead>
                      <TableHead className="text-right text-foreground font-semibold">{sec.headline}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {sec.rows.map((r) => (
                      <TableRow key={r.label}>
                        <TableCell className="text-muted-foreground">{r.label}{STAT_TERMS[r.label] && <Info term={STAT_TERMS[r.label]} />}</TableCell>
                        <TableCell className={cn('text-right tabular-nums font-medium', TONE[r.tone])}>{fmt(r)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              ))}
            </div>
          ))}
        </div>
        <p className="mt-4 flex items-center text-xs text-muted-foreground">
          <Info term="survivorship" />&nbsp;Open trades are valued at CMP and included, as AmiBroker does. Bars = {s.timeframe === 'weekly' ? 'weeks' : 'trading days'}.
        </p>
      </Section>

      <Section title="Equity & drawdown" term="drawdown"><EquityChart curve={bt.equity_curve} /></Section>

      <Section title="Monthly returns" contentClassName="space-y-4">
        <MonthlyChart monthly={bt.monthly} />
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead>Year</TableHead>
              {MONTHS.map((x) => <TableHead key={x} className="text-right">{LABEL[x] || x}</TableHead>)}
            </TableRow>
          </TableHeader>
          <TableBody>
            {bt.monthly.map((row: MonthRow) => (
              <TableRow key={row.year} className="hover:bg-transparent">
                <TableCell className="font-medium">{row.year}</TableCell>
                {MONTHS.map((x) => (
                  <TableCell key={x} style={heat(row[x])} className={cn('text-right tabular-nums text-xs', x === 'full_year' && 'font-semibold')}>
                    {row[x] == null ? '' : num(row[x])}
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Section>
    </div>
  )
}
