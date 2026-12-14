import { useMemo, type ComponentType } from 'react'
import { LuActivity, LuBan, LuCircleCheck, LuCircleX, LuPlay, LuSend, LuSkipForward, LuSquare, LuTrendingDown, LuTrendingUp, LuTriangleAlert, LuZap } from 'react-icons/lu'
import { cn } from '@/lib/utils'
import { NoMatch, distinctFacet, useCardFilter, type Facet } from './CardFilter'
import { ToneBadge, type Tone } from './badges'
import { istShort } from '../format'

export type FeedKind = 'opened' | 'closed' | 'skipped' | 'signal' | 'check' | 'order' | 'started' | 'stopped' | 'warn' | 'error'

export const FEED_KINDS: Record<FeedKind, { label: string; icon: ComponentType<{ className?: string }>; tone: Tone }> = {
  opened: { label: 'Opened', icon: LuCircleCheck, tone: 'success' },
  closed: { label: 'Closed', icon: LuCircleX, tone: 'warning' },
  skipped: { label: 'Skipped', icon: LuSkipForward, tone: 'muted' },
  signal: { label: 'Signal', icon: LuZap, tone: 'success' },
  check: { label: 'Checked', icon: LuActivity, tone: 'muted' },
  order: { label: 'Order', icon: LuSend, tone: 'warning' },
  started: { label: 'Started', icon: LuPlay, tone: 'success' },
  stopped: { label: 'Stopped', icon: LuSquare, tone: 'warning' },
  warn: { label: 'Warning', icon: LuTriangleAlert, tone: 'warning' },
  error: { label: 'Error', icon: LuBan, tone: 'danger' },
}
const BORDER: Record<Tone, string> = { success: 'border-l-success', warning: 'border-l-warning', danger: 'border-l-destructive', muted: 'border-l-border' }

/** One log entry of any system, ready to draw. */
export interface FeedItem {
  id: string | number
  /** ISO time */
  time: string
  kind: FeedKind
  symbol?: string | null
  text: string
  side?: 'LONG' | 'SHORT'
  /** paper / dry run, or real money (only set for orders and trades) */
  mode?: 'dry' | 'real'
  /** extra chips: trend, crossover, P&L … */
  chips?: { label: string; tone: Tone }[]
}

/** Reads a plain log line + level (the server sends text) into a FeedItem — shared by the stock systems. */
export function feedFromText(e: { id: string | number; time: string; level?: string; symbol?: string | null; message: string }, mode?: 'paper' | 'live'): FeedItem {
  const m = e.message
  let kind: FeedKind = 'check'
  if (e.level === 'error') kind = 'error'
  else if (/skipp|not opening|no new entr|already (hold|open)|limit reached/i.test(m)) kind = 'skipped'
  else if (/(plan|autopilot) (started|armed)|started/i.test(m) && !/stop/i.test(m)) kind = 'started'
  else if (/(plan )?stopped|ended|squared? off|square-off/i.test(m)) kind = 'stopped'
  else if (/sold|exit|closed|stop-loss hit|target hit|SL hit|TGT hit/i.test(m)) kind = 'closed'
  else if (/bought|buy filled|opened|entered/i.test(m)) kind = 'opened'
  else if (/placing|placed|order/i.test(m)) kind = 'order'
  else if (e.level === 'warn') kind = 'warn'
  else if (e.level === 'trade') kind = 'opened'
  else if (/crossover|signal/i.test(m)) kind = 'signal'
  const side = /\b(LONG|SHORT)\b/.exec(m)?.[1] as 'LONG' | 'SHORT' | undefined ?? (/\b(bullish|bought|buy)\b/i.test(m) ? 'LONG' : undefined)
  const pnl = /P&L\s*[:₹]?\s*(-?₹?[\d,.]+)/i.exec(m)?.[1]?.replace('₹', '')
  const chips: FeedItem['chips'] = []
  if (pnl) chips.push({ label: `P&L ${pnl.startsWith('-') ? '-' : '+'}₹${pnl.replace('-', '')}`, tone: pnl.startsWith('-') ? 'danger' : 'success' })
  return { id: e.id, time: e.time, kind, symbol: e.symbol, text: m, side, chips,
    mode: ['opened', 'closed', 'order'].includes(kind) && mode ? (mode === 'paper' ? 'dry' : 'real') : undefined }
}

