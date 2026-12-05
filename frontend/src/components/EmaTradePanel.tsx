import { useState, type ReactNode } from 'react'
import type { OptionOrderRequest } from '../api/queries'
import type { EmaSettingsForm, EmaSignal, OptionPosition } from '@/types/api'
import type { OptionType, Product } from '@/constants'
import type { Tone } from './badges'
import { LuArrowDownRight, LuArrowUpRight, LuLogOut, LuShoppingCart } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { cn } from '@/lib/utils'
import { useOptionPositions } from '../api/queries'
import OptionOrderDialog from './OptionOrderDialog'
import Section from './Section'
import { ToneBadge } from './badges'
import { dateTime, inr, num, tone } from '../format'

const STATUS_TONE: Record<string, Tone> = { PENDING: 'warning', OPEN: 'success', EXITING: 'warning', CLOSED: 'muted', CANCELLED: 'muted', FAILED: 'danger' }
const STORE = 'ema-option-prefs'

function Pick({ label, value, onChange, items }: { label: ReactNode; value: string | number; onChange: (v: string) => void; items: [string | number, string][] }) {
  return (
    <div className="grid gap-1.5">
      <Label className="text-xs text-muted-foreground">{label}</Label>
      <Select value={String(value)} onValueChange={onChange}>
        <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
        <SelectContent>{items.map(([v, l]) => <SelectItem key={v} value={String(v)}>{l}</SelectItem>)}</SelectContent>
      </Select>
    </div>
  )
}

/** Trade the current EMA signal with NIFTY options: bullish -> buy a call (CE), bearish -> buy a put (PE). */
/** Option choices kept in this browser. */
interface OptionPrefs { lots: number; expiry: 'nearest' | 'next'; offset: number; product: Product; option_type: OptionType | 'auto' }
const DEFAULT_PREFS: OptionPrefs = { lots: 1, expiry: 'nearest', offset: 0, product: 'I', option_type: 'auto' }

