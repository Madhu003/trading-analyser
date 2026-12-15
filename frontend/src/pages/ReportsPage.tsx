import { useMemo, useState } from 'react'
import { LuDownload } from 'react-icons/lu'
import type { ReportGroup, ReportLedgerEntry, ReportRow } from '@/types/api'
import type { TradingMode } from '@/constants'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { cn } from '@/lib/utils'
import { useReports } from '../api/queries'
import DataTable from '../components/DataTable'
import Section from '../components/Section'
import Stat from '../components/Stat'
import Tabs from '../components/Tabs'
import { TradeList, type TradeRow } from '../components/TradeList'
import { href } from '../app/nav'
import { inr, istDate, istShort, num, pct, pnlInr, tone } from '../format'
import { period } from './BooksPage'

type Tab = 'ledger' | 'positions' | 'holdings' | 'pnl' | 'trades'
const ALL = 'all'

/** One record of the app, as a generic trade card (system, asset type and Manual / Auto are chips; the rest opens on tap). */
export function reportTradeRow(r: ReportRow): TradeRow {
  return {
    id: r.id, symbol: r.symbol, side: r.side, quantity: r.qty, entry: r.entry_price, now: r.exit_price, pnl: r.pnl,
    kind: r.asset_name, opened: r.opened_at, closedAt: r.closed_at, leverage: r.leverage, note: r.reason || undefined,
    tags: [r.system_name, r.source, ...(r.mode === 'paper' ? ['paper'] : [])],
    search: `${r.asset_name} ${r.source}`,
    details: [
      ['System', r.system_name], ['Asset type', r.asset_name], ['Placed', r.source === 'Auto' ? 'By an automation' : 'By hand'],
      ['Money', r.mode === 'paper' ? 'Paper (virtual)' : 'Real'], ['Invested', inr(r.invested)],
      ['Charges', r.charges ? inr(r.charges) : null], ['Why it closed', r.reason],
      ...Object.entries(r.detail || {}).filter(([, v]) => v != null && v !== '').map(([k, v]) => [k, String(v)] as [string, string]),
    ],
  }
}

/** Totals for the records on screen (so every filter changes them). */
export function summarise(rows: ReportRow[]) {
  const closed = rows.filter((r) => r.status === 'closed' && r.pnl != null)
  const wins = closed.filter((r) => (r.pnl as number) > 0)
  const group = (key: (r: ReportRow) => string): ReportGroup[] => {
    const g = new Map<string, ReportGroup>()
    for (const r of closed) {
      const k = key(r)
      const x = g.get(k) || { key: k, label: k, pnl: 0, trades: 0, wins: 0 }
      x.pnl += r.pnl as number; x.trades += 1; x.wins += (r.pnl as number) > 0 ? 1 : 0
      g.set(k, x)
    }
    return [...g.values()].sort((a, b) => a.key.localeCompare(b.key))
  }
  const gross = wins.reduce((a, r) => a + (r.pnl as number), 0)
  const loss = -closed.filter((r) => (r.pnl as number) <= 0).reduce((a, r) => a + (r.pnl as number), 0)
  return {
    pnl: closed.reduce((a, r) => a + (r.pnl as number), 0), trades: closed.length, wins: wins.length,
    winRate: closed.length ? (wins.length / closed.length) * 100 : null, factor: loss > 0 ? gross / loss : null,
    charges: closed.reduce((a, r) => a + (r.charges || 0), 0),
    open: rows.filter((r) => r.status === 'open'), invested: rows.filter((r) => r.status === 'open').reduce((a, r) => a + r.invested, 0),
    bySystem: group((r) => r.system_name), byAsset: group((r) => r.asset_name), bySource: group((r) => r.source),
    byMonth: group((r) => r.closed_day.slice(0, 7)),
  }
}

function Bars({ rows, empty = 'Nothing in this period.' }: { rows: ReportGroup[]; empty?: string }) {
  const max = Math.max(1, ...rows.map((r) => Math.abs(r.pnl)))
  if (!rows.length) return <p className="text-sm text-muted-foreground">{empty}</p>
  return (
    <ul className="space-y-2">
      {rows.map((r) => (
        <li key={r.key} className="grid grid-cols-[minmax(0,8rem)_1fr_auto] items-center gap-3 text-sm">
          <span className="truncate text-muted-foreground">{r.label} <span className="text-xs">({r.trades})</span></span>
          <div className="h-2 rounded-full bg-muted"><div className={cn('h-2 rounded-full', r.pnl >= 0 ? 'bg-success' : 'bg-destructive')} style={{ width: `${(Math.abs(r.pnl) / max) * 100}%` }} /></div>
          <span className={cn('w-24 text-right tabular-nums', tone(r.pnl))}>{pnlInr(r.pnl)}</span>
        </li>
      ))}
    </ul>
  )
}

