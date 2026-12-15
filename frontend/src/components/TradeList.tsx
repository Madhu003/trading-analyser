import { useMemo, useState, type ReactNode } from 'react'
import { cn } from '@/lib/utils'
import { NoMatch, distinctFacet, useCardFilter, type Facet } from './CardFilter'
import Section from './Section'
import TradeCard from './TradeCard'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/responsive-dialog'
import { inr, istStamp, pnlInr, price, tone } from '../format'

/** One position of any system, normalised for TradeList. */
export interface TradeRow {
  id: string | number
  symbol: string
  name?: string
  side?: 'LONG' | 'SHORT'
  quantity: number | string
  entry?: number | null
  now?: number | null
  live?: boolean
  pnl?: number | null
  stop?: string | number | null
  target?: string | number | null
  leverage?: string | number | null
  note?: string
  /** chips on line 1 (also the "Source" filter), e.g. ['Autopilot'] or ['By hand', 'paper'] */
  tags?: string[]
  /** what it is, for the "Type" filter: Shares, Option CE, Futures … */
  kind?: string
  action?: ReactNode
  /** when it was opened / closed (ISO; a zone-less stamp is IST) */
  opened?: string | null
  closedAt?: string | null
  /** everything the card has no room for, shown when it is tapped: [label, value] */
  details?: [string, ReactNode][]
  /** who placed it: by hand or by an automation. Lists keep the two apart. */
  source?: 'manual' | 'auto'
  /** extra words the search box should find */
  search?: string
}

const profitOf = (v: number | null | undefined) => (v == null || Number.isNaN(v) ? null : v > 0 ? 'profit' : v < 0 ? 'loss' : 'flat')
const TAG_CLASS: Record<string, string> = {
  paper: 'border-warning/50 text-warning', 'real money': 'border-destructive/50 text-destructive',
  holding: 'border-success/50 text-success', 'buy pending': 'border-warning/50 text-warning', selling: 'border-warning/50 text-warning',
  failed: 'border-destructive/50 text-destructive',
}

const has = (v: unknown) => v != null && v !== '' && v !== 0

/** Every field of one position, for the details dialog: what the card shows plus whatever it had no room for. */
function detailRows(p: TradeRow): [string, ReactNode][] {
  const invested = p.entry != null ? Number(p.quantity) * p.entry : null
  const out: [string, ReactNode][] = [
    ['Side', p.side], ['Type', p.kind], ['Quantity', Number(p.quantity)],
    ['Entry price', p.entry != null ? price(p.entry) : null],
    [p.closedAt ? 'Exit price' : 'Latest price', p.now != null ? price(p.now) : null],
    ['Invested', invested != null && !Number.isNaN(invested) ? inr(invested) : null],
    ['Stop-loss', has(p.stop) ? price(p.stop) : null], ['Target', has(p.target) ? price(p.target) : null],
    ['Leverage', p.leverage && String(p.leverage) !== '1' ? `${p.leverage}x` : null],
    ['Opened', p.opened ? istStamp(p.opened) : null], ['Closed', p.closedAt ? istStamp(p.closedAt) : null],
    ...(p.details || []), ['Note', p.note],
  ]
  return out.filter(([, v]) => v != null && v !== '' && v !== false)
}

/** One TradeRow as a card (used by the lists, and anywhere a single position is shown). Tap it for every detail. */
export function TradeRowCard({ p }: { p: TradeRow }) {
  const [open, setOpen] = useState(false)
  const tags = p.tags?.map((t) => <span key={t} className={cn('rounded-full border px-1.5 py-0 text-[11px] font-medium', TAG_CLASS[t] || 'text-muted-foreground')}>{t}</span>)
  return (
    <>
      <TradeCard side={p.side} symbol={p.symbol} name={p.name} quantity={p.quantity} entry={p.entry} now={p.now} live={p.live}
        pnl={p.pnl} stop={p.stop} target={p.target} leverage={p.leverage} note={p.note} action={p.action} opened={p.opened}
        tags={tags} onOpen={() => setOpen(true)} />
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle className="flex flex-wrap items-center gap-2">{p.symbol} {tags}</DialogTitle>
            <DialogDescription>{p.name || p.kind || 'Position details'}</DialogDescription>
          </DialogHeader>
          <div className="flex items-center justify-between rounded-lg bg-muted/50 px-3 py-2">
            <span className="text-sm text-muted-foreground">P&amp;L</span>
            <b className={cn('text-lg tabular-nums', tone(p.pnl ?? 0))}>{pnlInr(p.pnl)}</b>
          </div>
          <dl className="max-h-[50svh] divide-y overflow-y-auto text-sm">
            {detailRows(p).map(([k, v]) => (
              <div key={k} className="flex items-start justify-between gap-4 py-1.5">
                <dt className="shrink-0 text-muted-foreground">{k}</dt>
                <dd className="min-w-0 break-words text-right tabular-nums">{v}</dd>
              </div>
            ))}
          </dl>
          {p.action && <div className="flex justify-end" onClick={() => setOpen(false)}>{p.action}</div>}
        </DialogContent>
      </Dialog>
    </>
  )
}