export default function EmaTradePanel({ signal, settings }: { signal: EmaSignal; settings: EmaSettingsForm }) {
  const q = useOptionPositions()
  const [prefs, setPrefs] = useState<OptionPrefs>(() => {
    try { return { ...DEFAULT_PREFS, ...JSON.parse(localStorage.getItem(STORE) || '{}') } } catch { return DEFAULT_PREFS }
  })
  const [order, setOrder] = useState<OptionOrderRequest | null>(null)
  const set = (k: keyof OptionPrefs) => (v: string) => setPrefs((p) => { const n = { ...p, [k]: ['lots', 'offset'].includes(k) ? Number(v) : v }; localStorage.setItem(STORE, JSON.stringify(n)); return n })

  const isIndex = String(settings.instrument_key).startsWith('NSE_INDEX')
  const bull = signal.trend === 'bullish'
  const type = prefs.option_type === 'auto' ? (bull ? 'CE' : 'PE') : prefs.option_type
  const rows = q.data?.positions || []
  const open = rows.filter((p) => ['PENDING', 'OPEN', 'EXITING'].includes(p.status))
  const history = rows.filter((p) => !['PENDING', 'OPEN', 'EXITING'].includes(p.status)).slice(0, 10)
  const maxLots = q.data?.limits?.max_option_lots || 2
  const signalAgainst = (p: OptionPosition) => p.status === 'OPEN' && ((p.option_type === 'CE' && !bull) || (p.option_type === 'PE' && bull))

  const buy = () => setOrder({ body: {
    settings: { instrument_key: String(settings.instrument_key), symbol: String(settings.symbol), timeframe: settings.timeframe || '15m', fast: Number(settings.fast), slow: Number(settings.slow), mode: settings.mode || 'long_short' },
    lots: prefs.lots, expiry: prefs.expiry, offset: prefs.offset, product: prefs.product,
    option_type: prefs.option_type === 'auto' ? null : prefs.option_type,
  } })

  return (
    <Section title={<span className="flex items-center gap-2"><LuShoppingCart /> Trade with options</span>}
      description="As in the video: buy a call (CE) on a bullish crossover, a put (PE) on a bearish one, and sell it when the signal turns. Every order is a real Upstox order and needs your confirmation.">
      <div className="space-y-4">
        {open.map((p) => (
          <div key={p.id} className={cn('flex flex-col gap-3 rounded-xl border p-3 sm:flex-row sm:items-center', signalAgainst(p) && 'border-destructive/50 bg-destructive/5')}>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold">{p.trading_symbol}</span>
                <ToneBadge tone={STATUS_TONE[p.status]}>{p.status === 'PENDING' ? 'buy pending' : p.status === 'EXITING' ? 'selling' : 'holding'}</ToneBadge>
              </div>
              <div className="text-xs text-muted-foreground">
                {p.qty} qty · bought {num(p.entry_price ?? p.limit_price)}{p.ltp ? ` · now ${num(p.ltp)}` : ''} · {p.product === 'I' ? 'intraday' : 'carry'} · {dateTime(p.created_at)}
              </div>
              {signalAgainst(p) && <div className="mt-1 text-xs font-medium text-destructive">The signal has turned {signal.trend} — exit suggested.</div>}
              {p.note && <div className="text-xs text-muted-foreground">{p.note}</div>}
            </div>
            {p.unrealised_pnl != null && <span className={cn('text-lg font-semibold tabular-nums', tone(p.unrealised_pnl))}>{inr(p.unrealised_pnl)}</span>}
            {p.status === 'OPEN' && (
              <Button variant={signalAgainst(p) ? 'destructive' : 'outline'} onClick={() => setOrder({ exitId: p.id })}><LuLogOut /> Exit</Button>
            )}
          </div>
        ))}

        {!isIndex && (
          <Alert><AlertTitle>Options are set up for indices</AlertTitle>
            <AlertDescription>Pick NIFTY 50, NIFTY Bank or FINNIFTY above to trade the signal with options.</AlertDescription></Alert>
        )}

        {isIndex && open.length === 0 && (
          <>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
              <Pick label="Option" value={prefs.option_type} onChange={set('option_type')}
                items={[['auto', `Follow signal (${bull ? 'CE' : 'PE'})`], ['CE', 'Call (CE)'], ['PE', 'Put (PE)']]} />
              <Pick label="Strike" value={prefs.offset} onChange={set('offset')} items={[[0, 'ATM'], [1, '1 strike OTM'], [2, '2 strikes OTM']]} />
              <Pick label="Expiry" value={prefs.expiry} onChange={set('expiry')} items={[['nearest', 'Nearest'], ['next', 'Next']]} />
              <Pick label="Lots" value={prefs.lots} onChange={set('lots')} items={Array.from({ length: maxLots }, (_, i) => [i + 1, `${i + 1} lot${i ? 's' : ''}`])} />
              <Pick label="Product" value={prefs.product} onChange={set('product')} items={[['I', 'Intraday'], ['D', 'Carry (NRML)']]} />
            </div>
            <Button size="lg" className={cn('w-full sm:w-auto', type === 'CE' ? 'bg-success text-white hover:bg-success/90' : 'bg-destructive text-white hover:bg-destructive/90')} onClick={buy}>
              {type === 'CE' ? <LuArrowUpRight /> : <LuArrowDownRight />} Buy {settings.symbol} {type} — review order
            </Button>
            <p className="text-xs text-muted-foreground">
              You’ll see the exact contract, price, premium and every safety check before anything is sent.
              Limits: up to {maxLots} lots and {inr(q.data?.limits?.max_option_order_value)} premium per order, one EMA position at a time.
            </p>
          </>
        )}

        {history.length > 0 && (
          <details className="text-sm">
            <summary className="cursor-pointer text-muted-foreground">Recent option trades ({history.length})</summary>
            <ul className="mt-2 divide-y">
              {history.map((p) => (
                <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span><b>{p.trading_symbol}</b> <span className="text-xs text-muted-foreground">{dateTime(p.created_at)} · {p.note}</span></span>
                  <span className="flex items-center gap-2">
                    <ToneBadge tone={STATUS_TONE[p.status]}>{p.status.toLowerCase()}</ToneBadge>
                    {p.pnl != null && <span className={cn('tabular-nums', tone(p.pnl))}>{inr(p.pnl - (p.charges || 0))}</span>}
                  </span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
      {order && <OptionOrderDialog request={order} onClose={() => setOrder(null)} />}
    </Section>
  )
}
