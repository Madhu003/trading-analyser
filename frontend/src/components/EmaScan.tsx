import { LuLoaderCircle } from 'react-icons/lu'
import type { EmaScanResult, EmaScanRow, EmaSettingsForm, EmaSignalRequest } from '@/types/api'
import { useEmaScanSignals } from '../api/queries'
import DataTable, { type Column } from './DataTable'
import Section from './Section'
import Stat from './Stat'
import { UpstoxError } from './UpstoxConnect'
import { ToneBadge } from './badges'
import { useListChoice, useListInstruments } from './StockPicker'
import { istShort, num, pct, pnlInr, price, tone } from '../format'

/** The stocks of the list picked in the Stock dropdown ("All … stocks"). */
export function useAllStocks() {
  const [list] = useListChoice()
  const { items, loading, error } = useListInstruments(list)
  return { stocks: items.map((x) => ({ key: x.key, symbol: x.symbol })), loading, error }
}

const SIGNAL_KEYS = ['timeframe', 'fast', 'slow', 'mode'] as const

const SIGNAL_COLS: Column<EmaScanRow>[] = [
  { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <span className="font-medium">{r.symbol}</span> },
  { key: 'action', label: 'Signal', align: 'left', sortValue: (r) => (r.error ? '' : r.trend),
    render: (r) => r.error ? <span className="text-xs text-muted-foreground" title={r.error}>no data</span>
      : <span className="flex flex-wrap items-center gap-1.5"><ToneBadge tone={r.trend === 'bullish' ? 'success' : 'danger'}>{r.trend === 'bullish' ? 'Bullish' : 'Bearish'}</ToneBadge>
        {r.fresh_cross && <ToneBadge tone="warning">new cross</ToneBadge>}</span> },
  { key: 'last_price', label: 'Price', render: (r) => (r.last_price == null ? '—' : price(r.last_price)) },
  { key: 'gap_pct', label: 'EMA gap', render: (r) => (r.gap_pct == null ? '—' : <span className={tone(r.gap_pct)}>{pct(r.gap_pct)}</span>) },
  { key: 'bar_time', label: 'Candle', render: (r) => (r.bar_time ? istShort(r.bar_time) : '—') },
]

/** Today page: the signal of every stock in the list, newest crossovers first. */
export function SignalScan({ settings }: { settings: EmaSettingsForm }) {
  const { stocks, loading, error } = useAllStocks()
  const req = stocks.length ? { kind: 'signal' as const, settings: Object.fromEntries(SIGNAL_KEYS.map((k) => [k, settings[k]])) as unknown as EmaSignalRequest, stocks } : null
  const q = useEmaScanSignals(req)
  const rows = [...(q.data?.rows || [])].sort((a, b) => Number(!!b.fresh_cross) - Number(!!a.fresh_cross))
  const bull = rows.filter((r) => r.trend === 'bullish').length
  const bear = rows.filter((r) => r.trend === 'bearish').length
  return (
    <Section title={`${settings.fast}/${settings.slow} EMA signals — ${stocks.length} stocks`}
      description="Every stock of the list on its last closed candle. Refreshes every 5 minutes. Pick one stock to trade it.">
      {(error || q.error) && <UpstoxError error={(error || q.error) as Error} />}
      {(loading || q.isLoading) && <div className="flex items-center justify-center gap-2 p-8 text-muted-foreground"><LuLoaderCircle className="size-5 animate-spin" /> Checking {stocks.length || ''} stocks…</div>}
      {q.data && (
        <div className="space-y-3">
          <div className="grid grid-cols-3 gap-3">
            <Stat label="Bullish" value={String(bull)} valueClass="text-success" />
            <Stat label="Bearish" value={String(bear)} valueClass="text-destructive" />
            <Stat label="New crosses" value={String(rows.filter((r) => r.fresh_cross).length)} note={q.data.failed ? `${q.data.failed} without data` : undefined} />
          </div>
          <DataTable columns={SIGNAL_COLS} rows={rows} pageSize={25} initialSort={{ key: 'action' }} />
        </div>
      )}
    </Section>
  )
}

const BT_COLS: Column<EmaScanRow>[] = [
  { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <span className="font-medium">{r.symbol}</span> },
  { key: 'net_pnl', label: 'Net P&L', render: (r) => (r.error ? <span className="text-xs text-muted-foreground" title={r.error}>no data</span> : <span className={tone(r.net_pnl ?? 0)}>{pnlInr(r.net_pnl)}</span>) },
  { key: 'return_pct', label: 'Return', render: (r) => (r.return_pct == null ? '—' : <span className={tone(r.return_pct)}>{pct(r.return_pct)}</span>) },
  { key: 'trades', label: 'Trades', render: (r) => r.trades ?? '—' },
  { key: 'win_rate_pct', label: 'Win rate', render: (r) => (r.win_rate_pct == null ? '—' : `${num(r.win_rate_pct)}%`) },
  { key: 'profit_factor', label: 'Profit factor', render: (r) => r.profit_factor ?? '—' },
  { key: 'max_drawdown_pct', label: 'Max drawdown', render: (r) => (r.max_drawdown_pct == null ? '—' : <span className="text-destructive">{pct(r.max_drawdown_pct)}</span>) },
  { key: 'benchmark_return_pct', label: 'Buy & hold', render: (r) => (r.benchmark_return_pct == null ? '—' : pct(r.benchmark_return_pct)) },
]

/** Backtest page: one row per stock, each run on its own capital. */
export function BacktestScanResult({ r }: { r: EmaScanResult }) {
  const t = r.totals
  return (
    <div className="space-y-3">
      {t && (
        <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
          <Stat label="Total net P&L" value={pnlInr(t.net_pnl)} valueClass={tone(t.net_pnl)} note="sum over stocks, each with its own capital" />
          <Stat label="Stocks in profit" value={`${t.profitable} / ${t.stocks}`} note={r.failed ? `${r.failed} without data` : undefined} />
          <Stat label="Trades" value={t.trades.toLocaleString('en-IN')} />
          <Stat label="Average per stock" value={pnlInr(t.stocks ? t.net_pnl / t.stocks : 0)} valueClass={tone(t.net_pnl)} />
        </div>
      )}
      <DataTable columns={BT_COLS} rows={r.rows} pageSize={25} initialSort={{ key: 'net_pnl', dir: 'desc' }} />
    </div>
  )
}