function Filter({ value, onChange, all, options }: { value: string; onChange: (v: string) => void; all: string; options: [string, string][] }) {
  return (
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger className="w-full sm:w-44"><SelectValue /></SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>{all}</SelectItem>
        {options.map(([k, v]) => <SelectItem key={k} value={k}>{v}</SelectItem>)}
      </SelectContent>
    </Select>
  )
}

function ledgerCsv(rows: ReportLedgerEntry[]): string {
  const esc = (v: unknown) => (v == null ? '' : /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v))
  const cols: (keyof ReportLedgerEntry)[] = ['time', 'kind_name', 'system_name', 'asset_name', 'source', 'mode', 'symbol', 'side', 'qty', 'price', 'amount', 'note']
  return [cols.join(','), ...rows.map((r) => cols.map((c) => esc(r[c])).join(','))].join('\n')
}

/** Ledger, positions, holdings, P&L and trades from this app's own transactions on every system (not Upstox / Mudrex account data). */
export default function ReportsPage() {
  const [tab, setTab] = useState<Tab>('ledger')
  const [range, setRange] = useState<'month' | 'fy' | 'all'>('fy')
  const [mode, setMode] = useState<TradingMode>('live')
  const [system, setSystem] = useState(ALL)
  const [asset, setAsset] = useState(ALL)
  const [source, setSource] = useState(ALL)
  const [start, end] = useMemo(() => period(range), [range])
  const q = useReports(start, end, mode)

  const pick = <T extends { system: string; asset: string; source: string }>(rows: T[]) =>
    rows.filter((r) => (system === ALL || r.system === system) && (asset === ALL || r.asset === asset) && (source === ALL || r.source === source))
  const rows = useMemo(() => pick(q.data?.rows || []), [q.data, system, asset, source])      // eslint-disable-line react-hooks/exhaustive-deps
  const ledger = useMemo(() => pick(q.data?.ledger || []), [q.data, system, asset, source])  // eslint-disable-line react-hooks/exhaustive-deps
  const t = useMemo(() => summarise(rows), [rows])
  const trades = useMemo(() => rows.filter((r) => r.status === 'closed').map(reportTradeRow), [rows])
  const positions = useMemo(() => rows.filter((r) => r.status === 'open').map(reportTradeRow), [rows])
  const holdings = t.open.filter((r) => r.asset === 'equity' && r.system === '52w')
  const loading = q.isLoading ? 'Loading…' : q.error ? q.error.message : undefined

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Tabs value={range} onChange={setRange} items={[{ id: 'month', label: 'This month' }, { id: 'fy', label: 'This FY' }, { id: 'all', label: 'All time' }]} />
        <Tabs value={mode} onChange={setMode} items={[{ id: 'live', label: 'Real money' }, { id: 'paper', label: 'Paper' }]} />
      </div>
      <div className="grid gap-2 sm:grid-cols-3 sm:justify-start">
        <Filter value={system} onChange={setSystem} all="All systems" options={Object.entries(q.data?.systems || {})} />
        <Filter value={asset} onChange={setAsset} all="All asset types" options={Object.entries(q.data?.assets || {})} />
        <Filter value={source} onChange={setSource} all="Manual + Auto" options={[['Manual', 'Manual (by hand)'], ['Auto', 'Auto (automation)']]} />
      </div>

      <Section title="Reports" description={q.data?.note || 'Built only from transactions made in this app, across every system.'}>
        <div className="space-y-3">
          <Tabs value={tab} onChange={setTab} items={[
            { id: 'ledger', label: 'Ledger', count: ledger.length }, { id: 'positions', label: 'Positions', count: positions.length },
            { id: 'holdings', label: 'Holdings', count: holdings.length }, { id: 'pnl', label: 'P&L' }, { id: 'trades', label: 'Trades', count: trades.length },
          ]} />

          {tab === 'ledger' && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm text-muted-foreground">Every buy, sell, charge and money entry the app made, newest first. Futures (crypto) show margin used when opened and the P&L when closed.</p>
                <Button size="sm" variant="outline" disabled={!ledger.length} onClick={() => {
                  const a = document.createElement('a')
                  a.href = URL.createObjectURL(new Blob([ledgerCsv(ledger)], { type: 'text/csv' }))
                  a.download = `ledger-${istDate()}.csv`; a.click(); URL.revokeObjectURL(a.href)
                }}><LuDownload /> CSV</Button>
              </div>
              <DataTable rows={ledger} pageSize={15} initialSort={{ key: 'time', dir: 'desc' }} empty={loading || 'No transactions in this period.'} columns={[
                { key: 'time', label: 'When (IST)', align: 'left', render: (r) => istShort(r.time) },
                { key: 'kind_name', label: 'Type', align: 'left' },
                { key: 'symbol', label: 'Asset', align: 'left', render: (r) => <><span className="font-medium">{r.symbol || '—'}</span><div className="text-xs text-muted-foreground">{r.asset_name}</div></> },
                { key: 'system_name', label: 'System', align: 'left', render: (r) => <>{r.system_name}<div className="text-xs text-muted-foreground">{r.source}{r.mode === 'paper' ? ' · paper' : ''}</div></> },
                { key: 'qty', label: 'Qty', render: (r) => (r.qty == null ? '—' : num(r.qty)) },
                { key: 'price', label: 'Price', render: (r) => (r.price == null ? '—' : num(r.price)) },
                { key: 'amount', label: 'Amount', render: (r) => (r.amount == null ? '—' : <span className={tone(r.amount)}>{pnlInr(r.amount)}</span>) },
                { key: 'note', label: 'Note', align: 'left', sortable: false, render: (r) => <span className="text-xs text-muted-foreground">{r.note}</span> },
              ]} />
            </div>
          )}

          {tab === 'positions' && (
            <div className="space-y-2">
              <p className="text-sm text-muted-foreground">Everything the app opened that is still open, on every system. Live prices and P&L are on each system’s Dashboard. Tap a card for details.</p>
              <TradeList rows={positions} empty={loading || 'Nothing open.'} />
            </div>
          )}

          {tab === 'holdings' && (
            <div className="space-y-2">
              <p className="text-sm text-muted-foreground">Shares the app bought and holds overnight (52-week breakout), at the price it paid.</p>
              <DataTable rows={holdings} empty={loading || 'No holdings.'} columns={[
                { key: 'symbol', label: 'Stock', align: 'left', render: (r) => <span className="font-medium">{r.symbol}</span> },
                { key: 'qty', label: 'Qty' }, { key: 'entry_price', label: 'Bought at', render: (r) => num(r.entry_price) },
                { key: 'invested', label: 'Invested', render: (r) => inr(r.invested) },
                { key: 'opened_at', label: 'Bought (IST)', render: (r) => istShort(r.opened_at) },
                { key: 'source', label: 'Placed by', align: 'left', render: (r) => `${r.source}${r.mode === 'paper' ? ' · paper' : ''}` },
              ]} />
            </div>
          )}

          {tab === 'pnl' && (
            <div className="space-y-3">
              <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
                <Stat label="Realised P&L" value={pnlInr(t.pnl)} valueClass={tone(t.pnl)} note="closed trades, after charges" />
                <Stat label="Trades" value={t.trades} note={t.winRate != null ? `${pct(t.winRate).replace('+', '')} winners${t.factor != null ? ` · profit factor ${t.factor.toFixed(2)}` : ''}` : 'no closed trades'} />
                <Stat label="Charges" value={inr(t.charges)} note="estimated" />
                <Stat label="Open now" value={t.open.length} note={`${inr(t.invested)} in positions`} />
              </div>
              <div className="grid gap-4 lg:grid-cols-2">
                <div><h4 className="mb-2 text-sm font-medium">By system</h4><Bars rows={t.bySystem} /></div>
                <div><h4 className="mb-2 text-sm font-medium">By asset type</h4><Bars rows={t.byAsset} /></div>
                <div><h4 className="mb-2 text-sm font-medium">Manual vs Auto</h4><Bars rows={t.bySource} /></div>
                <div><h4 className="mb-2 text-sm font-medium">By month</h4><Bars rows={[...t.byMonth].reverse()} /></div>
              </div>
            </div>
          )}

          {tab === 'trades' && (
            <div className="space-y-2">
              <p className="text-sm text-muted-foreground">Every closed trade, newest first, with the system, asset type and whether it was by hand or automatic. Tap one for details.</p>
              <TradeList rows={trades} closed empty={loading || 'No closed trades in this period.'} />
            </div>
          )}
        </div>
      </Section>
      <p className="text-xs text-muted-foreground">Bank entries, charges you paid outside the app, or trades placed elsewhere: add them in <a className="underline" href={href('books')}>Books</a>.</p>
    </div>
  )
}
