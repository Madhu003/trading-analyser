import { useState, type ReactNode } from 'react'
import type { OptionOrderRequest } from '../api/queries'
import type { EmaSettingsForm, EmaSignal } from '@/types/api'
import type { OptionType, Product } from '@/constants'
import { LuArrowDownRight, LuArrowUpRight, LuBot, LuShoppingCart } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { cn } from '@/lib/utils'
import { useOptionPositions } from '../api/queries'
import OptionOrderDialog from './OptionOrderDialog'
import Section from './Section'
import { Input } from '@/components/ui/input'
import { systemHref } from '../app/nav'
import { inr } from '../format'
import { PositionCard, isActive } from '../pages/EmaPositionsPage'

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

/** Trade the current EMA signal: index -> options (bullish CE / bearish PE); stock -> intraday shares (long only). */
/** Option choices kept in this browser. */
interface OptionPrefs { lots: number; expiry: 'nearest' | 'next'; offset: number; product: Product; option_type: OptionType | 'auto'; shares: number }
const DEFAULT_PREFS: OptionPrefs = { lots: 1, expiry: 'nearest', offset: 0, product: 'I', option_type: 'auto', shares: 1 }

export default function EmaTradePanel({ signal, settings }: { signal: EmaSignal; settings: EmaSettingsForm }) {
  const q = useOptionPositions()
  const [prefs, setPrefs] = useState<OptionPrefs>(() => {
    try { return { ...DEFAULT_PREFS, ...JSON.parse(localStorage.getItem(STORE) || '{}') } } catch { return DEFAULT_PREFS }
  })
  const [order, setOrder] = useState<OptionOrderRequest | null>(null)
  const set = (k: keyof OptionPrefs) => (v: string) => setPrefs((p) => { const n = { ...p, [k]: ['lots', 'offset', 'shares'].includes(k) ? Number(v) : v }; localStorage.setItem(STORE, JSON.stringify(n)); return n })

  const isIndex = String(settings.instrument_key).startsWith('NSE_INDEX')
  const bull = signal.trend === 'bullish'
  const type = prefs.option_type === 'auto' ? (bull ? 'CE' : 'PE') : prefs.option_type
  const rows = q.data?.positions || []
  // this instrument's open positions (options of the index, or the stock's shares)
  const open = rows.filter((p) => isActive(p) && (p.instrument_key === settings.instrument_key || (isIndex && p.segment === 'option' && p.underlying === settings.symbol)))
  const elsewhere = rows.filter(isActive).length - open.length
  const maxLots = q.data?.limits?.max_option_lots || 2
  const signalSettings = { instrument_key: String(settings.instrument_key), symbol: String(settings.symbol), timeframe: settings.timeframe || '15m', fast: Number(settings.fast), slow: Number(settings.slow), mode: settings.mode || 'long_short' } as const

  const buyOption = () => setOrder({ body: {
    settings: signalSettings, lots: prefs.lots, expiry: prefs.expiry, offset: prefs.offset, product: prefs.product,
    option_type: prefs.option_type === 'auto' ? null : prefs.option_type,
  } })
  const buyShares = () => setOrder({ equity: { settings: signalSettings, qty: prefs.shares } })

  return (
    <Section title={<span className="flex items-center gap-2"><LuShoppingCart /> Trade it now</span>}
      description={isIndex
        ? 'Index: buy a call (CE) on a bullish crossover, a put (PE) on a bearish one, and sell it when the signal turns.'
        : 'Stock: buy intraday shares on a bullish crossover and sell them when it turns bearish (or let the Autopilot do it).'}
      actions={<Button size="sm" variant="ghost" asChild><a href={systemHref('ema', 'autopilot')}><LuBot /> Autopilot</a></Button>}>
      <div className="space-y-4">
        {open.map((p) => <PositionCard key={p.id} p={p} onExit={(id) => setOrder({ exitId: id })} />)}
        {elsewhere > 0 && <p className="text-xs text-muted-foreground">{elsewhere} more open EMA position(s) — see <a className="underline" href={systemHref('ema', 'positions')}>Positions</a>.</p>}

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
            <Button size="lg" className={cn('w-full sm:w-auto', type === 'CE' ? 'bg-success text-white hover:bg-success/90' : 'bg-destructive text-white hover:bg-destructive/90')} onClick={buyOption}>
              {type === 'CE' ? <LuArrowUpRight /> : <LuArrowDownRight />} Buy {settings.symbol} {type} — review order
            </Button>
            <p className="text-xs text-muted-foreground">
              You’ll see the exact contract, price, premium and every safety check before anything is sent.
              Limits: up to {maxLots} lots and {inr(q.data?.limits?.max_option_order_value)} premium per order, one option position at a time.
            </p>
          </>
        )}

        {!isIndex && open.length === 0 && (
          <>
            <div className="grid grid-cols-2 gap-3 sm:max-w-md">
              <div className="grid gap-1.5">
                <Label className="text-xs text-muted-foreground">Shares</Label>
                <Input type="number" min={1} value={prefs.shares || ''} onChange={(e) => set('shares')(e.target.value)} />
              </div>
              <div className="grid gap-1.5">
                <Label className="text-xs text-muted-foreground">About</Label>
                <div className="flex h-9 items-center font-semibold tabular-nums">{inr((prefs.shares || 0) * signal.last_price)}</div>
              </div>
            </div>
            <Button size="lg" className={cn('w-full sm:w-auto', bull ? 'bg-success text-white hover:bg-success/90' : '')} variant={bull ? 'default' : 'outline'}
              onClick={buyShares} disabled={!prefs.shares}>
              <LuArrowUpRight /> Buy {prefs.shares || ''} {settings.symbol} (intraday) — review order
            </Button>
            {!bull && <Alert><AlertTitle>The trend is bearish</AlertTitle><AlertDescription>The system buys shares only after a bullish crossover. Shares are never sold short.</AlertDescription></Alert>}
          </>
        )}
      </div>
      {order && <OptionOrderDialog request={order} onClose={() => setOrder(null)} />}
    </Section>
  )
}
