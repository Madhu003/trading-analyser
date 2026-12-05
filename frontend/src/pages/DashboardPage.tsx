import { LuChartLine, LuLoaderCircle, LuPlay, LuRadar, LuShieldCheck, LuWallet } from 'react-icons/lu'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import EquityChart from '../charts/EquityChart'
import Section from '../components/Section'
import Stat from '../components/Stat'
import { inr, num, pct } from '../format'

import type { RunResult } from '@/types/api'

export default function DashboardPage({ result, onRun, running }: { result: RunResult | null; onRun: () => void; running: boolean }) {
  if (!result) {
    return (
      <div className="flex flex-col items-start gap-3 rounded-xl border border-dashed p-8">
        <h2 className="text-lg font-semibold">No run yet</h2>
        <p className="text-sm text-muted-foreground">Run the scan and backtest to fill the dashboard. Results are saved in the database.</p>
        <Button onClick={onRun} disabled={running}>{running ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} Run now</Button>
      </div>
    )
  }
  const bt = result.backtest
  const m = bt.summary
  const pf = bt.portfolio
  const t = bt.trust
  const affordable = result.signals.filter((r) => r.qty > 0)

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat href="#/s/52w/signals" icon={LuRadar} label="New 52-week highs" value={result.signals.length}
          note={`on ${result.market_date || '—'} · ${affordable.length} affordable`} />
        <Stat href="#/s/52w/backtest?tab=trades" icon={LuWallet} label="Backtest net P&L" term="net_pnl" value={inr(pf.net_pnl)}
          valueClass={pf.net_pnl >= 0 ? 'text-success' : 'text-destructive'} note={`from ${inr(pf.starting_capital)} · ${pf.total_trades} trades`} />
        <Stat href="#/s/52w/backtest?tab=report" icon={LuChartLine} label="Annual return" term="cagr" value={pct(m.cagr_pct)}
          valueClass={m.cagr_pct >= m.benchmark_cagr_pct ? 'text-success' : 'text-destructive'}
          note={`buy & hold ${pct(m.benchmark_cagr_pct)} · max DD ${pct(m.max_drawdown_pct)}`} />
        <Stat href="#/s/52w/backtest?tab=trust" icon={LuShieldCheck} label="Trust score" term="trust_score" value={`${t.score}/100`} note={t.verdict} />
      </div>

      <Section title="Top buy candidates" actions={<Button variant="outline" size="sm" asChild><a href="#/s/52w/signals">Open scanner</a></Button>}>
        {affordable.length ? (
          <Table>
            <TableHeader><TableRow className="hover:bg-transparent">
              <TableHead>Stock</TableHead><TableHead className="text-right">Price</TableHead><TableHead className="text-right">Qty</TableHead>
              <TableHead className="text-right">StopLoss</TableHead><TableHead className="text-right">Target</TableHead>
            </TableRow></TableHeader>
            <TableBody>
              {affordable.slice(0, 5).map((r) => (
                <TableRow key={r.symbol}>
                  <TableCell><span className="font-medium">{r.symbol}</span> <span className="text-xs text-muted-foreground">{r.name}</span></TableCell>
                  <TableCell className="text-right tabular-nums">{num(r.price)}</TableCell>
                  <TableCell className="text-right tabular-nums">{r.qty}</TableCell>
                  <TableCell className="text-right tabular-nums text-destructive">{num(r.stop_loss)}</TableCell>
                  <TableCell className="text-right tabular-nums text-success">{num(r.target)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : <p className="text-sm text-muted-foreground">No affordable stock hit a new 52-week high on the last trading day.</p>}
      </Section>

      <Section title="Backtest equity vs buy & hold" term="buy_hold"><EquityChart curve={bt.equity_curve} /></Section>
    </div>
  )
}