export function FeedCard({ it, symbolLabel }: { it: FeedItem; symbolLabel: (v: string) => string }) {
  const k = FEED_KINDS[it.kind]
  const Icon = k.icon
  return (
    <li className={cn('space-y-1 rounded-lg border border-l-4 p-2.5 text-sm', BORDER[k.tone])}>
      <div className="flex items-center justify-between gap-2">
        <span className="flex min-w-0 flex-wrap items-center gap-1.5">
          <ToneBadge tone={k.tone}><Icon className="size-3" />{k.label}</ToneBadge>
          {it.symbol && <b className="truncate">{symbolLabel(it.symbol)}</b>}
        </span>
        <span className="shrink-0 text-xs tabular-nums text-muted-foreground">{istShort(it.time)}</span>
      </div>
      <p className={cn('break-words', it.kind === 'error' ? 'text-destructive' : it.kind === 'check' ? 'text-muted-foreground' : '')}>{it.text}</p>
      <div className="flex min-h-5 flex-wrap items-center gap-1.5 text-xs">
        {it.side && <ToneBadge tone={it.side === 'LONG' ? 'success' : 'danger'}>
          {it.side === 'LONG' ? <LuTrendingUp className="size-3" /> : <LuTrendingDown className="size-3" />}{it.side}</ToneBadge>}
        {it.mode === 'dry' ? <ToneBadge tone="warning">paper</ToneBadge> : it.mode === 'real' && <ToneBadge tone="danger">real money</ToneBadge>}
        {it.chips?.map((c) => <ToneBadge key={c.label} tone={c.tone}>{c.label}</ToneBadge>)}
      </div>
    </li>
  )
}

/** The activity log of any system: type / side / mode / symbol filters, free-text search, newest first. */
export function ActivityFeed({ items, empty = 'Nothing yet.', placeholder = 'Search the log, e.g. a symbol or skipped', symbolLabel = (v) => v, maxH = 'max-h-[32rem]' }: {
  items: FeedItem[]; empty?: string; placeholder?: string; symbolLabel?: (v: string) => string; maxH?: string
}) {
  const facets = useMemo<Facet<FeedItem>[]>(() => [
    { key: 'kind', label: 'Type', get: (i) => i.kind, options: (Object.keys(FEED_KINDS) as FeedKind[]).map((k) => ({ value: k, label: FEED_KINDS[k].label })) },
    { key: 'side', label: 'Side', get: (i) => i.side, options: [{ value: 'LONG', label: 'LONG' }, { value: 'SHORT', label: 'SHORT' }] },
    { key: 'mode', label: 'Mode', get: (i) => i.mode === 'dry' ? 'dry' : i.mode === 'real' ? 'real' : null, options: [{ value: 'dry', label: 'Paper' }, { value: 'real', label: 'Real money' }] },
    distinctFacet('symbol', 'Stock', items, (i) => i.symbol, 12, symbolLabel),
  ], [items, symbolLabel])
  const { shown, bar } = useCardFilter(items, facets, (i) => `${i.symbol || ''} ${i.text} ${istShort(i.time)}`, placeholder)
  if (!items.length) return <p className="text-sm text-muted-foreground">{empty}</p>
  return (
    <div className="space-y-2">
      {bar}
      <p className="text-xs text-muted-foreground">{shown.length} entries, newest first — scroll for more</p>
      {!shown.length && <NoMatch />}
      <ul className={cn(maxH, 'space-y-2 overflow-y-auto overscroll-contain rounded-lg border p-2 [scrollbar-gutter:stable]')}>
        {shown.map((it) => <FeedCard key={it.id} it={it} symbolLabel={symbolLabel} />)}
      </ul>
    </div>
  )
}
