import { useEffect, useMemo, useState, type ReactNode } from 'react'
import type { EmaOptions, EmaSettings, EmaSettingsForm as EmaForm } from '@/types/api'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { InstrumentMultiSelect, InstrumentSelect, isAllKey, useListChoice, useListInstruments } from './StockPicker'
import { useEmaOptions } from '../api/queries'

const STORE = 'ema-settings'

/** EMA strategy settings, kept in this browser (localStorage) and shared by the signal and backtest pages. */
type Patch = Partial<EmaForm>

export interface EmaSettingsState {
  /** the backend defaults with this browser's changes on top (null until the options load) */
  settings: EmaForm | null
  update: (patch: Patch) => void
  reset: () => void
  options: EmaOptions | undefined
  optionsError: Error | null
}

export function useEmaSettings(): EmaSettingsState {
  const opts = useEmaOptions()
  const [saved, setSaved] = useState<Patch>(() => {
    try { return JSON.parse(localStorage.getItem(STORE) || '{}') || {} } catch { return {} }
  })
  const settings = useMemo<EmaForm | null>(() => (opts.data ? { ...opts.data.defaults, ...saved } : null), [opts.data, saved])
  useEffect(() => { localStorage.setItem(STORE, JSON.stringify(saved)) }, [saved])
  const update = (patch: Patch) => setSaved((s) => ({ ...s, ...patch }))
  const reset = () => setSaved({})
  return { settings, update, reset, options: opts.data, optionsError: opts.error }
}

function Field({ label, hint, children }: { label: ReactNode; hint?: ReactNode; children: ReactNode }) {
  return (
    <div className="grid gap-1.5">
      <Label className="text-xs text-muted-foreground">{label}</Label>
      {children}
      {hint && <p className="text-[11px] text-muted-foreground">{hint}</p>}
    </div>
  )
}

function NumberInput({ value, onChange, step = 1, min }: { value: number | ''; onChange: (v: number | '') => void; step?: number; min?: number }) {
  return <Input type="number" inputMode="decimal" step={step} min={min} value={value ?? ''}
    onChange={(e) => onChange(e.target.value === '' ? '' : Number(e.target.value))} />
}

/** Instrument + timeframe pickers (both pages). */
interface FormProps { settings: EmaForm; update: (patch: Patch) => void; options: EmaOptions | undefined }

export function InstrumentPicker({ settings, update, options, allowAll }: FormProps & { allowAll?: boolean }) {
  return (
    <div className="grid gap-3 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <InstrumentSelect value={String(settings.instrument_key)} symbol={String(settings.symbol)}
        allowAll={allowAll} onChange={(key, symbol) => update({ instrument_key: key, symbol })} />
      <Field label="Candle timeframe">
        <Select value={String(settings.timeframe)} onValueChange={(v) => update({ timeframe: v as EmaSettings['timeframe'] })}>
          <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
          <SelectContent>
            {(options?.timeframes || []).map((t) => <SelectItem key={t.value} value={t.value}>{t.label}</SelectItem>)}
          </SelectContent>
        </Select>
      </Field>
    </div>
  )
}

/** Backtest/settings: pick one stock, several, or the whole list. */
function StockPick({ settings, update, options }: FormProps) {
  const [list] = useListChoice()
  const { items } = useListInstruments(list)
  const all = isAllKey(String(settings.instrument_key))
  // an older "All stocks" choice becomes a real, editable pick
  const picked = settings.stocks?.length ? settings.stocks
    : all ? items.map((x) => ({ key: x.key, symbol: x.symbol }))
    : [{ key: String(settings.instrument_key), symbol: String(settings.symbol) }]
  return (
    <div className="grid gap-3 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <InstrumentMultiSelect picked={picked}
        onChange={(v) => update(v.length ? { stocks: v, instrument_key: v[0].key, symbol: v[0].symbol } : { stocks: [] })} />
      <Field label="Candle timeframe">
        <Select value={String(settings.timeframe)} onValueChange={(t) => update({ timeframe: t as EmaSettings['timeframe'] })}>
          <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
          <SelectContent>
            {(options?.timeframes || []).map((t) => <SelectItem key={t.value} value={t.value}>{t.label}</SelectItem>)}
          </SelectContent>
        </Select>
      </Field>
    </div>
  )
}

