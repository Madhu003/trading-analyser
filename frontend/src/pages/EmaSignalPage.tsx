import { useQueryClient } from '@tanstack/react-query'
import { useLivePrice } from '@/lib/live'
import LiveDot from '../components/LiveDot'
import { LuArrowDownRight, LuArrowUpRight, LuLoaderCircle, LuRefreshCw } from 'react-icons/lu'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { useEmaSignal } from '../api/queries'
import EmaChart from '../charts/EmaChart'
import EmaTradePanel from '../components/EmaTradePanel'
import { SignalScan } from '../components/EmaScan'
import { InstrumentPicker, useEmaSettings } from '../components/EmaSettingsForm'
import { isAllKey } from '../components/StockPicker'
import Section from '../components/Section'
import Stat from '../components/Stat'
import { UpstoxError } from '../components/UpstoxConnect'
import { ToneBadge } from '../components/badges'
import { num, pct } from '../format'
import { cn } from '@/lib/utils'

import type { EmaSignalRequest } from '@/types/api'

const SIGNAL_KEYS = ['instrument_key', 'symbol', 'timeframe', 'fast', 'slow', 'mode'] as const

/** The live signal. `manual` adds the by-hand order panel (only the Manual trade page sets it). */
export default function EmaSignalPage({ manual = false }: { manual?: boolean }) {
  const { settings, update, options, optionsError } = useEmaSettings()
  const req = settings ? (Object.fromEntries(SIGNAL_KEYS.map((k) => [k, settings[k]])) as EmaSignalRequest) : null
  const all = !!settings && isAllKey(String(settings.instrument_key))
  const q = useEmaSignal(req, !all)
  const qc = useQueryClient()
  const s = q.data

  if (optionsError) return <UpstoxError error={optionsError} />
  if (!settings) return <div className="flex justify-center p-8 text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>
  const bull = s?.trend === 'bullish'

  return (
    <div className="space-y-4">
      <Section title={`${settings.fast}/${settings.slow} EMA crossover — live signal`}
        description="Bullish when the fast EMA crosses above the slow EMA on a closed candle; bearish on the opposite cross. Refreshes every minute."
        actions={<Button size="sm" variant="outline" onClick={() => qc.invalidateQueries({ queryKey: ['ema', 'signal'] })} disabled={q.isFetching}>
          {q.isFetching ? <LuLoaderCircle className="animate-spin" /> : <LuRefreshCw />}<span className="hidden sm:inline">Refresh</span>
        </Button>}>
        <InstrumentPicker settings={settings} update={update} options={options} allowAll />
      </Section>

      {all && <SignalScan settings={settings} />}
      {!all && q.error && <UpstoxError error={q.error} />}
      {!all && q.isLoading && <div className="flex justify-center p-8 text-muted-foreground"><LuLoaderCircle className="size-6 animate-spin" /></div>}

      {!all && s && (
        <>
          <div className={cn('flex flex-col gap-3 rounded-xl border p-4 sm:flex-row sm:items-center sm:justify-between',
            bull ? 'border-success/40 bg-success/5' : 'border-destructive/40 bg-destructive/5')}>
            <div className="flex items-center gap-3">
              <span className={cn('flex size-12 items-center justify-center rounded-full', bull ? 'bg-success/15 text-success' : 'bg-destructive/15 text-destructive')}>
                {bull ? <LuArrowUpRight className="size-7" /> : <LuArrowDownRight className="size-7" />}
              </span>
              <div>
                <div className="text-xs text-muted-foreground">{s.symbol} · {(options?.timeframes || []).find((t) => t.value === s.timeframe)?.label} candles</div>
                <div className="text-2xl font-semibold">{s.action}</div>
                <div className="text-sm text-muted-foreground">
                  Trend {bull ? 'bullish' : 'bearish'}{s.fresh_cross && <ToneBadge tone={bull ? 'success' : 'danger'} className="ml-2">new crossover</ToneBadge>}
                </div>
              </div>
            </div>
            <div className="text-xs text-muted-foreground sm:text-right">
              Decided on the candle of {s.bar_time.replace('T', ' ')}
              {s.forming_bar && <div>the current candle is still forming</div>}
              <div>checked {s.checked_at.replace('T', ' ').slice(0, 16)}</div>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <LastPrice instrumentKey={s.instrument_key} fallback={s.last_price} barClose={s.bar_close} />
            <Stat label={`EMA ${settings.fast}`} value={num(s.ema_fast)} note={`EMA ${settings.slow}: ${num(s.ema_slow)}`} />
            <Stat label="EMA gap" value={pct(s.gap_pct)} valueClass={s.gap_pct >= 0 ? 'text-success' : 'text-destructive'}
              note="fast vs slow — near 0 = a cross may be close" />
            <Stat label="Last crossover" value={s.last_cross ? (s.last_cross.direction === 'bullish' ? 'Bullish' : 'Bearish') : '—'}
              valueClass={s.last_cross?.direction === 'bullish' ? 'text-success' : 'text-destructive'}
              note={s.last_cross ? `${s.last_cross.time.replace('T', ' ')} · ${s.last_cross.bars_ago} candles ago · at ${num(s.last_cross.close)}` : 'none in range'} />
          </div>

          {manual && <EmaTradePanel signal={s} settings={settings} />}

          <Section title="Chart" description="Arrows mark crossovers on closed candles.">
            <EmaChart candles={s.candles} fast={Number(settings.fast)} slow={Number(settings.slow)} />
          </Section>

          <Alert>
            <AlertTitle>Before you trade it</AlertTitle>
            <AlertDescription>
              Check the Backtest page first. Option buyers lose time value every day, so sideways markets cost money even when
              the index barely moves.
            </AlertDescription>
          </Alert>
        </>
      )}
    </div>
  )
}

/** Last traded price, streaming live from Upstox (falls back to the price from the signal request). */
function LastPrice({ instrumentKey, fallback, barClose }: { instrumentKey: string; fallback: number; barClose: number }) {
  const q = useLivePrice({ key: instrumentKey })
  return <Stat label={<>Last price{q && <LiveDot />}</>} value={num(q?.ltp ?? fallback)} note={`closed candle ${num(barClose)}`} />
}
