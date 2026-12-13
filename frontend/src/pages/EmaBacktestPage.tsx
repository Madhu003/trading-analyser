import { useState } from 'react'
import type { EmaSettings, EmaSummary } from '@/types/api'
import type { Tone } from '../components/badges'
import { LuBan, LuChevronDown, LuChevronUp, LuLoaderCircle, LuPlay, LuRotateCcw } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { toast } from '@/lib/toast'
import { useMutation } from '@tanstack/react-query'
import { api } from '../api/client'
import { useEmaBacktest, useEmaLatest, useEmaScanBacktest } from '../api/queries'
import EmaChart from '../charts/EmaChart'
import EquityChart from '../charts/EquityChart'
import DataTable from '../components/DataTable'
import { SaveConfig } from '../components/SavedConfigs'
import { BacktestScanResult, useAllStocks } from '../components/EmaScan'
import { isAllKey } from '../components/StockPicker'
import EmaSettingsForm, { useEmaSettings } from '../components/EmaSettingsForm'
import Section from '../components/Section'
import Stat from '../components/Stat'
import { UpstoxError } from '../components/UpstoxConnect'
import StaleNotice from '../components/StaleNotice'
import { changedSettings } from '@/lib/settingsDiff'
import { cn } from '@/lib/utils'
import { ToneBadge } from '../components/badges'
import { dateTime, inr, num, pct, pnlInr, tone } from '../format'

const REASON_TONE: Record<string, Tone> = { 'Stop-loss': 'danger', Target: 'success', 'End-of-day square-off': 'warning' }