/** Every backtest knob. */
export default function EmaSettingsForm({ settings, update, options }: FormProps) {
  const intraday = (options?.timeframes || []).find((t) => t.value === settings.timeframe)?.intraday
  const set = <K extends keyof EmaSettings>(key: K) => (v: EmaForm[K]) => update({ [key]: v } as Patch)
  return (
    <div className="space-y-4">
      <StockPick settings={settings} update={update} options={options} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Field label="Fast EMA"><NumberInput value={settings.fast} onChange={set('fast')} min={1} /></Field>
        <Field label="Slow EMA"><NumberInput value={settings.slow} onChange={set('slow')} min={2} /></Field>
        <Field label="Direction">
          <Select value={String(settings.mode)} onValueChange={(v) => update({ mode: v as EmaSettings['mode'] })}>
            <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="long_short">Long + short</SelectItem>
              <SelectItem value="long_only">Long only</SelectItem>
            </SelectContent>
          </Select>
        </Field>
        <Field label="Capital (₹)" hint={settings.sizing === 'fixed' ? 'fixed quantity: only changes % return' : 'trade size comes from this'}>
          <NumberInput value={settings.capital} onChange={set('capital')} step={10000} min={1} />
        </Field>
        <Field label="Position size">
          <Select value={settings.sizing || 'capital'} onValueChange={(v) => update({ sizing: v as EmaSettings['sizing'] })}>
            <SelectTrigger className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="capital">From capital (%)</SelectItem>
              <SelectItem value="fixed">Fixed quantity</SelectItem>
            </SelectContent>
          </Select>
        </Field>
        {settings.sizing === 'fixed' ? (
          <Field label="Quantity (units)" hint="same every trade (e.g. one lot)"><NumberInput value={settings.quantity} onChange={set('quantity')} min={1} /></Field>
        ) : (
          <>
            <Field label="% of capital per trade" hint="100 = no leverage · 500 = 5×"><NumberInput value={settings.position_pct} onChange={set('position_pct')} step={10} min={1} /></Field>
            <Field label="Lot size" hint="1 = any units · 75 = whole NIFTY lots"><NumberInput value={settings.lot_size} onChange={set('lot_size')} min={1} /></Field>
          </>
        )}
        <Field label="Stop-loss % (0 = off)"><NumberInput value={settings.stop_loss_pct} onChange={set('stop_loss_pct')} step={0.1} min={0} /></Field>
        <Field label="Target % (0 = off)"><NumberInput value={settings.target_pct} onChange={set('target_pct')} step={0.1} min={0} /></Field>
        <Field label="Costs % per side" hint="brokerage + taxes"><NumberInput value={settings.cost_per_side_pct} onChange={set('cost_per_side_pct')} step={0.005} min={0} /></Field>
        <Field label="Slippage % per fill"><NumberInput value={settings.slippage_pct} onChange={set('slippage_pct')} step={0.005} min={0} /></Field>
        <Field label="From" hint="empty = 1 year ago">
          <Input type="date" value={settings.backtest_start || ''} onChange={(e) => update({ backtest_start: e.target.value })} />
        </Field>
        <Field label="To" hint="empty = today">
          <Input type="date" value={settings.backtest_end || ''} onChange={(e) => update({ backtest_end: e.target.value })} />
        </Field>
        {intraday && (
          <Field label="Square-off time (IST)">
            <Input type="time" value={String(settings.squareoff_time)} onChange={(e) => update({ squareoff_time: e.target.value })}
              disabled={!settings.intraday_squareoff} />
          </Field>
        )}
      </div>
      {intraday && (
        <label className="flex items-center gap-2 text-sm">
          <Checkbox checked={!!settings.intraday_squareoff} onCheckedChange={(v) => update({ intraday_squareoff: !!v })} />
          Intraday: close every trade by the square-off time (no overnight positions)
        </label>
      )}
      {intraday && <p className="text-xs text-muted-foreground">Upstox keeps minute and hour candles from January 2022 onwards.</p>}
    </div>
  )
}