/** Positions of any system as 3-line cards with search, chip filters and a total-P&L row. */
export function TradeList({ rows, closed, empty, symbolLabel = (v) => v }: {
  rows: TradeRow[]; closed?: boolean; empty?: string; symbolLabel?: (v: string) => string
}) {
  const facets = useMemo<Facet<TradeRow>[]>(() => [
    { key: 'side', label: 'Side', get: (p) => p.side, options: [{ value: 'LONG', label: 'LONG' }, { value: 'SHORT', label: 'SHORT' }] },
    { key: 'pnl', label: 'P&L', get: (p) => profitOf(p.pnl), options: [{ value: 'profit', label: 'In profit' }, { value: 'loss', label: 'In loss' }] },
    distinctFacet('kind', 'Type', rows, (p) => p.kind),
    { key: 'source', label: 'Source', get: (p) => p.tags || [], options: [...new Set(rows.flatMap((p) => p.tags || []))].sort().map((v) => ({ value: v, label: v })) },
    distinctFacet('symbol', 'Stock', rows, (p) => p.symbol, 12, symbolLabel),
  ], [rows, symbolLabel])
  const { shown, bar } = useCardFilter(rows, facets, (p) => `${p.symbol} ${p.name || ''} ${p.side || ''} ${p.kind || ''} ${(p.tags || []).join(' ')} ${p.note || ''} ${p.search || ''}`, 'Search symbol, type or source')
  if (!rows.length) return <p className="text-sm text-muted-foreground">{empty || (closed ? 'No closed trades yet.' : 'No open positions.')}</p>
  const vals = shown.map((p) => p.pnl).filter((v): v is number => v != null && !Number.isNaN(v))
  const total = vals.reduce((a, b) => a + b, 0)
  const wins = vals.filter((v) => v > 0).length
  return (
    <div className="space-y-2">
      {bar}
      {!shown.length && <NoMatch />}
      {!!vals.length && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-muted/50 px-3 py-2 text-sm">
          <span className="text-muted-foreground">{closed ? 'Total P&L' : 'Open P&L'} · {shown.length} {closed ? 'trades' : 'positions'}{closed && ` · ${wins} won, ${vals.length - wins} lost`}</span>
          <b className={cn('tabular-nums', tone(total))}>{pnlInr(total)}</b>
        </div>
      )}
      <div className="max-h-[28rem] space-y-2 overflow-y-auto overscroll-contain pr-1 [scrollbar-gutter:stable]">
        {shown.map((p) => <TradeRowCard key={p.id} p={p} />)}
      </div>
    </div>
  )
}

const SOURCES = [['manual', 'By hand'], ['auto', 'Automated']] as const

/** "Open positions" and "Closed positions", the same on every system's Dashboard. Rows that say who placed them
 *  (`source`) are kept in separate cards: By hand and Automated are never mixed in one list. */
export function TradeSections({ open, closed, openText, closedText, actions, ...rest }: {
  open: TradeRow[]; closed: TradeRow[]; openText?: ReactNode; closedText?: ReactNode; actions?: ReactNode
  empty?: string; symbolLabel?: (v: string) => string
}) {
  const split = [...open, ...closed].some((r) => r.source)
  if (!split) {
    return (
      <>
        <Section title="Open positions" description={openText || 'Everything open now, with live price and P&L.'} actions={actions}>
          <TradeList rows={open} empty={rest.empty} symbolLabel={rest.symbolLabel} />
        </Section>
        <Section title="Closed positions" description={closedText || 'Closed trades, newest first.'}>
          <TradeList rows={closed} closed symbolLabel={rest.symbolLabel} />
        </Section>
      </>
    )
  }
  return (
    <>
      {SOURCES.map(([src, label], i) => (
        <Section key={`open-${src}`} title={`Open positions · ${label}`} actions={i === 0 ? actions : undefined}
          description={i === 0 ? openText || 'Everything open now, with live price and P&L.' : undefined}>
          <TradeList rows={open.filter((r) => r.source === src)} empty={src === 'manual' ? 'Nothing open that you bought by hand.' : 'Nothing open from the automation.'} symbolLabel={rest.symbolLabel} />
        </Section>
      ))}
      {SOURCES.map(([src, label]) => (
        <Section key={`closed-${src}`} title={`Closed positions · ${label}`} defaultOpen={src === 'auto' ? !!closed.some((r) => r.source === 'auto') : !!closed.some((r) => r.source === 'manual')}>
          <TradeList rows={closed.filter((r) => r.source === src)} closed symbolLabel={rest.symbolLabel}
            empty={src === 'manual' ? 'No closed trades bought by hand.' : 'No closed trades from the automation.'} />
        </Section>
      ))}
    </>
  )
}