export default function EmaBacktestPage() {
  const { settings, update, reset, options, optionsError } = useEmaSettings()
  const latest = useEmaLatest()
  const bt = useEmaBacktest()
  const scan = useEmaScanBacktest()
  const cancel = useMutation({
    mutationFn: api.ema.cancelBacktest,
    onSuccess: (res) => toast.success(res.cancelled ? 'Cancelling the backtest…' : 'No backtest is running'),
    onError: (e) => toast.error('Couldn’t cancel', { description: e.message }),
  })
  const listStocks = useAllStocks().stocks
  const picked = settings?.stocks || []
  const stocks = settings && isAllKey(String(settings.instrument_key)) && !picked.length ? listStocks : picked
  const all = stocks.length > 1
  const [open, setOpen] = useState(!latest.data)
  const r = bt.data || latest.data

  const run = () => {
    if (!settings) return
    if (all) {
      const sid = toast.loading(`Backtesting ${stocks.length} stocks…`, { description: 'Downloading candles from Upstox the first time can take a few minutes.' })
      scan.mutate({ kind: 'backtest', settings: { ...settings, stocks: undefined }, stocks }, {
        onSuccess: (res) => toast.success('Backtest done', { id: sid, description: `${res.totals?.stocks} stocks · net ${pnlInr(res.totals?.net_pnl)}` }),
        onError: (e) => toast.error('Backtest failed', { id: sid, description: e.message }),
      })
      return
    }
    const id = toast.loading('Running EMA backtest…', { description: 'Downloading candles from Upstox the first time can take ~20 s.' })
    bt.mutate(settings, {
      onSuccess: (res) => toast.success('Backtest done', { id, description: `${res.summary.trades} trades · net ${pnlInr(res.summary.net_pnl)}` }),
      onError: (e) => toast.error('Backtest failed', { id, description: e.message }),
    })
  }

  if (optionsError) return <UpstoxError error={optionsError} />
  if (!settings) return <div className="flex justify-center p-8 text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>
  // only read inside the `r &&` blocks below
  const m = r?.summary as EmaSummary
  const rs = r?.settings as EmaSettings
  const changed = bt.isPending ? [] : changedSettings(settings, rs)

  return (
    <div className="space-y-4">
      <Section title="Backtest settings"
        description={`${all ? `${stocks.length} stocks` : settings.symbol} · ${settings.fast}/${settings.slow} EMA · ${settings.timeframe} · ${settings.mode === 'long_only' ? 'long only' : 'long + short'} · ${settings.sizing === 'fixed' ? `qty ${settings.quantity}` : `${settings.position_pct}% of ₹${Number(settings.capital).toLocaleString('en-IN')}`}`}
        actions={<>
          <Button size="sm" variant="ghost" onClick={() => setOpen((o) => !o)}>{open ? <LuChevronUp /> : <LuChevronDown />}<span className="hidden sm:inline">{open ? 'Hide' : 'Edit'}</span></Button>
          {(bt.isPending || scan.isPending) && <Button size="sm" variant="outline" onClick={() => cancel.mutate()} disabled={cancel.isPending}><LuBan /> Cancel</Button>}
          <Button size="sm" onClick={run} disabled={bt.isPending || scan.isPending}>{bt.isPending || scan.isPending ? <LuLoaderCircle className="animate-spin" /> : <LuPlay />} Run</Button>
        </>}>
        {open && (
          <div className="space-y-3">
            <EmaSettingsForm settings={settings} update={update} options={options} />
            <Button size="sm" variant="ghost" onClick={reset}><LuRotateCcw /> Reset to defaults</Button>
          </div>
        )}
      </Section>

      {[bt.error, scan.error].some((e) => e?.message.includes('already running')) && (
        <Alert>
          <AlertTitle>A backtest is still running</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center gap-2">
            An earlier run (maybe from a page you left) is still going on the server.
            <Button size="sm" variant="outline" onClick={() => cancel.mutate()} disabled={cancel.isPending}><LuBan /> Cancel it</Button>
            then press Run again in a few seconds.
          </AlertDescription>
        </Alert>
      )}
      {all && scan.error && !scan.error.message.includes('already running') && <UpstoxError error={scan.error} />}
      {all && scan.isPending && <div className="flex items-center justify-center gap-2 p-8 text-muted-foreground"><LuLoaderCircle className="size-5 animate-spin" /> Backtesting {stocks.length} stocks… this can take a few minutes the first time.</div>}
      {all && scan.data && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground">Happy with it? Save these settings and stocks to use them when you set up the Autopilot.</p>
            <SaveConfig build={() => {
              const d = scan.data, t = d?.totals
              if (!d || !t) return null
              return { settings: d.settings, stocks: d.rows.map((x) => ({ key: x.key, symbol: x.symbol })),
                results: { net_pnl: t.net_pnl, trades: t.trades, stocks: t.stocks, profitable: t.profitable, from: d.settings.backtest_start, to: d.settings.backtest_end } }
            }} />
          </div>
          <BacktestScanResult r={scan.data} />
        </>
      )}
      {all && !scan.data && !scan.isPending && (
        <div className="flex flex-col items-start gap-3 rounded-xl border border-dashed p-8">
          <p className="text-muted-foreground">Backtest every stock of the list with these settings. Each stock trades on its own capital.</p>
          <Button onClick={run}><LuPlay /> Run on {stocks.length} stocks</Button>
        </div>
      )}

      {!all && bt.error && !bt.error.message.includes('already running') && <UpstoxError error={bt.error} />}

      {!all && !r && !bt.isPending && (
        <div className="flex flex-col items-start gap-3 rounded-xl border border-dashed p-8">
          <p className="text-muted-foreground">No EMA backtest yet.</p>
          <Button onClick={run}><LuPlay /> Run backtest</Button>
        </div>
      )}

      {!all && r && (
        <StaleNotice changed={changed} onRun={run} running={bt.isPending}
          labels={{ instrument_key: 'instrument', symbol: 'instrument', fast: 'fast EMA', slow: 'slow EMA', mode: 'direction',
            stop_loss_pct: 'stop-loss', target_pct: 'target', cost_per_side_pct: 'costs', slippage_pct: 'slippage',
            backtest_start: 'from date', backtest_end: 'to date', intraday_squareoff: 'square-off', squareoff_time: 'square-off time',
            position_pct: '% of capital', lot_size: 'lot size', sizing: 'position size' }} />
      )}

      {!all && r && (
        <div className={cn('space-y-4 transition-opacity', (changed.length || bt.isPending) && 'opacity-50')}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground">Happy with it? Save these settings to use them when you set up the Autopilot.</p>
            <SaveConfig build={() => ({ settings: rs, stocks: [{ key: rs.instrument_key, symbol: rs.symbol }],
              results: { net_pnl: m.net_pnl, return_pct: m.return_pct, win_rate_pct: m.win_rate_pct, trades: m.trades, profit_factor: m.profit_factor,
                max_drawdown_pct: m.max_drawdown_pct, benchmark_return_pct: m.benchmark_return_pct, from: m.first_bar, to: m.last_bar, run_at: r.run_at } })} />
          </div>
          <p className="text-xs text-muted-foreground">
            {rs.symbol} · {rs.fast}/{rs.slow} EMA on {rs.timeframe} candles · {m.first_bar.replace('T', ' ')} → {m.last_bar.replace('T', ' ')} ·
            {' '}{m.bars.toLocaleString('en-IN')} candles · run {dateTime(r.run_at)} IST
          </p>
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <Stat label="Net P&L (after costs)" value={pnlInr(m.net_pnl)} valueClass={tone(m.net_pnl)}
              note={`${pct(m.return_pct)} on ${inr(rs.capital)} · buy & hold ${pct(m.benchmark_return_pct)}`} />
            <Stat label="Win rate" value={m.win_rate_pct == null ? '—' : `${num(m.win_rate_pct)}%`} note={`${m.wins} wins · ${m.losses} losses · ${m.trades} trades`} />
            <Stat label="Profit factor" value={m.profit_factor ?? '—'} valueClass={(m.profit_factor ?? 0) >= 1 ? 'text-success' : 'text-destructive'}
              note={`expectancy ${inr(m.expectancy)} / trade`} />
            <Stat label="Max drawdown" value={pct(m.max_drawdown_pct)} valueClass="text-destructive"
              note={`buy & hold ${pct(m.benchmark_max_drawdown_pct)} · worst losing streak ${m.max_losing_streak}`} />
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <Section title="Breakdown" className="lg:col-span-1">
              <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                <dt className="text-muted-foreground">Gross P&L</dt><dd className={`text-right tabular-nums ${tone(m.gross_pnl)}`}>{pnlInr(m.gross_pnl)}</dd>
                <dt className="text-muted-foreground">Costs paid</dt><dd className="text-right tabular-nums text-destructive">{inr(-m.charges)}</dd>
                <dt className="text-muted-foreground">Avg win</dt><dd className="text-right tabular-nums text-success">{inr(m.avg_win)}</dd>
                <dt className="text-muted-foreground">Avg loss</dt><dd className="text-right tabular-nums text-destructive">{inr(m.avg_loss)}</dd>
                <dt className="text-muted-foreground">Largest win</dt><dd className="text-right tabular-nums">{inr(m.largest_win)}</dd>
                <dt className="text-muted-foreground">Largest loss</dt><dd className="text-right tabular-nums">{inr(m.largest_loss)}</dd>
                <dt className="text-muted-foreground">Avg points / trade</dt><dd className="text-right tabular-nums">{num(m.avg_points)}</dd>
                <dt className="text-muted-foreground">Avg quantity</dt><dd className="text-right tabular-nums">{num(m.avg_qty)}{m.skipped_entries ? ` · ${m.skipped_entries} skipped (no money)` : ''}</dd>
                <dt className="text-muted-foreground">Sharpe (daily)</dt><dd className="text-right tabular-nums">{m.sharpe ?? '—'}</dd>
                <dt className="text-muted-foreground">CAGR</dt><dd className="text-right tabular-nums">{pct(m.cagr_pct)}</dd>
                <dt className="text-muted-foreground">Long trades</dt>
                <dd className={`text-right tabular-nums ${tone(m.long.net_pnl)}`}>{m.long.trades} · {pnlInr(m.long.net_pnl)}</dd>
                <dt className="text-muted-foreground">Short trades</dt>
                <dd className={`text-right tabular-nums ${tone(m.short.net_pnl)}`}>{m.short.trades} · {pnlInr(m.short.net_pnl)}</dd>
              </dl>
              <div className="mt-4 flex flex-wrap gap-1.5">
                {Object.entries(m.exit_reasons).map(([k, v]) => <ToneBadge key={k} tone={REASON_TONE[k] || 'muted'}>{k}: {v}</ToneBadge>)}
              </div>
              {r.open_trade && (
                <p className="mt-4 text-xs text-muted-foreground">
                  Still open: {r.open_trade.side} from {r.open_trade.entry_time.replace('T', ' ')} at {num(r.open_trade.entry_price)} ·
                  unrealised <span className={tone(r.open_trade.unrealised_pnl)}>{pnlInr(r.open_trade.unrealised_pnl)}</span>
                </p>
              )}
            </Section>
            <Section title="Equity vs buy & hold (same quantity)" className="lg:col-span-2">
              <EquityChart curve={r.equity_curve} height="h-[340px]" />
            </Section>
          </div>

          <Section title="Trades on the chart" description="Arrows = entries (L long, S short); dots = exits (green profit, red loss). Showing the last 600 candles.">
            <EmaChart candles={r.candles} trades={r.trades} fast={rs.fast} slow={rs.slow} />
          </Section>

          <Section title={`All trades (${r.trades.length})`}>
            <DataTable rows={r.trades} pageSize={20} initialSort={{ key: 'entry_time', dir: 'desc' }} columns={[
              { key: 'side', label: 'Side', align: 'left', render: (t) => <ToneBadge tone={t.side === 'LONG' ? 'success' : 'danger'}>{t.side}</ToneBadge> },
              { key: 'entry_time', label: 'Entry', align: 'left', render: (t) => t.entry_time.replace('T', ' ') },
              { key: 'entry_price', label: 'Entry price', render: (t) => num(t.entry_price) },
              { key: 'exit_time', label: 'Exit', align: 'left', render: (t) => t.exit_time.replace('T', ' ') },
              { key: 'exit_price', label: 'Exit price', render: (t) => num(t.exit_price) },
              { key: 'points', label: 'Points', render: (t) => <span className={tone(t.points)}>{num(t.points)}</span> },
              { key: 'charges', label: 'Costs', render: (t) => inr(t.charges) },
              { key: 'net_pnl', label: 'Net P&L', render: (t) => <span className={tone(t.net_pnl)}>{pnlInr(t.net_pnl)}</span> },
              { key: 'bars', label: 'Candles' },
              { key: 'exit_reason', label: 'Exit', align: 'left', render: (t) => <ToneBadge tone={REASON_TONE[t.exit_reason] || 'muted'}>{t.exit_reason}</ToneBadge> },
            ]} />
          </Section>

          <Alert>
            <AlertTitle>How to read this</AlertTitle>
            <AlertDescription>
              Trades are simulated on the {rs.symbol} price itself, entering at the open of the candle after a crossover, with
              {rs.sizing === 'fixed' ? ` a fixed ${rs.quantity} units per trade (capital only changes the % figures).`
                : ` ${rs.position_pct}% of the current equity per trade, so the ₹ P&L grows with capital and compounds.`} The video trades the signal with NIFTY options. An option moves less than the index
              (delta about 0.5) and loses time value every day, so option-buying results would be smaller than this and hurt more by sideways markets.
            </AlertDescription>
          </Alert>
        </div>
      )}
    </div>
  )
}
